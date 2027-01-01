"""Conversations: every question with exactly what the person saw in reply."""

from __future__ import annotations

from typing import Any

from psycopg.types.json import Jsonb

from statesync.db import connection, fetch_all, fetch_one
from statesync.problem import Problem, not_found

LIST_MAX = 50
PREVIEW_ROWS = 100     # result rows sent with a reopened conversation; the rest on request (rows())


async def list_recent() -> list[dict]:
    """The latest conversations, each labelled by its first question."""
    return await fetch_all(
        "SELECT c.session_id, c.workspace_id, c.created_at AS started_at, c.updated_at AS last_activity, "
        "       count(t.turn_index) AS turn_count, min(t.question) FILTER (WHERE t.turn_index = 1) AS first_question "
        "FROM conversations c JOIN turns t USING (session_id) GROUP BY c.session_id "
        "ORDER BY c.updated_at DESC LIMIT %s", (LIST_MAX,))


async def turns(session_id: str) -> list[dict]:
    """A conversation's turns as the person saw them, with at most PREVIEW_ROWS result rows each."""
    return await fetch_all(
        "SELECT session_id, c.workspace_id, turn_index, question, standalone, route, answer, sql, chart, columns, "
        f"      jsonb_path_query_array(rows, '$[0 to {PREVIEW_ROWS - 1}]') AS rows, "
        "       jsonb_array_length(rows) AS row_count, "
        "       citations, trace, latency_ms, t.created_at "
        "FROM turns t JOIN conversations c USING (session_id) WHERE session_id = %s ORDER BY turn_index", (session_id,))


async def rows(session_id: str, turn_index: int) -> list[dict]:
    """Every stored row of one answer's result."""
    found = await fetch_one("SELECT rows FROM turns WHERE session_id = %s AND turn_index = %s",
                            (session_id, turn_index))
    if found is None:
        raise not_found("answer")
    return found["rows"]


async def history(session_id: str, workspace_id: str, limit: int) -> list[dict]:
    """The last `limit` turns, oldest first, for a question about to be asked in `workspace_id`. A conversation stays
    in the workspace it started in: a follow-up elsewhere would mix two companies' data."""
    started_in = await fetch_one("SELECT workspace_id FROM conversations WHERE session_id = %s", (session_id,))
    if started_in and started_in["workspace_id"] != workspace_id:
        raise Problem(409, "This conversation belongs to another workspace. Start a new one.")
    latest = await fetch_all("SELECT standalone, answer FROM turns WHERE session_id = %s "
                             "ORDER BY turn_index DESC LIMIT %s", (session_id, limit))
    return latest[::-1]


async def save(session_id: str, workspace_id: str, turn: dict[str, Any]) -> int:
    """Store one turn and return its number. The conversation's row is locked while the number is chosen, so two
    questions sent at once get different numbers."""
    async with connection() as conn:
        await conn.execute("INSERT INTO conversations (session_id, workspace_id) VALUES (%s, %s) "
                           "ON CONFLICT (session_id) DO UPDATE SET updated_at = now()", (session_id, workspace_id))
        saved = await (await conn.execute(
            "INSERT INTO turns (session_id, turn_index, question, standalone, route, answer, sql, chart, columns, "
            "rows, citations, trace, latency_ms) "
            "SELECT %(session_id)s, COALESCE(max(turn_index), 0) + 1, %(question)s, %(standalone)s, %(route)s, "
            "%(answer)s, %(sql)s, %(chart)s, %(columns)s, %(rows)s, %(citations)s, %(trace)s, %(latency_ms)s "
            "FROM turns WHERE session_id = %(session_id)s RETURNING turn_index",
            {**turn, "session_id": session_id, "chart": Jsonb(turn["chart"]) if turn["chart"] else None,
             **{key: Jsonb(turn[key]) for key in ("columns", "rows", "citations", "trace")}})).fetchone()
    return saved["turn_index"]


async def delete(session_id: str) -> None:
    async with connection() as conn:
        if not (await conn.execute("DELETE FROM conversations WHERE session_id = %s", (session_id,))).rowcount:
            raise not_found("conversation")
