"""
Workspaces and what the owner taught them: notes on tables and columns, definitions of business terms, and
approved examples (a question with the SQL someone marked correct).

Notes and definitions may be drafted by a model, but nothing a model wrote is used until the owner approves it,
and a draft never replaces the owner's own words.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from psycopg.types.json import Jsonb

from statesync import company_db, sql_gate
from statesync.db import connection, fetch_all, fetch_one
from statesync.problem import clean_text, invalid, limit_reached, not_found

NAME_MAX = 60
BUSINESS_CONTEXT_MAX = 4000
TERM_MAX = 60
TEXT_MAX = 500               # one note or definition
QUESTION_MAX = 300
DEFINITIONS_MAX = 200
EXAMPLES_MAX = 500
SAMPLED_ROWS = 50            # rows read per table to find sample values
SAMPLE_VALUES = 5            # values kept per text column
SAMPLE_VALUE_CHARS = 80

_VIEW = """
    SELECT w.*,
      (SELECT count(*) FROM notes n WHERE n.workspace_id = w.workspace_id AND n.column_name = '') AS tables,
      (SELECT count(*) FROM notes n WHERE n.workspace_id = w.workspace_id AND n.approved) AS approved,
      (SELECT count(*) FROM definitions d WHERE d.workspace_id = w.workspace_id) AS definitions,
      (SELECT count(*) FROM examples e WHERE e.workspace_id = w.workspace_id) AS examples
    FROM workspaces w
