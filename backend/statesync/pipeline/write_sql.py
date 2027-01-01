"""
Answering from the database: write one SELECT, run it, and if it fails say why and try again.

- A question the owner has approved an answer for runs the approved SQL as it is ("Verified").
- Otherwise the model writes a query from the tables' descriptions, which say what the columns hold: is it "FY2022" or
  2022, "Nike" or "NKE"?
- A query that fails is sent back with a category, a fixed hint (errors.py) and a few rows of the tables it read, at
  most TRIES times in all. An empty result counts as a failure once, because the filter may be wrong; a second empty
  result is the answer.

Every query passes the three checks described in company_db.py.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pglast
from pglast.visitors import Visitor

from statesync import company_db, llm, settings
from statesync.pipeline import describe, errors
from statesync.pipeline.state import Run
from statesync.problem import Problem
from statesync.store import workspaces

logger = logging.getLogger(__name__)

TRIES = 4
MAX_TOKENS = 1024
SAMPLED_TABLES = 4
SAMPLED_ROWS = 5

RETRY_CAVEAT = ("The first query for this answer failed and had to be corrected, so check the figures: answers that "
                "needed a correction are wrong more often than others.")

_SYSTEM = f"""\
You are a PostgreSQL query generator for a business analytics system over the owner's own PostgreSQL database.
You will be given context describing the relevant tables. Write a single valid SELECT query.

Rules:
1. Write exactly one SQL SELECT statement. No semicolons at the end.
2. Qualify every column with its table alias.
3. Use only the tables and columns described in the context below.
4. Apply LIMIT {company_db.MAX_ROWS} unless the question explicitly asks for all rows.
5. Use TIMESTAMPTZ-aware comparisons (cast to timestamptz, never compare with integers).
6. Return the columns the question asks for and no others. If it asks "which sellers", that is the seller's name, or
   its identifier if it has none. If it asks for the most, the least or a ranking, also return the figure it is
   ranked by.
7. Return ONLY the SQL query text: no markdown, no explanation, no comments."""

_CORRECTING = """

Earlier attempts at this question failed. Write ONE corrected query that fixes the problem each attempt describes and
follows its hint; do not resubmit a query that already failed. If a column does not exist on a table, that table does
not have it: use the FOREIGN KEYS in the schema to find the table that does, and join to it."""


async def answer_from_database(run: Run) -> None:
    """Fill run.sql, run.columns and run.rows, or leave run.sql empty with the reasons in run.failures."""
    knowledge = await workspaces.knowledge(run.workspace["workspace_id"], run.database_part)
    if knowledge["exact_sql"]:
        run.verified = await _try(run, knowledge["exact_sql"], accept_empty=True)
        if run.verified:
            return
    run.tables = run.tables or await describe.tables_for(run.workspace, run.standalone)
    context = f"Schema:\n{describe.schema_text(run.tables)}\n\n{describe.knowledge_text(knowledge)}".strip()
    system = _SYSTEM + describe.owner_words(run.workspace["business_context"])

    answered = False
    while not answered and len(run.failures) < TRIES:
        if run.failures:
            run.tell({"step": "correct"})
            run.samples = run.samples or await _sample(run)
            sql = await _write(run, system + _CORRECTING,
                               f"{context}{_samples_text(run.samples)}\n\n{_failures_text(run)}")
        else:
            sql = await _write(run, system, context)
        answered = await _try(run, sql)
        if not answered and run.failures[-1].category in errors.FINAL:
            break
    if run.sql and run.failures and run.rows:
        run.caveats.append(RETRY_CAVEAT)


async def _write(run: Run, system: str, context: str) -> str:
    return llm.strip_fences(await llm.complete(
        "sql", settings.LARGE_MODEL, system,
        f"{context}\n\nQuestion: {run.database_part}\n\n"
        f"Write a single PostgreSQL SELECT query to answer this question.",
        MAX_TOKENS, run.model_calls)).rstrip(";")


async def _try(run: Run, sql: str, accept_empty: bool = False) -> bool:
    """Run a query and keep its result, or record why it gave no answer."""
    try:
        result = await company_db.run(run.workspace["connection_id"], sql)
    except company_db.QueryFailed as exc:
        run.failures.append(errors.explain(sql, exc))
        logger.info("query failed (%s): %s", run.failures[-1].category, exc.message)
        return False
    empty_before = bool(run.failures) and run.failures[-1].category == "empty_result"
    if not (result.rows or accept_empty or empty_before):
        run.failures.append(errors.empty(sql))
        return False
    run.sql, run.columns, run.rows = sql, result.columns, result.rows
    return True


def _failures_text(run: Run) -> str:
    return "Previous attempts failed:\n" + "\n".join(
        f"  Attempt {n}: {f.sql}\n    Error ({f.category}): {f.message}\n    Hint: {f.hint or 'none'}"
        for n, f in enumerate(run.failures, start=1))


# ── A look at the data ───────────────────────────────────────────────────────

class _TablesRead(Visitor):
    def __init__(self) -> None:
        super().__init__()
        self.names: list[str] = []

    def visit_RangeVar(self, ancestors: Any, node: Any) -> None:
        self.names.append(node.relname)


def tables_read(sql: str) -> list[str]:
    """The names a query reads from, each once; empty when it does not parse."""
    reader = _TablesRead()
    try:
        reader(pglast.parse_sql(sql))
    except pglast.Error:
        return []
    return list(dict.fromkeys(reader.names))


async def _sample(run: Run) -> list[dict[str, Any]]:
    """A few rows of each table the failed query read."""
    known = {t.name for t in run.tables}
    samples = []
    for name in [n for n in tables_read(run.failures[-1].sql) if n in known][:SAMPLED_TABLES]:
        try:
            samples.append({"table": name, "rows": await company_db.sample(run.workspace["connection_id"], name, None,
                                                                           SAMPLED_ROWS)})
        except Problem as exc:       # samples only help: a table that cannot be read is simply not shown
            logger.warning("no sample of %s: %s", name, exc.message)
    return samples


def _samples_text(samples: list[dict[str, Any]]) -> str:
    if not samples:
        return ""
    return "\n\nSampled rows (check how values are stored before writing filters):\n" + "\n".join(
        f"  {s['table']}: {json.dumps(s['rows'], ensure_ascii=False)}" for s in samples)
