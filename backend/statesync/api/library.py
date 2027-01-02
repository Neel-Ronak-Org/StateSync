"""The document library: folders, uploads, and which folders a workspace searches."""

from __future__ import annotations

import hashlib
import logging
from typing import Any
from urllib.parse import unquote

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel

from statesync import ingest, settings
from statesync.problem import Problem, invalid
from statesync.store import library, workspaces

logger = logging.getLogger(__name__)
router = APIRouter(tags=["library"])

MAX_UPLOAD_MB = 20                 # the parser has the same limit
CONTENT_TYPES = ("application/pdf", "text/plain", "text/markdown")
PARSER_TIMEOUT_S = 90


class FolderName(BaseModel):
    name: str


class FolderChoice(BaseModel):
    folder_ids: list[str]


@router.get("/folders")
async def list_folders() -> dict[str, Any]:
    return {"folders": await library.folders()}


@router.post("/folders", status_code=201)
async def create_folder(body: FolderName) -> dict[str, Any]:
    return {"folder": await library.create_folder(body.name)}


@router.patch("/folders/{folder_id}")
async def rename_folder(folder_id: str, body: FolderName) -> dict[str, Any]:
    return {"folder": await library.rename_folder(folder_id, body.name)}


@router.delete("/folders/{folder_id}", status_code=204)
async def delete_folder(folder_id: str) -> None:
    await library.delete_folder(folder_id)


@router.get("/folders/{folder_id}/documents")
async def list_documents(folder_id: str) -> dict[str, Any]:
    return {"documents": await library.documents(folder_id)}


@router.post("/folders/{folder_id}/documents", status_code=202)
async def upload_document(folder_id: str, request: Request) -> dict[str, Any]:
    """The request body is the file. It is turned into text at once and made searchable in the background."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in CONTENT_TYPES:
        raise Problem(415, "Only PDF, text and Markdown files can be added.")
    data = await _read_body(request)
    pages = await _parse(data, content_type)
    filename = ingest.safe_filename(unquote(request.headers.get("x-filename", "")))
    document = await library.start_document(folder_id, title=ingest.title_from(filename), filename=filename,
                                            content_type=content_type, pages=len(pages), size=len(data),
                                            sha256=hashlib.sha256(data).hexdigest())
    ingest.start(document, pages)
    return {"document": document}


async def _read_body(request: Request) -> bytes:
    """The body, given up on as soon as it is too large."""
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            raise Problem(413, f"Files can be at most {MAX_UPLOAD_MB} MB.")
    if not data:
        raise invalid("The file is empty.")
    return bytes(data)


async def _parse(data: bytes, content_type: str) -> list[dict[str, Any]]:
    """The text of each page, from the isolated parser. Nothing in this process opens an uploaded file."""
    try:
        async with httpx.AsyncClient(timeout=PARSER_TIMEOUT_S) as client:
            reply = await client.post(f"{settings.PARSER_URL}/parse", content=data,
                                      headers={"Content-Type": content_type})
        result = reply.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.error("the parser did not answer: %s", exc)
        raise Problem(503, "The document parser is not available.") from None
    if not result.get("ok"):
        raise invalid(result.get("message") or "The file could not be read.")
    return result["pages"]


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: str) -> None:
    await library.delete_document(document_id)


@router.get("/workspaces/{workspace_id}/folders")
async def workspace_folders(workspace_id: str) -> dict[str, Any]:
    await workspaces.get(workspace_id)
    return {"folder_ids": await library.workspace_folders(workspace_id)}


@router.put("/workspaces/{workspace_id}/folders")
async def set_workspace_folders(workspace_id: str, body: FolderChoice) -> dict[str, Any]:
    await workspaces.get(workspace_id)
    return {"folder_ids": await library.set_workspace_folders(workspace_id, body.folder_ids)}
