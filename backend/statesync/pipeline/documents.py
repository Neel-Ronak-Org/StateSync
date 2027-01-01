"""
Finding the passages that answer a question in the workspace's documents.

1. WHICH FILES: the passages closest in meaning to the question name the files they come from.
2. WHICH PASSAGES: the same search inside only those files. Long filings repeat themselves every year; searched all
   together, last year's wording crowds out the right page.
3. WHAT ORDER: for each passage Jev answers "does this contain the information needed to answer the question?", and the
   passages are sorted by that probability. On 300 test questions this put the right page first for 49% of them,
   against 20% for closeness in meaning alone. If Jev is unavailable the search's order stands.

The answer writer reads the first READ passages.
"""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from typing import Any

from statesync import jev
from statesync.embeddings import embed_question
from statesync.pipeline.state import Passage, Run
from statesync.store import library

READ = 8                  # passages that find the files, and that the answer writer reads
CANDIDATES = 25           # passages Jev re-orders
JEV_AT_ONCE = 8           # the service refuses more
JEV_PASSAGE_CHARS = 3000

_CONTAINS = {"contains": jev.yes_no("Does this passage contain the information needed to answer the question?")}


async def find_passages(run: Run) -> None:
    """Fill run.passages, best first."""
    text, started = run.documents_part, time.monotonic()
    searched_already = text == run.standalone and run.router_passages
    first_round = (run.router_passages if searched_already else await closest_passages(run, text, READ))[:READ]
    document_ids = list(dict.fromkeys(p.document_id for p in first_round))
    passages = await closest_passages(run, text, CANDIDATES, document_ids) if document_ids else []
    for rank, passage in enumerate(passages, start=1):
        passage.rank_searched = rank
    searched = time.monotonic()
    run.passages = await _in_jev_order(text, passages)
    run.search = {"text": text, "read": READ,
                  "first_round": [_brief(p) for p in first_round],
                  "scored": sum(p.relevance is not None for p in run.passages),
                  "ms": {"search": int((searched - started) * 1000),
                         "order": int((time.monotonic() - searched) * 1000)}}


async def closest_passages(run: Run, text: str, limit: int, document_ids: list[str] | None = None) -> list[Passage]:
    found = await library.search(run.workspace["workspace_id"], await embed_question(text), limit, document_ids)
    return [Passage(**row) for row in found]


def _brief(passage: Passage) -> dict[str, Any]:
    return {"passage_id": passage.passage_id, "document_id": passage.document_id, "title": passage.title,
            "page": passage.page, "score": passage.score}


async def _in_jev_order(question: str, passages: list[Passage]) -> list[Passage]:
    at_once = asyncio.Semaphore(JEV_AT_ONCE)

    async def score(passage: Passage) -> None:
        situation = (f"Question: {question}\n\nPassage from {passage.title}, page {passage.page}:\n"
                     f"{passage.content[:JEV_PASSAGE_CHARS]}")
        async with at_once:
            with suppress(jev.JevUnavailable):     # unscored, it stays below the others in the search's order
                passage.relevance = (await jev.ask(situation, _CONTAINS))["contains"]

    await asyncio.gather(*(score(p) for p in passages))
    return sorted(passages, key=lambda p: -1.0 if p.relevance is None else p.relevance, reverse=True)
