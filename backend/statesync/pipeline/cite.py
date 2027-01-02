"""
The numbers in an answer that say where each statement comes from.

The writer reads numbered sources (a page of a document, or the query's result) and puts "[2]" after what it took from
source 2. Code checks each number while the text is passed on: one that was never given is removed, and the others are
renumbered in the order they appear, so that the list under the answer reads 1, 2, 3 and holds only what was cited.

This says which page a statement is said to come from, not that the page says so. Figures are checked against the cited
pages (numbers.py); for everything else the person can open the page's text from the number.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from statesync.pipeline.state import Run

NO_PAGE_CITED = "No page is given as the source of this answer, so check it before you rely on it."

# "[2]", "[1, 3]", and the "【2】" or "【2†L4】" that gpt-oss models fall back to, with the space before
_MARK = re.compile(r"[ \u00a0\u202f]*[\[【](\d{1,2}(?:\s*,\s*\d{1,2})*)(?:†[^\]】\n]*)?[\]】]")
_MAYBE_A_MARK = re.compile(r"[ \u00a0\u202f]*(?:[\[【][^\]】\n]{0,30})?$")      # at the end of what has come so far


@dataclass
class Source:
    """Something the writer reads: how it is listed under the answer, and its text."""
    listed: dict[str, Any]
    text: str


class SourceNumbers:
    """Checks and renumbers the source numbers of one answer, piece by piece as it is written."""

    def __init__(self, given: int) -> None:
        self.cited: list[int] = []     # the numbers the model used, in order; the first is shown as [1]
        self._given = given
        self._held = ""                # text that may be the start of a number

    def read(self, piece: str) -> str:
        """What can be shown now that `piece` has come."""
        text = self._held + piece
        ready = _MAYBE_A_MARK.search(text).start()
        self._held = text[ready:]
        return _MARK.sub(self._renumbered, text[:ready])

    def rest(self) -> str:
        """What was still held when the text ended."""
        text, self._held = self._held, ""
        return _MARK.sub(self._renumbered, text)

    def _renumbered(self, mark: re.Match) -> str:
        shown = ""
        for number in map(int, mark[1].split(",")):
            if 1 <= number <= self._given:
                if number not in self.cited:
                    self.cited.append(number)
                shown += f" [{self.cited.index(number) + 1}]"
        return shown


def page_sources(run: Run, read: int) -> list[Source]:
    """The pages of the first `read` passages, best first. Passages of one page are one source."""
    pages: dict[tuple[str, int | None], Source] = {}
    for p in run.passages[:read]:
        source = pages.setdefault((p.document_id, p.page), Source(
            {"kind": "passage", "ref": p.passage_id, "title": p.title, "page": p.page}, ""))
        source.text += ("\n[...]\n" if source.text else "") + p.content
    return list(pages.values())
