"""The document library: folders, the documents in them, their passages, and which folders a workspace searches."""

from __future__ import annotations

import uuid
from typing import Any

from psycopg.errors import UniqueViolation

from statesync.db import connection, fetch_all, fetch_one
from statesync.embeddings import embed_passages
from statesync.problem import clean_text, invalid, not_found

NAME_MAX = 60
TITLE_MAX = 200
INTERRUPTED = "Processing stopped before finishing. Delete the document and upload it again."

_FOLDERS = """
    SELECT f.folder_id, f.name, f.created_at, count(d.document_id) AS document_count,
           count(d.document_id) FILTER (WHERE d.status = 'ready') AS ready_count,
           ARRAY(SELECT workspace_id FROM workspace_folders w WHERE w.folder_id = f.folder_id) AS workspace_ids
    FROM folders f LEFT JOIN documents d USING (folder_id)
"""
_DOCUMENTS = """
    SELECT d.document_id, d.folder_id, d.title, d.filename, d.content_type, d.pages, d.bytes, d.status, d.error,
           d.created_at, (SELECT count(*) FROM passages p WHERE p.document_id = d.document_id) AS chunk_count
    FROM documents d
"""


# ── Folders ──────────────────────────────────────────────────────────────────

async def folders() -> list[dict]:
    return await fetch_all(_FOLDERS + "GROUP BY f.folder_id ORDER BY f.name")


async def folder(folder_id: str) -> dict:
    found = await fetch_one(_FOLDERS + "WHERE f.folder_id = %s GROUP BY f.folder_id", (folder_id,))
    if found is None:
        raise not_found("folder")
    return found


async def create_folder(name: str) -> dict:
    folder_id = "fd_" + uuid.uuid4().hex[:16]
    await _write_folder("INSERT INTO folders (name, folder_id) VALUES (%s, %s)", name, folder_id)
    return await folder(folder_id)


async def rename_folder(folder_id: str, name: str) -> dict:
    await _write_folder("UPDATE folders SET name = %s WHERE folder_id = %s", name, folder_id)
    return await folder(folder_id)


async def _write_folder(sql: str, name: str, folder_id: str) -> None:
    try:
        async with connection() as conn:
            await conn.execute(sql, (clean_text(name, NAME_MAX, "The name"), folder_id))
    except UniqueViolation:
        raise invalid("A folder with that name already exists.") from None


async def delete_folder(folder_id: str) -> None:
    async with connection() as conn:
        if not (await conn.execute("DELETE FROM folders WHERE folder_id = %s", (folder_id,))).rowcount:
            raise not_found("folder")


# ── Documents ────────────────────────────────────────────────────────────────

async def documents(folder_id: str) -> list[dict]:
    return await fetch_all(_DOCUMENTS + "WHERE d.folder_id = %s ORDER BY d.created_at DESC, d.title", (folder_id,))


async def document(document_id: str) -> dict:
    found = await fetch_one(_DOCUMENTS + "WHERE d.document_id = %s", (document_id,))
    if found is None:
        raise not_found("document")
    return found


