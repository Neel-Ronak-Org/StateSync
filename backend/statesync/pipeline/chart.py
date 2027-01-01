"""
Choosing a chart for a result, by looking at the result. No model is asked: which column is the time and which the
amount can be read from the rows, and a wrong chart is worse than none.

- One amount for each of a few named things: bars, largest first.
- One amount over time, for one or a few things: a line each.
- Anything else, including two amounts that may have different units: no chart. The table is always there.
"""

from __future__ import annotations

import re
from typing import Any

BARS_MAX = 20
LINES_MAX = 8

_YEAR = re.compile(r"(^|_)(year|yr|fy)(_|$)", re.I)
_ID = re.compile(r"(^|_)(id|number|code)$", re.I)
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}([T ]|$)")


def build_chart(rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any] | None:
    """A Vega-Lite chart of the rows, or None when no simple chart would show them truthfully."""
    varying = [c for c in columns if len({r[c] for r in rows if _plain(r[c])}) > 1]     # a unit column says nothing
    kinds = {c: _kind(c, [r[c] for r in rows if r[c] is not None]) for c in varying}
    amounts, times, names = ([c for c in varying if kinds[c] == kind] for kind in ("amount", "time", "name"))
    if len(amounts) != 1:
        return None
    amount = _axis(amounts[0], "quantitative")
    names.sort(key=lambda n: (bool(_ID.search(n)), -max(len(str(r[n])) for r in rows)))    # "Coca-Cola", not "KO"

    label = next((n for n in names if _unique(rows, n)), None)
    if label:
        return _chart("bar", rows, x=amount, y=_axis(label, "nominal", sort="-x")) if len(rows) <= BARS_MAX else None
    time = next((t for t in times if _unique(rows, t, *names[:1])), None)
    if time is None or len({r[n] for r in rows for n in names[:1]}) > LINES_MAX:
        return None
    is_year = isinstance(rows[0][time], int)
    lines = {"color": _axis(names[0], "nominal")} if names else {}
    return _chart("line", rows, x=_axis(time, "ordinal" if is_year else "temporal"), y=amount, **lines)


def _kind(column: str, values: list[Any]) -> str:
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
        if _YEAR.search(column) and all(isinstance(v, int) for v in values):
            return "time"
        return "name" if _ID.search(column) else "amount"
    if all(isinstance(v, str) and _DATE.match(v) for v in values):
        return "time"
    return "name" if all(isinstance(v, str) for v in values) else "other"


def _plain(value: Any) -> bool:
    return value is not None and not isinstance(value, (list, dict))


def _unique(rows: list[dict[str, Any]], *columns: str) -> bool:
    return len({tuple(r[c] for c in columns) for r in rows}) == len(rows)


def _axis(column: str, kind: str, **extra: str) -> dict[str, str]:
    title = column.replace("_", " ")
    return {"field": column, "type": kind, "title": title[:1].upper() + title[1:], **extra}


def _chart(mark: str, rows: list[dict[str, Any]], **encoding: dict[str, str]) -> dict[str, Any]:
    return {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "mark": mark, "data": {"values": rows},
            "encoding": encoding}
