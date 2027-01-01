"""
Turning text into numbers that can be compared by meaning. A small model (67 MB) runs inside this process on the
CPU, so documents are not sent anywhere to be searched and there is no model server to run.
The vectors have 384 numbers (passages.embedding in schema.sql); another model means embedding every document again.
"""

from __future__ import annotations

import asyncio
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
