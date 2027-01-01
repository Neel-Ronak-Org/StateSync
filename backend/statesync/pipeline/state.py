"""
Everything known about one question while it is being answered. Each step reads what it needs from the Run and
writes what it found; nothing passes between steps any other way.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

from statesync.company_db import Table

Route = Literal["sql", "docs", "hybrid", "neither"]


@dataclass
class Passage:
    """A piece of one page of a document."""
    passage_id: str
    document_id: str
    title: str
    page: int | None
    content: str
    score: float                       # closeness in meaning to the search text, 0 to 1
    relevance: float | None = None     # Jev's probability that it holds what the question needs
    rank_searched: int = 0             # its place before Jev re-ordered the list, from 1
    by_words: bool = False             # found by the words it shares with the question, not by its meaning


@dataclass
class Failure:
    """A query that did not give an answer, and what the next attempt is told about it."""
    sql: str
    category: str                      # errors.py
    message: str
    hint: str
    sqlstate: str | None = None


@dataclass
class Run:
    question: str                      # as typed
    workspace: dict[str, Any]
    history: list[dict[str, Any]] = field(default_factory=list)   # the last few turns, oldest first
    tell: Callable[[dict[str, Any]], None] = lambda _: None       # passes news on while the person waits (api/ask.py)

    standalone: str = ""               # the question with "it" and "that year" filled in
    route: Route | None = None
    database_part: str = ""            # what the database is asked; the whole question unless it was split
    documents_part: str = ""
    documents_need_answer: bool = False   # the documents part is about something the database must name first
    router: dict[str, Any] = field(default_factory=dict)          # what the router read and decided
    router_passages: list[Passage] = field(default_factory=list)  # the best matches for the whole question

    tables: list[Table] = field(default_factory=list)             # those the question may need, with their notes
    sql: str | None = None             # the query whose result is shown
    columns: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    verified: bool = False             # the SQL is an approved example
    samples: list[dict[str, Any]] = field(default_factory=list)   # rows looked at after a first query failed
    failures: list[Failure] = field(default_factory=list)

    passages: list[Passage] = field(default_factory=list)
    search: dict[str, Any] = field(default_factory=dict)          # the document search, stage by stage

    answer: str = ""
    citations: list[dict[str, Any]] = field(default_factory=list)   # what it rests on, as listed below it (cite.py)
    figures: dict[str, Any] = field(default_factory=dict)         # every figure in the answer, traced (numbers.py)
    chart: dict[str, Any] | None = None
    caveats: list[str] = field(default_factory=list)

    model_calls: list[dict[str, Any]] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)     # {"name", "ms"} in order

    @contextmanager
    def timed(self, name: str) -> Iterator[None]:
        """Say that a step begins, and record how long it took."""
        self.tell({"step": name})
        started = time.monotonic()
        try:
            yield
        finally:
            self.steps.append({"name": name, "ms": int((time.monotonic() - started) * 1000)})

    @property
    def last_failure(self) -> Failure | None:
        """Why there is no result, when there is none."""
        return self.failures[-1] if self.failures and self.sql is None else None
