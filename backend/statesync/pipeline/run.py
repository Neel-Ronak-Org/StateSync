r"""
One question, start to finish. This is the order things happen in; each step is its own module.

    complete the question, then choose the source
      database   -> write SQL, run it, correct it if it fails      \
      documents  -> find the files, then the passages, then order  |-> write the answer
      both       -> split the question, then do both of the above  /
      neither    -> a fixed reply, no model call
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict
from typing import Any

from statesync.pipeline.documents import find_passages
from statesync.pipeline.explain import explain_sql
from statesync.pipeline.follow_up import complete_documents_part, complete_question
from statesync.pipeline.router import choose_route, split_question
from statesync.pipeline.state import Run
from statesync.pipeline.write_answer import sources, write_answer
from statesync.pipeline.write_sql import answer_from_database

logger = logging.getLogger(__name__)


async def answer(run: Run) -> None:
    with run.timed("question"):
        await complete_question(run)
    with run.timed("route"):
        await choose_route(run)

    if run.route == "sql":
        with run.timed("database"):
            await answer_from_database(run)
        if run.last_failure and run.last_failure.category == "no_data_source":    # perhaps the documents hold it
            with run.timed("documents"):
                await find_passages(run)
    elif run.route == "docs":
        with run.timed("documents"):
            await find_passages(run)
    elif run.route == "hybrid":
        await _answer_from_both(run)

    with run.timed("answer"):
        await write_answer(run)
    logger.info("answered: route=%s rows=%d passages=%d failures=%d steps=%s", run.route, len(run.rows),
                len(run.passages), len(run.failures), run.steps)


async def _answer_from_both(run: Run) -> None:
    with run.timed("split"):
        await split_question(run)

    async def database() -> None:
        with run.timed("database"):
            await answer_from_database(run)

    async def documents() -> None:
        with run.timed("documents"):
            await find_passages(run)

    if run.documents_need_answer:
        await database()
        await complete_documents_part(run)
        await documents()
    else:
        await asyncio.gather(database(), documents())


def as_turn(run: Run, latency_ms: int) -> dict[str, Any]:
    """What is stored and sent: what the person sees, and under `trace` how it came about (for the Inspector)."""
    return {
        "question": run.question, "standalone": run.standalone, "route": run.route, "answer": run.answer,
        "sql": run.sql, "columns": run.columns, "rows": run.rows, "chart": run.chart, "citations": sources(run),
        "latency_ms": latency_ms,
        "trace": {
            "verified": run.verified, "caveats": run.caveats, "figures": run.figures or None,
            "explanation": explain_sql(run.sql), "router": run.router,
            "database_part": run.database_part, "documents_part": run.documents_part,
            "samples": run.samples, "failures": [asdict(f) for f in run.failures],
            "search": run.search or None, "passages": [asdict(p) for p in run.passages],
            "model_calls": run.model_calls, "steps": run.steps,
        },
    }
