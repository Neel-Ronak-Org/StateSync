"""Asking a question, and the conversations it is kept in."""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from statesync.auth import spend_question
from statesync.pipeline.follow_up import TURNS
from statesync.pipeline.run import answer, as_turn
from statesync.pipeline.state import Run
from statesync.problem import Problem, clean_text
from statesync.store import conversations, workspaces

logger = logging.getLogger(__name__)
router = APIRouter(tags=["ask"])

QUESTION_MAX = 2000


class Question(BaseModel):
    question: str
    workspace_id: str
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()), max_length=64)   # the conversation


@router.post("/ask", dependencies=[Depends(spend_question)])
async def ask(body: Question) -> StreamingResponse:
    """The reply comes as lines of JSON, so that the person can watch: {"step"} when a step begins, {"text"} for each
    piece of the answer as it is written, and last either {"turn"}, the finished answer, or {"problem"}."""
    question = clean_text(body.question, QUESTION_MAX, "The question")
    workspace = await workspaces.get(body.workspace_id)
    run = Run(question, workspace, await conversations.history(body.session_id, body.workspace_id, TURNS))
    return StreamingResponse(_watch(run, body.session_id), media_type="application/x-ndjson")


_running: set[asyncio.Task] = set()     # asyncio keeps only weak references to running tasks


async def _watch(run: Run, session_id: str) -> AsyncIterator[str]:
    """What happens to the question, as it happens. The work is a task of its own: someone who closes the page finds
    the answer in the conversation later."""
    news: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    run.tell = news.put_nowait
    task = asyncio.create_task(_answer_and_keep(run, session_id))
    _running.add(task)
    task.add_done_callback(_running.discard)
    while True:
        item = await news.get()
        yield json.dumps(item, ensure_ascii=False) + "\n"
        if "turn" in item or "problem" in item:
            return


async def _answer_and_keep(run: Run, session_id: str) -> None:
    started = time.monotonic()
    workspace_id = run.workspace["workspace_id"]
    try:
        await answer(run)
        turn = as_turn(run, latency_ms=int((time.monotonic() - started) * 1000))
        turn_index = await conversations.save(session_id, workspace_id, turn)
        run.tell({"turn": {**turn, "session_id": session_id, "workspace_id": workspace_id, "turn_index": turn_index,
                           "row_count": len(run.rows)}})
    except Problem as problem:
        run.tell({"problem": problem.message})
    except Exception:
        logger.exception("answering failed")
        run.tell({"problem": "Something went wrong while answering. Please try again."})


@router.get("/conversations")
async def list_conversations() -> dict[str, Any]:
    return {"conversations": await conversations.list_recent()}


@router.get("/conversations/{session_id}")
async def get_conversation(session_id: str) -> dict[str, Any]:
    return {"turns": await conversations.turns(session_id)}


@router.get("/conversations/{session_id}/turns/{turn_index}/rows")
async def get_rows(session_id: str, turn_index: int) -> dict[str, Any]:
    return {"rows": await conversations.rows(session_id, turn_index)}


@router.delete("/conversations/{session_id}", status_code=204)
async def delete_conversation(session_id: str) -> None:
    await conversations.delete(session_id)