async def start_document(folder_id: str, *, title: str, filename: str, content_type: str, pages: int, size: int,
                         sha256: str) -> dict:
    """Register a document that is about to be read; it is searched once it is ready."""
    await folder(folder_id)
    document_id = "up_" + uuid.uuid4().hex[:16]
    try:
        async with connection() as conn:
            await conn.execute(
                "INSERT INTO documents (document_id, folder_id, title, filename, content_type, pages, bytes, sha256) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (document_id, folder_id, title[:TITLE_MAX], filename[:TITLE_MAX], content_type, pages, size, sha256))
    except UniqueViolation:
        raise invalid("This file is already in the folder.") from None
    return await document(document_id)


async def add_passages(document: dict, passages: list[dict[str, Any]]) -> None:
    """Embed and store passages ({ordinal, page, text}). The document's title is embedded with each one: a page of a
    filing rarely says whose it is or which year, and questions nearly always do. On 76 test questions this raised the
    right page being among the first 8 from 38 to 55."""
    vectors = await embed_passages([f"{document['title']}, page {p['page']}\n{p['text']}" for p in passages])
    await store_passages(document["document_id"], passages, vectors)


async def store_passages(document_id: str, passages: list[dict[str, Any]], vectors: list[str]) -> None:
    async with connection() as conn:
        await conn.cursor().executemany(
            "INSERT INTO passages (passage_id, document_id, ordinal, page, content, embedding) "
            "VALUES (%s, %s, %s, %s, %s, %s::vector)",
            [(f"{document_id}_{p['ordinal']:05d}", document_id, p["ordinal"], p["page"], p["text"], vector)
             for p, vector in zip(passages, vectors, strict=True)])


async def finish_document(document_id: str, error: str | None = None) -> None:
    """Mark a document ready, or failed with the reason (its passages are then removed)."""
    async with connection() as conn:
        if error:
            await conn.execute("DELETE FROM passages WHERE document_id = %s", (document_id,))
        await conn.execute("UPDATE documents SET status = %s, error = %s WHERE document_id = %s",
                           ("failed" if error else "ready", error, document_id))


async def fail_interrupted() -> None:
    """At startup: a document still "processing" belongs to a process that is gone."""
    async with connection() as conn:
        await conn.execute("UPDATE documents SET status = 'failed', error = %s WHERE status = 'processing'",
                           (INTERRUPTED,))


async def delete_document(document_id: str) -> None:
    async with connection() as conn:
        if not (await conn.execute("DELETE FROM documents WHERE document_id = %s", (document_id,))).rowcount:
            raise not_found("document")


# ── What a workspace searches ────────────────────────────────────────────────

async def workspace_folders(workspace_id: str) -> list[str]:
    return [r["folder_id"] for r in await fetch_all(
        "SELECT folder_id FROM workspace_folders WHERE workspace_id = %s ORDER BY folder_id", (workspace_id,))]


async def set_workspace_folders(workspace_id: str, folder_ids: list[str]) -> list[str]:
    for folder_id in folder_ids:
        await folder(folder_id)
    async with connection() as conn:
        await conn.execute("DELETE FROM workspace_folders WHERE workspace_id = %s", (workspace_id,))
        await conn.execute("INSERT INTO workspace_folders SELECT %s, unnest(%s::text[]) ON CONFLICT DO NOTHING",
                           (workspace_id, folder_ids))
    return await workspace_folders(workspace_id)


async def search(workspace_id: str, vector: str, limit: int, document_ids: list[str] | None = None) -> list[dict]:
    """The passages closest in meaning to `vector`, best first, from the workspace's documents (or only some)."""
    return await fetch_all(
        "SELECT p.passage_id, p.document_id, p.page, p.content, d.title, 1 - (p.embedding <=> %(v)s::vector) AS score "
        "FROM passages p JOIN documents d USING (document_id) JOIN workspace_folders w USING (folder_id) "
        "WHERE w.workspace_id = %(workspace)s AND d.status = 'ready' "
        "AND (%(only)s::text[] IS NULL OR p.document_id = ANY(%(only)s)) "
        "ORDER BY p.embedding <=> %(v)s::vector, p.passage_id LIMIT %(limit)s",
        {"v": vector, "workspace": workspace_id, "only": document_ids, "limit": limit})


async def search_words(vector: str, text: str, limit: int, document_ids: list[str]) -> list[dict]:
    """The passages of these documents that share the most words with `text`, best first. A word counts for more the
    fewer passages hold it, so "proposition" decides and "company" hardly matters."""
    return await fetch_all(
        "WITH asked AS (SELECT unnest(tsvector_to_array(to_tsvector('english', %(text)s))) AS word), "
        "held AS (SELECT p.passage_id, word "
        "         FROM passages p, unnest(tsvector_to_array(to_tsvector('english', p.content))) AS word "
        "         WHERE p.document_id = ANY(%(only)s) AND word IN (SELECT word FROM asked)), "
        "weights AS (SELECT word, ln(1 + (SELECT count(*) FROM passages WHERE document_id = ANY(%(only)s)) "
        "                                / count(*)::float) AS weight FROM held GROUP BY word), "
        "best AS (SELECT passage_id, sum(weight) AS shared FROM held JOIN weights USING (word) GROUP BY passage_id "
        "         ORDER BY shared DESC, passage_id LIMIT %(limit)s) "
        "SELECT p.passage_id, p.document_id, p.page, p.content, d.title, 1 - (p.embedding <=> %(v)s::vector) AS score "
        "FROM best JOIN passages p USING (passage_id) JOIN documents d USING (document_id) "
        "ORDER BY best.shared DESC, p.passage_id",
        {"v": vector, "text": text, "only": document_ids, "limit": limit})
