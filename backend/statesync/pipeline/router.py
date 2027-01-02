"""
The router: which source does a question need, the database, the documents, both, or neither?

It looks before it decides. Jev is shown the question, the tables with their columns and what the rows cover
(describe.card), and the documents that match the question best, and answers one multiple-choice question with
a probability for each option. The most likely option is the route. On 180 test questions this chose the right
source 88% of the time, against 84% for a large language model asked the same thing, and in a fraction of the
time; adding what the rows cover ("companies: Boeing, Nike, ...; years: 2010 to 2023") took it to 99%.

If Jev cannot be reached, both sources are searched: slower, but nothing is missed.
"""

from __future__ import annotations

import asyncio
import json
import logging

from statesync import jev, llm, settings
from statesync.pipeline import describe
from statesync.pipeline.documents import closest_passages
from statesync.pipeline.state import Passage, Run
from statesync.problem import Problem
from statesync.store import workspaces

logger = logging.getLogger(__name__)

PASSAGES = 20             # searched to find the best-matching documents
DOCUMENTS = 5             # shown to Jev
EXCERPT_CHARS = 300       # of each document's best passage
NEEDS_ANSWER_MIN = 0.5    # probability above which the documents part waits for the database's answer

_ROUTES = {"sql": "sql", "docs": "docs", "both": "hybrid", "neither": "neither"}
_QUESTIONS = {
    "route": jev.choice("Which sources are needed to answer the new question?", {
        "sql": ("Only the database: every figure the question needs is stored in the database's tables at the level of "
                "detail asked (check the columns: whether they hold quarters, segments, products or adjusted "
                "measures), or is a calculation over those stored figures."),
        "docs": ("Only the documents: the answer is in what the filings say: explanations, risks, strategy, or a "
                 "figure at a level of detail the database's tables do not hold (a quarter, a segment, a product line, "
                 "an adjusted or non-standard measure)."),
        "both": "Both: one part of the answer comes from the database and another part from the documents.",
        "neither": ("Neither: the database and the documents do not hold it (other companies, the future, live data, "
                    "or not about this data)."),
    }),
    "documents_need_answer": jev.yes_no("Does the documents part of the new question depend on an answer from the "
                                        "database first, for example which company to look up?"),
}


async def choose_route(run: Run) -> None:
    card, run.router_passages = await asyncio.gather(_card(run), closest_passages(run, run.standalone, PASSAGES))
    documents = _best_documents(run.router_passages)
    situation = json.dumps({"question": run.standalone, "database": card, "documents": {"best_matches": [
        {"title": p.title, "score": round(p.score, 2), "excerpt": " ".join(p.content.split())[:EXCERPT_CHARS]}
        for p in documents]}}, ensure_ascii=False)
    run.router = {"card": card, "documents": [{"title": p.title, "score": p.score} for p in documents]}
    try:
        answers = await jev.ask(situation, _QUESTIONS)
    except jev.JevUnavailable as exc:
        logger.warning("router: Jev unavailable (%s); searching both sources", exc)
        run.route = "hybrid"
        run.router["unavailable"] = str(exc)
        return
    run.route = _ROUTES[answers["route"].option]
    run.documents_need_answer = answers["documents_need_answer"] >= NEEDS_ANSWER_MIN
    run.router["probabilities"] = answers["route"].probabilities


async def _card(run: Run) -> str:
    try:
        run.tables = await describe.tables_for(run.workspace, run.standalone)
        known = await workspaces.knowledge(run.workspace["workspace_id"], run.standalone)
        return describe.card(run.workspace, run.tables, known["definitions"])
    except Problem as exc:      # a database that is down must not stop a question the documents can answer
        logger.warning("router: no database description: %s", exc.message)
        return f"The database could not be read: {exc.message}"


def _best_documents(passages: list[Passage]) -> list[Passage]:
    """The best passage of each of the best documents. `passages` come best first."""
    best: dict[str, Passage] = {}
    for passage in passages:
        best.setdefault(passage.document_id, passage)
    return list(best.values())[:DOCUMENTS]


# ── Splitting a question that needs both ─────────────────────────────────────

_SPLIT = """\
You are decomposing a compound question for a business analytics assistant into two independent sub-questions: one
answerable from the structured database, and one answerable from documents.

Rules:
1. Respond with ONLY a JSON object: {"database": "<string>", "documents": "<string>"}
2. Both are QUESTIONS, phrased like the original, never SQL and never a table or column name.
3. "database" asks only for structured facts or records (which rows meet some condition), and asks for the identifying
   ID or name of each record when the question concerns specific entities, but NEVER for a figure that only a document
   states. Those belong in "documents" only.
4. "documents" asks for whatever document-derived information the compound question needs.
5. Preserve entity names, IDs, dates and amounts from the original question in both where relevant.

Example. Input: "Which customers were refunded more than 500 last month, and what does our refund policy say about large
refunds?"
Output: {"database": "Which customers received refunds totalling more than 500 last month? Include the customer ID.",
"documents": "What does the refund policy say about large refunds?"}"""
_ASK_FOR_NAMES = "Return each entity's full name as well as any code or identifier."


async def split_question(run: Run) -> None:
    """One question for each source. Without a usable split, both sources are asked the whole question."""
    reply = await llm.complete("split", settings.SMALL_MODEL, _SPLIT, run.standalone, 512, run.model_calls)
    parts = llm.read_json(reply) or {}
    run.database_part = str(parts.get("database") or run.standalone)
    run.documents_part = str(parts.get("documents") or run.standalone)
    if run.documents_need_answer:    # the names then complete the documents part (follow_up.py)
        run.database_part += f" {_ASK_FOR_NAMES}"
