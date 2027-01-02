"""Decides whether one answer is right, by code only: no model grades another model here.

A question in questions.json says what a right answer must contain:
  numbers    each of these values, in whatever unit the answer uses ("$29.7 billion", "29,697,844 thousand")
  all        each of these words
  any        at least one of these words
  page       the document and page that hold the answer
  document   the document that must be among the sources, when several of its pages would do
A "neither" question is right when the answer gives no figure and says the data is not there.
"""

from __future__ import annotations

import re

TOLERANCE = 0.006  # 29.7 billion is right for 29,697,844,000
_UNITS = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9,
          "trillion": 1e12}
_NUMBER = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)[\s\u00a0\u202f]*(thousand|million|billion|trillion|bn|mn|[kmb](?![a-z]))?", re.I)
_REFUSAL = re.compile(r"\b(not|no|cannot|can't|don't|doesn't|isn't|unable|only answer)\b", re.I)


def numbers_in(text: str) -> list[float]:
    found = []
    for digits, unit in _NUMBER.findall(text.replace("\u202f", " ")):
        value = float(digits.replace(",", ""))
        found.append(value * _UNITS.get((unit or "").lower(), 1))
        if not unit:  # a table headed "in millions" leaves the unit out of the cell
            found += [value * 1e3, value * 1e6]
    return found


def has_number(wanted: float, found: list[float]) -> bool:
    return any(abs(value - wanted) <= abs(wanted) * TOLERANCE for value in found)


def title_key(title: str) -> str:
    """"Coca-Cola 2021 10-K" and "COCACOLA 2021 10K" are the same filing."""
    return re.sub(r"[^a-z0-9]", "", title.lower())


def is_correct(question: dict, answer: str, rows: list[dict], route: str | None) -> bool:
    if question["kind"] == "neither":
        return route == "neither" or bool(_REFUSAL.search(answer)) and not rows
    text = answer.lower().replace("\u2011", "-").replace("\u00a0", " ").replace("\u202f", " ")
    shown = numbers_in(text) + [float(v) for row in rows[:50] for v in row.values()
                                if isinstance(v, (int, float)) and not isinstance(v, bool)]
    shown += [-v for v in shown]
    row_text = " ".join(str(v) for row in rows[:50] for v in row.values()).lower()
    return (all(has_number(n, shown) for n in question.get("numbers", []))
            and all(w.lower() in text or w.lower() in row_text for w in question.get("all", []))
            and ("any" not in question or any(w.lower() in text for w in question["any"])))


def right_source(question: dict, sources: list[dict]) -> bool | None:
    """Whether a source shown to the reader is the right page (or document). None when the question has none."""
    if "page" in question:
        title, page = question["page"]
        return any(title_key(title) in title_key(s["title"]) and s["page"] == page for s in sources)
    if "document" in question:
        return any(title_key(question["document"]) in title_key(s["title"]) for s in sources)
    return None


def sourced_statements(answer: str) -> tuple[int, int]:
    """How many of an answer's sentences and list items end with a source number, and how many there are."""
    text = re.sub(r"([.!?])((?: \[\d+\])+)", r"\2\1", answer)          # "It fell. [2]" is "It fell [2]."
    statements = [s for s in re.split(r"(?<=[.!?\]])\s+(?=[A-Z*])|\n+", text) if re.search(r"\w", s)]
    statements = [s for s in statements if not s.rstrip("* ").endswith(":")]      # "The five largest were:"
    return sum(bool(re.search(r"\[\d+\]", s)) for s in statements), len(statements)
