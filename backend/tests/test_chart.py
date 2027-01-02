"""Which chart a result gets (pipeline/chart.py)."""

import pytest

from statesync.pipeline.chart import build_chart


def rows(columns: str, *values: tuple) -> tuple[list[dict], list[str]]:
    names = columns.split()
    return [dict(zip(names, row, strict=True)) for row in values], names


def shape(chart: dict) -> tuple:
    return chart["mark"], {channel: axis["field"] for channel, axis in chart["encoding"].items()}


def test_an_amount_for_each_name_is_bars_largest_first():
    chart = build_chart(*rows("ticker company net_income unit", ("KO", "Coca-Cola", 9, "USD"),
                              ("NKE", "Nike", 6, "USD")))
    assert shape(chart) == ("bar", {"x": "net_income", "y": "company"})
    assert chart["encoding"]["y"]["sort"] == "-x" and chart["encoding"]["x"]["title"] == "Net income"


def test_an_amount_over_years_is_a_line_for_each_name():
    chart = build_chart(*rows("year company revenue", (2022, "Nike", 1), (2022, "AMD", 2), (2023, "Nike", 3),
                              (2023, "AMD", 4)))
    assert shape(chart) == ("line", {"x": "year", "y": "revenue", "color": "company"})
    assert chart["encoding"]["x"]["type"] == "ordinal"


def test_dates_are_a_time_axis():
    chart = build_chart(*rows("day orders", ("2026-01-01", 5), ("2026-01-02", 7)))
    assert shape(chart) == ("line", {"x": "day", "y": "orders"}) and chart["encoding"]["x"]["type"] == "temporal"


@pytest.mark.parametrize("result", [
    rows("total", (5,)),                                                      # one figure
    rows("company revenue margin", ("Nike", 1, 2), ("AMD", 3, 4)),            # two amounts
    rows("company city", ("Nike", "Beaverton"), ("AMD", "Santa Clara")),      # no amount
    rows("city total", ("Pune", 1), ("Pune", 2)),                             # the same name twice
    rows("year total", (2022, 1), (2022, 2), (2023, 3)),                      # the same year twice
    rows("company total", *((f"c{n}", n) for n in range(50)))])               # too many bars to read
def test_anything_else_is_left_to_the_table(result):
    assert build_chart(*result) is None
