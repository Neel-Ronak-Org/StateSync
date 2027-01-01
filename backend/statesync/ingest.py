"""
Turning an uploaded file into searchable passages.

The parser (an isolated container, parser/server.py) gives back text page by page. It is cut into passages small
enough for the embedding model and large enough to mean something:

- a passage never spans two pages, so a source can name one page;
- paragraphs are packed together up to PASSAGE_CHARS; a longer one is cut at a sentence end, a line break or a space;
- consecutive passages of a page overlap a little, so a sentence cut in two is whole in one of them;
- fragments (page numbers, running headers) are dropped.
"""

from __future__ import annotations

import asyncio
import logging
import time
import unicodedata
from typing import Any

from statesync.store import library

logger = logging.getLogger(__name__)

PASSAGE_CHARS = 1400      # about 350 tokens; the embedding model reads 512
OVERLAP_CHARS = 200
MIN_CHARS = 40
BATCH = 16                # passages embedded and stored at a time
FILENAME_MAX = 200

_BREAK = "\n\n"
_tasks: set[asyncio.Task] = set()     # asyncio keeps only weak references to running tasks


def start(document: dict, pages: list[dict[str, Any]]) -> None:
    """Read a document in the background; it ends up `ready` or `failed`."""
    task = asyncio.create_task(_ingest(document, pages))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def _ingest(document: dict, pages: list[dict[str, Any]]) -> None:
    started, document_id = time.monotonic(), document["document_id"]
    try:
        passages = cut(pages)
        for i in range(0, len(passages), BATCH):
            await library.add_passages(document, passages[i:i + BATCH])
        await library.finish_document(document_id)
        logger.info("read %s: %d pages, %d passages, %.1f s", document_id, len(pages), len(passages),
                    time.monotonic() - started)
    except Exception:
        logger.exception("reading %s failed", document_id)
        await library.finish_document(document_id, error="The document could not be processed.")


# ── Cutting pages into passages ──────────────────────────────────────────────

def cut(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Passages as {ordinal, page, text}, in reading order."""
    passages: list[dict[str, Any]] = []
    for page in pages:
        previous = ""
        for body in _bodies(page["text"], PASSAGE_CHARS - OVERLAP_CHARS - len(_BREAK)):
            if len(body) < MIN_CHARS:
                continue
            overlap = _tail(previous, OVERLAP_CHARS)
            passages.append({"ordinal": len(passages), "page": page["page"],
                             "text": overlap + _BREAK + body if overlap else body})
            previous = body
    return passages


def _bodies(text: str, limit: int) -> list[str]:
    """One page's paragraphs packed into pieces of at most `limit` characters."""
    bodies: list[str] = []
    for paragraph in _paragraphs(text):
        for piece in _split_long(paragraph, limit):
            if bodies and len(bodies[-1]) + len(_BREAK) + len(piece) <= limit:
                bodies[-1] += _BREAK + piece
            else:
                bodies.append(piece)
    return bodies


def _paragraphs(text: str) -> list[str]:
    """Blocks separated by blank lines, with runs of spaces inside a line collapsed."""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return [block.strip("\n") for block in "\n".join(lines).split("\n\n") if block.strip()]


def _split_long(text: str, limit: int) -> list[str]:
    """Pieces of at most `limit` characters, cut at a sentence end if there is one, else a line, else a word."""
    pieces = []
    while len(text) > limit:
        window = text[:limit]
        sentence = max(window.rfind(end) for end in (". ", "? ", "! "))
        cut_at = next((at + 1 for at in (sentence, window.rfind("\n"), window.rfind(" ")) if at > 0), limit)
        pieces.append(text[:cut_at].strip())
        text = text[cut_at:].strip()
    return [p for p in [*pieces, text] if p]


def _tail(text: str, limit: int) -> str:
    """The end of `text`, at most `limit` characters, starting at a word."""
    if len(text) <= limit:
        return text
    return text[-limit:].partition(" ")[2].strip()


# ── Names ────────────────────────────────────────────────────────────────────

def safe_filename(name: str) -> str:
    """The base name only: no folders, no control characters."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    base = "".join(ch for ch in base if unicodedata.category(ch) != "Cc").strip(" .")
    return base[:FILENAME_MAX] or "document"


def title_from(filename: str) -> str:
    """"q3_report-final.pdf" -> "q3 report final"."""
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    return " ".join(stem.replace("_", " ").replace("-", " ").split()) or "Untitled document"
