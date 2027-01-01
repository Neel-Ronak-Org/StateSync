"""
Jev: a small model that does not write text. It reads a situation and answers typed questions with
probabilities: a choice between named options, or yes/no. It makes two decisions here, both of which a large
model makes more slowly and no better: which source a question needs (pipeline/router.py) and which passages
hold the answer (pipeline/documents.py).

Both callers can work without it, so a failure is an exception they catch, never the end of a question.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx

from statesync import settings

logger = logging.getLogger(__name__)

TIMEOUT_S = 15
RETRY_WAIT_S = 2     # one retry, after a rate limit or a server error


class JevUnavailable(Exception):
    pass


@dataclass
class Choice:
    option: str
    probabilities: dict[str, float]


def choice(instructions: str, options: dict[str, str]) -> dict[str, Any]:
    """A question whose answer is one of `options` ({name: what it means})."""
    return {"type": "choice", "instructions": instructions, "criteria": options}


def yes_no(instructions: str) -> dict[str, Any]:
    """A question whose answer is the probability of yes."""
    return {"type": "noul", "instructions": instructions}


@lru_cache
def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT_S, headers={"Authorization": f"Bearer {settings.JEV_API_KEY}"})


async def ask(situation: str, questions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """{name: Choice or probability} for every question, or JevUnavailable."""
    if not settings.JEV_API_KEY:
        raise JevUnavailable("no JEV_API_KEY is set")
    body = {"model": settings.JEV_MODEL, "state": situation, "questions": questions}
    for last_try in (False, True):
        try:
            response = await _client().post(settings.JEV_URL, json=body)
        except httpx.HTTPError as exc:
            raise JevUnavailable(type(exc).__name__) from None
        if (response.status_code == 429 or response.status_code >= 500) and not last_try:
            await asyncio.sleep(RETRY_WAIT_S)
            continue
        break
    if response.status_code != 200:
        raise JevUnavailable(f"HTTP {response.status_code}")
    try:
        answers = response.json()["answers"]
        return {name: _read(question, answers[name]) for name, question in questions.items()}
    except (ValueError, KeyError, TypeError) as exc:
        raise JevUnavailable(f"unreadable reply ({type(exc).__name__})") from None


def _read(question: dict[str, Any], answer: dict[str, Any]) -> Choice | float:
    if question["type"] == "choice":
        if answer["choice"] not in question["criteria"]:
            raise ValueError("an option that was not offered")
        return Choice(answer["choice"], {k: float(v) for k, v in (answer.get("probabilities") or {}).items()})
    return float(answer["noul"])