"""


def _view(row: dict) -> dict:
    counts = {key: row.pop(key) for key in ("tables", "approved", "definitions", "examples")}
    return {**row, "counts": counts}


# ── Workspaces ───────────────────────────────────────────────────────────────

async def list_all() -> list[dict]:
    return [_view(row) for row in await fetch_all(_VIEW + "ORDER BY w.created_at")]


async def get(workspace_id: str) -> dict:
    row = await fetch_one(_VIEW + "WHERE w.workspace_id = %s", (workspace_id,))
    if row is None:
        raise not_found("workspace")
    return _view(row)


async def create(name: str, connection_id: str, business_context: str = "") -> dict:
    name = clean_text(name, NAME_MAX, "The name")
    if not await fetch_one("SELECT 1 FROM connections WHERE connection_id = %s AND schema_name IS NOT NULL",
                           (connection_id,)):
        raise invalid("That database is not connected, or has no schema chosen yet.")
    workspace_id = str(uuid.uuid4())
    async with connection() as conn:
        await conn.execute("INSERT INTO workspaces (workspace_id, name, connection_id, business_context) "
                           "VALUES (%s, %s, %s, %s)",
                           (workspace_id, name, connection_id, _business_context(business_context)))
    return await get(workspace_id)


async def update(workspace_id: str, name: str | None, business_context: str | None) -> dict:
    current = await get(workspace_id)
    name = current["name"] if name is None else clean_text(name, NAME_MAX, "The name")
    text = current["business_context"] if business_context is None else _business_context(business_context)
    async with connection() as conn:
        await conn.execute("UPDATE workspaces SET name = %s, business_context = %s, updated_at = now() "
                           "WHERE workspace_id = %s", (name, text, workspace_id))
    return await get(workspace_id)


def _business_context(text: str) -> str:
    if len(text) > BUSINESS_CONTEXT_MAX:
        raise invalid(f"The description can be at most {BUSINESS_CONTEXT_MAX} characters.")
    return text.strip()


async def delete(workspace_id: str) -> None:
    async with connection() as conn:
        if not (await conn.execute("DELETE FROM workspaces WHERE workspace_id = %s", (workspace_id,))).rowcount:
            raise not_found("workspace")


# ── Notes on tables and columns ──────────────────────────────────────────────

async def scan(workspace_id: str) -> None:
    """Read the database's tables and columns into the notes, keeping what is already written about those that
    still exist. A comment in the database becomes a draft note."""
    workspace = await get(workspace_id)
    found: list[dict[str, Any]] = []
    for table in await company_db.tables(workspace["connection_id"]):
        found.append({"table": table.name, "column": "", "type": "table", "rows": table.row_estimate,
                      "samples": None, "comment": table.comment})
        text_columns = [c.name for c in table.columns if c.type.split("(")[0] in ("text", "character varying")]
        rows = await company_db.sample(workspace["connection_id"], table.name, text_columns,
                                       SAMPLED_ROWS) if text_columns else []
        for column in table.columns:
            values = dict.fromkeys(str(r[column.name])[:SAMPLE_VALUE_CHARS] for r in rows if r.get(column.name))
            found.append({"table": table.name, "column": column.name, "type": column.type, "rows": None,
                          "samples": list(values)[:SAMPLE_VALUES], "comment": column.comment})
    async with connection() as conn:
        await conn.execute(
            "DELETE FROM notes WHERE workspace_id = %s AND (table_name, column_name) NOT IN "
            "(SELECT * FROM unnest(%s::text[], %s::text[]))",
            (workspace_id, [f["table"] for f in found], [f["column"] for f in found]))
        for f in found:
            await conn.execute(
                "INSERT INTO notes (workspace_id, table_name, column_name, data_type, row_estimate, sample_values, "
                "description, description_source) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (workspace_id, table_name, column_name) DO UPDATE SET data_type = EXCLUDED.data_type, "
                "row_estimate = EXCLUDED.row_estimate, sample_values = EXCLUDED.sample_values",
                (workspace_id, f["table"], f["column"], f["type"], f["rows"],
                 Jsonb(f["samples"]) if f["samples"] else None, f["comment"], "ai" if f["comment"] else None))
        await _set_state(conn, workspace_id, "scanned", ["created"])


async def notes(workspace_id: str) -> list[dict]:
    await get(workspace_id)
    return await fetch_all(
        "SELECT table_name, column_name, data_type, row_estimate, COALESCE(sample_values, '[]') AS sample_values, "
        "       description, description_source, approved FROM notes WHERE workspace_id = %s "
        "ORDER BY table_name, column_name <> '', column_name", (workspace_id,))


async def save_notes(workspace_id: str, items: list[dict[str, Any]], source: str) -> int:
    """Write descriptions ({table_name, column_name, description}), unapproved. Returns how many were changed."""
    await get(workspace_id)
    changed = 0
    async with connection() as conn:
        for item in items:
            text = (item.get("description") or "").strip()
            if len(text) > TEXT_MAX:
                raise invalid(f"A note can be at most {TEXT_MAX} characters.")
            changed += (await conn.execute(
                "UPDATE notes SET description = %s, description_source = %s, approved = false "
                "WHERE workspace_id = %s AND table_name = %s AND column_name = %s "
                "AND (%s = 'owner' OR description_source IS DISTINCT FROM 'owner')",
                (text or None, source, workspace_id, item["table_name"], item.get("column_name") or "",
                 source))).rowcount
        if source == "ai":
            await _set_state(conn, workspace_id, "drafted", ["created", "scanned"])
    return changed


async def approve(workspace_id: str) -> dict[str, Any]:
    """The owner accepts every note and definition as it stands."""
    await get(workspace_id)
    async with connection() as conn:
        columns = (await conn.execute("UPDATE notes SET approved = true WHERE workspace_id = %s AND NOT approved "
                                      "AND description IS NOT NULL", (workspace_id,))).rowcount
        terms = (await conn.execute("UPDATE definitions SET approved = true WHERE workspace_id = %s AND NOT approved",
                                    (workspace_id,))).rowcount
        await _set_state(conn, workspace_id, "approved", ["created", "scanned", "drafted"])
    return {"workspace": await get(workspace_id), "approved_columns": columns, "approved_definitions": terms}


async def _set_state(conn: Any, workspace_id: str, state: str, only_from: list[str]) -> None:
    await conn.execute("UPDATE workspaces SET setup_state = %s, updated_at = now() "
                       "WHERE workspace_id = %s AND setup_state = ANY(%s)", (state, workspace_id, only_from))


# ── Definitions ──────────────────────────────────────────────────────────────

async def definitions(workspace_id: str) -> list[dict]:
    await get(workspace_id)
    return await fetch_all("SELECT definition_id, term, definition, source, approved FROM definitions "
                           "WHERE workspace_id = %s ORDER BY lower(term)", (workspace_id,))


async def save_definitions(workspace_id: str, items: list[dict[str, str]], source: str) -> list[dict]:
    if len(await definitions(workspace_id)) + len(items) > DEFINITIONS_MAX:
        raise limit_reached(f"A workspace holds at most {DEFINITIONS_MAX} definitions.")
    async with connection() as conn:
        for item in items:
            await conn.execute(
                "INSERT INTO definitions (definition_id, workspace_id, term, definition, source) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (workspace_id, lower(term)) DO UPDATE SET "
                "term = EXCLUDED.term, definition = EXCLUDED.definition, source = EXCLUDED.source, approved = false "
                "WHERE EXCLUDED.source = 'owner' OR definitions.source <> 'owner'",
                (str(uuid.uuid4()), workspace_id, clean_text(item["term"], TERM_MAX, "The term"),
                 clean_text(item["definition"], TEXT_MAX, "The definition"), source))
    return await definitions(workspace_id)


async def delete_definition(workspace_id: str, definition_id: str) -> None:
    async with connection() as conn:
        if not (await conn.execute("DELETE FROM definitions WHERE workspace_id = %s AND definition_id = %s",
                                   (workspace_id, definition_id))).rowcount:
            raise not_found("definition")


# ── Approved examples ────────────────────────────────────────────────────────

async def examples(workspace_id: str) -> list[dict]:
    await get(workspace_id)
    return await fetch_all("SELECT example_id, question, sql_text FROM examples WHERE workspace_id = %s "
                           "ORDER BY lower(question)", (workspace_id,))


async def add_example(workspace_id: str, question: str, sql: str) -> str:
    """Approve the SQL for a question; it replaces an earlier approval of the same question."""
    workspace = await get(workspace_id)
    question = clean_text(question, QUESTION_MAX, "The question")
    database = await fetch_one("SELECT schema_name FROM connections WHERE connection_id = %s",
                               (workspace["connection_id"],))
    reason = sql_gate.refusal(sql, database["schema_name"])
    if reason:
        raise invalid(f"That SQL may not run: {reason}.")
    if workspace["counts"]["examples"] >= EXAMPLES_MAX:
        raise limit_reached(f"A workspace holds at most {EXAMPLES_MAX} approved answers.")
    async with connection() as conn:
        saved = await (await conn.execute(
            "INSERT INTO examples (example_id, workspace_id, question, question_norm, sql_text) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (workspace_id, question_norm) DO UPDATE SET "
            "question = EXCLUDED.question, sql_text = EXCLUDED.sql_text RETURNING example_id",
            (str(uuid.uuid4()), workspace_id, question, normalize(question), sql.strip()))).fetchone()
    return saved["example_id"]


async def remove_example(workspace_id: str, question: str) -> int:
    async with connection() as conn:
        return (await conn.execute("DELETE FROM examples WHERE workspace_id = %s AND question_norm = %s",
                                   (workspace_id, normalize(question)))).rowcount


# ── What a question may use ──────────────────────────────────────────────────

SIMILAR_MIN = 0.3            # share of words in common for an approved example to be worth showing
SIMILAR_MAX = 3
DEFINITIONS_SHOWN = 12
_STOPWORDS = frozenset("the and for are was were with what which how many much per from that this these those "
                       "does did show list give total all each".split())


def normalize(question: str) -> str:
    """Lower-case words only: two questions are the same when these are equal."""
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"['’]", "", question.lower())))


def similarity(a: str, b: str) -> float:
    """The share of content words two questions have in common, from 0 to 1."""
    first, second = ({w for w in normalize(q).split() if len(w) > 2 and w not in _STOPWORDS} for q in (a, b))
    return len(first & second) / len(first | second) if first and second else 0.0


async def what_is_known(workspace_id: str) -> dict[tuple[str, str], dict]:
    """For every table and column (column "" is the table): the approved note, if any, and a few values it holds."""
    rows = await fetch_all("SELECT table_name, column_name, CASE WHEN approved THEN description END AS note, "
                           "COALESCE(sample_values, '[]') AS values FROM notes WHERE workspace_id = %s",
                           (workspace_id,))
    return {(row["table_name"], row["column_name"]): row for row in rows}


async def knowledge(workspace_id: str, question: str) -> dict[str, Any]:
    """The approved knowledge that helps with this question: the definitions of terms it mentions, the most similar
    examples, and the SQL of an example that asks exactly the same (`exact_sql`)."""
    terms = await fetch_all("SELECT term, definition FROM definitions WHERE workspace_id = %s AND approved",
                            (workspace_id,))
    approved = await fetch_all("SELECT question, question_norm, sql_text FROM examples WHERE workspace_id = %s",
                               (workspace_id,))
    asked = normalize(question)
    ranked = sorted(((similarity(question, e["question"]), e) for e in approved), key=lambda pair: -pair[0])
    return {
        "definitions": [t for t in terms if f" {normalize(t['term'])} " in f" {asked} "][:DEFINITIONS_SHOWN],
        "examples": [e for score, e in ranked if score >= SIMILAR_MIN][:SIMILAR_MAX],
        "exact_sql": next((e["sql_text"] for e in approved if e["question_norm"] == asked), None),
    }
