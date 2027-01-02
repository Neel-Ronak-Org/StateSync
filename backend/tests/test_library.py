"""Folders, uploads and the search over them, through the API. The parser is played here; test_parser.py tests it."""

from __future__ import annotations

import httpx
import pytest

from statesync import embeddings, ingest
from statesync.api import library as routes
from statesync.store import library

PAGES = [{"page": 1, "text": "Refunds above 500 need a manager's approval before they are paid out."},
         {"page": 2, "text": "Parcels to Pune arrive within three working days of the order being placed."}]


@pytest.fixture
def parser(monkeypatch):
    """Answers every upload with `reply`."""
    played = {"reply": {"ok": True, "pages": PAGES}}

    def answer(request: httpx.Request) -> httpx.Response:
        if played["reply"] is None:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json=played["reply"])

    client = httpx.AsyncClient
    monkeypatch.setattr(routes.httpx, "AsyncClient",
                        lambda **options: client(transport=httpx.MockTransport(answer), **options))
    return played


@pytest.fixture
async def folder(api, workspace, word_vectors) -> str:
    """A folder the workspace searches."""
    folder_id = (await api.post("/folders", json={"name": "Policies"})).json()["folder"]["folder_id"]
    await api.put(f"/workspaces/{workspace['workspace_id']}/folders", json={"folder_ids": [folder_id]})
    return folder_id


async def upload(api, folder_id, data=b"%PDF", kind="application/pdf", name="returns_policy.pdf"):
    reply = await api.post(f"/folders/{folder_id}/documents", content=data,
                           headers={"Content-Type": kind, "X-Filename": name})
    for task in list(ingest._tasks):
        await task
    return reply


async def test_an_uploaded_document_can_be_searched(api, workspace, folder, parser):
    reply = await upload(api, folder, name="returns%20policy%202026.pdf")
    assert reply.status_code == 202 and reply.json()["document"]["status"] == "processing"
    saved, = (await api.get(f"/folders/{folder}/documents")).json()["documents"]
    assert (saved["title"], saved["status"]) == ("returns policy 2026", "ready")
    assert (saved["pages"], saved["chunk_count"]) == (2, 2)
    vector = await embeddings.embed_question("How many days until parcels arrive in Pune?")
    found = await library.search(workspace["workspace_id"], vector, 5)
    assert [(p["title"], p["page"]) for p in found] == [("returns policy 2026", 2), ("returns policy 2026", 1)]


async def test_a_workspace_searches_only_the_folders_it_was_given(api, workspace, folder, parser):
    await upload(api, folder)
    vector = await embeddings.embed_question("refunds")
    assert await library.search(workspace["workspace_id"], vector, 5)
    await api.put(f"/workspaces/{workspace['workspace_id']}/folders", json={"folder_ids": []})
    assert await library.search(workspace["workspace_id"], vector, 5) == []


async def test_uploads_that_cannot_be_read_are_refused_with_a_reason(api, folder, parser, monkeypatch):
    assert (await upload(api, folder, kind="image/png")).status_code == 415
    assert (await upload(api, folder, data=b"")).status_code == 422
    monkeypatch.setattr(routes, "MAX_UPLOAD_MB", 0)
    assert (await upload(api, folder)).status_code == 413
    monkeypatch.undo()


async def test_what_the_parser_says_reaches_the_person(api, folder, parser):
    parser["reply"] = {"ok": False, "error": "encrypted", "message": "The PDF is password-protected."}
    refused = await upload(api, folder)
    assert (refused.status_code, refused.json()["detail"]) == (422, "The PDF is password-protected.")
    parser["reply"] = None
    assert (await upload(api, folder)).status_code == 503


async def test_the_same_file_twice_in_a_folder_is_refused(api, folder, parser):
    assert (await upload(api, folder)).status_code == 202
    assert (await upload(api, folder)).status_code == 422


async def test_a_document_that_fails_halfway_leaves_no_passages(api, folder, parser, monkeypatch):
    async def fail(*_):
        raise RuntimeError("out of memory")
    monkeypatch.setattr(library, "embed_passages", fail)
    await upload(api, folder)
    saved, = (await api.get(f"/folders/{folder}/documents")).json()["documents"]
    assert saved["status"] == "failed" and saved["chunk_count"] == 0 and "memory" not in saved["error"]


async def test_a_document_a_restart_interrupted_is_marked_failed(api, folder):
    await library.start_document(folder, title="Half", filename="half.pdf", content_type="application/pdf", pages=9,
                                 size=9, sha256="x")
    await library.fail_interrupted()
    saved, = (await api.get(f"/folders/{folder}/documents")).json()["documents"]
    assert saved["status"] == "failed" and "upload it again" in saved["error"]


async def test_deleting_a_folder_deletes_its_documents(api, workspace, folder, parser):
    await upload(api, folder)
    assert (await api.delete(f"/folders/{folder}")).status_code == 204
    assert (await api.get(f"/workspaces/{workspace['workspace_id']}/folders")).json() == {"folder_ids": []}
    assert await library.search(workspace["workspace_id"], await embeddings.embed_question("refunds"), 5) == []
