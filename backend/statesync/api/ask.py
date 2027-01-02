"""Asking a question, and the conversations it is kept in."""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from statesync.auth import spend_question
from statesync.pipeline.follow_up import TURNS
from statesync.pipeline.run import answer, as_turn
from statesync.pipeline.state import Run
from statesync.problem import clean_text
from statesync.store import conversations, workspaces

router = APIRouter(tags=["ask"])

QUESTION_MAX = 2000


class Question(BaseModel):
    question: str
    workspace_id: str
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()), max_length=64)   # the conversation


@router.post("/ask", dependencies=[Depends(spend_question)])
async def ask(body: Question) -> dict[str, Any]:
    started = time.monotonic()
    question = clean_text(body.question, QUESTION_MAX, "The question")
    workspace = await workspaces.get(body.workspace_id)
    run = Run(question, workspace, await conversations.history(body.session_id, body.workspace_id, TURNS))
    await answer(run)
    turn = as_turn(run, latency_ms=int((time.monotonic() - started) * 1000))
    turn_index = await conversations.save(body.session_id, body.workspace_id, turn)
    return {**turn, "session_id": body.session_id, "workspace_id": body.workspace_id, "turn_index": turn_index,
            "row_count": len(run.rows)}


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
