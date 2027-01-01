"""
The one place a language model is called: any OpenAI-compatible host (settings.LLM_BASE_URL).

Two models do all the work. The large one writes SQL and answers. The small one does short side jobs: completing
a follow-up question, splitting a question in two, drafting notes about a database's tables.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from openai import AsyncOpenAI, OpenAIError, RateLimitError

from statesync import settings
from statesync.problem import Problem

logger = logging.getLogger(__name__)

TIMEOUT_S = 60
RETRIES = 4              # after a rate limit, a server error or a dropped connection, with growing waits
THINKING_TOKENS = 1024   # gpt-oss thinks before it writes, out of the same budget; without this the text can be empty


class Unavailable(Problem):
    """The model did not answer, after the retries."""


@lru_cache
def _client() -> AsyncOpenAI:
    return AsyncOpenAI(base_url=settings.LLM_BASE_URL, api_key=settings.LLM_API_KEY, timeout=TIMEOUT_S,
                       max_retries=RETRIES)


def _options(model: str, max_tokens: int) -> dict[str, Any]:
    """Settings that only some models understand."""
    if "gpt-oss" in model:
        return {"max_completion_tokens": max_tokens + THINKING_TOKENS, "reasoning_effort": "low"}
    if "qwen" in model:
        return {"max_completion_tokens": max_tokens, "extra_body": {"reasoning": {"enabled": False}}}
    return {"max_completion_tokens": max_tokens}


async def complete(job: str, model: str, system: str, user: str, max_tokens: int, log: list[dict],
                   on_text: Callable[[str], None] | None = None) -> str:
    """The model's reply. `job` names the call in `log`, which the Inspector shows as the cost of the answer.
    With `on_text` each piece of the reply is also passed on as soon as it is written."""
    started = time.monotonic()
    entry: dict[str, Any] = {"role": job, "model": model}
    log.append(entry)
    pieces: list[str] = []
    try:
        reply = await _client().chat.completions.create(
            model=model, temperature=0, stream=True, stream_options={"include_usage": True},
            **_options(model, max_tokens),
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
        async for chunk in reply:
            if chunk.usage:
                entry.update(tokens_in=chunk.usage.prompt_tokens, tokens_out=chunk.usage.completion_tokens)
            if chunk.choices and chunk.choices[0].delta.content:
                pieces.append(chunk.choices[0].delta.content)
                if on_text:
                    on_text(pieces[-1])
    except OpenAIError as exc:
        entry["error"] = type(exc).__name__
        logger.error("%s (%s) failed: %s", job, model, exc)
        busy = isinstance(exc, RateLimitError)
        raise Unavailable(503, "The language model is busy right now. Please try again in a minute." if busy else
                          "The language model could not be reached. Please try again shortly.") from exc
    finally:
        entry["ms"] = int((time.monotonic() - started) * 1000)
    return "".join(pieces).strip()


def strip_fences(text: str) -> str:
    """The text without the Markdown code fence models like to wrap SQL and JSON in."""
    fenced = re.match(r"^```\w*\s*\n(.*?)\n?```\s*$", text.strip(), re.DOTALL)
    return fenced.group(1).strip() if fenced else text.strip()


def read_json(text: str) -> dict[str, Any] | None:
    """The first JSON object in a reply, also when the model wrote a sentence around it; None without one.
    strict=False accepts a raw line break inside a string, which models often write."""
    for start in (m.start() for m in re.finditer(r"\{", text)):
        try:
            value, _ = json.JSONDecoder(strict=False).raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        return value if isinstance(value, dict) else None
    return None
