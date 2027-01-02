"""
Turning text into numbers that can be compared by meaning. A small model (67 MB) runs inside this process on the
CPU, so documents are not sent anywhere to be searched and there is no model server to run.
The vectors have 384 numbers (passages.embedding in schema.sql); another model means embedding every document again.
"""

from __future__ import annotations

import asyncio
import json
import os
from functools import lru_cache

from fastembed import TextEmbedding

MODEL = "BAAI/bge-small-en-v1.5"
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "   # how this model was trained to search


@lru_cache
def _model() -> TextEmbedding:
    return TextEmbedding(MODEL, cache_dir=os.environ.get("EMBEDDING_CACHE"))


def _embed(texts: list[str]) -> list[str]:
    return [as_vector(v.tolist()) for v in _model().embed(texts, batch_size=16)]


def as_vector(numbers: list[float]) -> str:
    """The text form pgvector reads."""
    return "[" + ",".join(f"{n:.6g}" for n in numbers) + "]"


async def embed_passages(texts: list[str]) -> list[str]:
    return await asyncio.to_thread(_embed, texts)


async def embed_question(text: str) -> str:
    return (await asyncio.to_thread(_embed, [QUESTION_PREFIX + text]))[0]


@lru_cache(maxsize=2000)
def _numbers(text: str) -> list[float]:
    return json.loads(_embed([text])[0])


async def closest(question: str, texts: list[str], limit: int) -> list[int]:
    """The positions of the `limit` texts closest in meaning to the question. For short lists that hardly change:
    each text is embedded once and remembered."""
    def rank() -> list[int]:
        asked = json.loads(_embed([QUESTION_PREFIX + question])[0])
        scores = [sum(a * b for a, b in zip(asked, _numbers(text), strict=True)) for text in texts]
        return sorted(range(len(texts)), key=lambda i: -scores[i])[:limit]
    return await asyncio.to_thread(rank)
