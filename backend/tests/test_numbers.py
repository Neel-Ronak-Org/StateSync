"""Every figure in an answer traced to its source (pipeline/numbers.py).

It has to be right in both directions: a figure that is in the result must match, or every answer gets a false
warning, and a figure that is not must be flagged, or the check is decoration.
"""

from __future__ import annotations

from statesync.pipeline import numbers as g


def trace(text, rows, columns, question="", pages=None):
    return g.trace_figures(text, rows, columns, question, pages or {})


ROWS = [{"city": "Mumbai", "n": 134, "total": 1204321.0, "share": 0.3351},
        {"city": "Delhi", "n": 133, "total": 35687.5, "share": 0.2963}]
COLS = ["city", "n", "total", "share"]


def _texts(text: str) -> list[str]:
    return [m.text for m in g.extract_mentions(text)]


def test_identifiers_dates_and_years_are_not_figures():
    assert _texts("Seller S001 and LP003 on 2026-09-01 at 14:30, order_12, in 2025 and 03/04/2026.") == []


def test_numbered_list_markers_are_not_figures():
    # A ranked answer's "1." and "2." were flagged as unfound figures.
    text = "Top categories:\n1. **health_beauty** - 1,441,248.07\n2) watches_gifts - 9.22%\n  3. bed_bath - 3 items"
    assert _texts(text) == ["1,441,248.07", "9.22%", "3"]


def test_formats_are_read_with_their_scale_and_precision():
    text = "R$ 1.2M, 3k items, 45%, 12.5 percent, 1,234.56, -7 and 2 lakh"
    mentions = {m.text: m for m in g.extract_mentions(text)}
    assert mentions["1.2M"].value == 1_200_000 and mentions["1.2M"].tolerance == 50_000
    assert mentions["3k"].value == 3000
    assert mentions["45%"].percent and mentions["12.5 percent"].percent
    assert mentions["1,234.56"].value == 1234.56 and mentions["1,234.56"].tolerance == 0.005
    assert mentions["-7"].value == -7
    assert mentions["2 lakh"].value == 200_000


def test_figures_in_the_result_match_cells_totals_and_percentages():
    text = "Mumbai leads with 1.2M across 134 orders (33.5%); together 267 orders and 1,240,008.5 in total."
    result = trace(text, ROWS, COLS)
    assert result["unmatched"] == []
    sources = {f["text"]: f["source"] for f in result["figures"]}
    assert sources["1.2M"] == {"kind": "cell", "row": 0, "column": "total"}
    assert sources["33.5%"] == {"kind": "cell", "row": 0, "column": "share"}
    assert sources["267"] == {"kind": "aggregate", "aggregate": "sum", "column": "n"}
    assert sources["1,240,008.5"]["aggregate"] == "sum"


def test_invented_figures_are_flagged():
    result = trace("Mumbai grew 12% and averages 4,105 per order.", ROWS, COLS)
    assert result["unmatched"] == ["12%", "4,105"]
    assert "figures not found in the result (12%, 4,105)" in g.caveat(result["unmatched"], result=True, pages=False)
    assert "a figure not found in the result or the cited pages (12%)" in g.caveat(["12%"], result=True, pages=True)


def test_precision_decides_the_match():
    assert trace("about 1.2M", [{"v": 1_230_000}], ["v"])["unmatched"] == []
    assert trace("exactly 1,200,000", [{"v": 1_230_000}], ["v"])["unmatched"] == ["1,200,000"]
    assert trace("35,687.49", ROWS, COLS)["unmatched"] == ["35,687.49"]


def test_the_question_and_the_cited_pages_are_sources_too():
    result = trace("The top 5 cities; the SLA is 36 hours.", ROWS, COLS, question="top 5 cities",
                   pages={2: "Metro NCR | 36 hours | 2% penalty"})
    assert [f["source"] for f in result["figures"]] == [{"kind": "question"}, {"kind": "page", "number": 2}]


def test_a_table_in_millions_matches_an_amount_in_words():
    pages = {1: "Free cash flow | 5,855 | 7,012\nStores closed | 12"}
    assert trace("It was $5,855 million, or $5.86 billion. [1]", [], [], pages=pages)["unmatched"] == []
    assert trace("It was $12 million. [1]", [], [], pages=pages)["unmatched"] == ["12 million"]


def test_source_numbers_are_not_figures():
    assert _texts("It closed 257 stores [2], all in the United States [1][3].") == ["257"]


def test_figures_inside_text_values_and_unicode_dates_are_not_flagged():
    rows = [{"name": "Seller Store 28", "day": "2026-09-20", "total": 31642}]
    result = trace("Seller Store 28 leads on 2026\u201109\u201120 with 31,642.", rows, ["name", "day", "total"])
    assert result["unmatched"] == []
    assert [f["source"]["kind"] for f in result["figures"]] == ["text", "cell"]


def test_arithmetic_on_traced_figures_is_derived_not_invented():
    rows = [{"delivered": 96478, "total": 99441}]
    result = trace("96,478 of 99,441 were delivered, about 97.0%; 2,963 were not.", rows, ["delivered", "total"])
    assert result["unmatched"] == []
    assert [f["source"]["kind"] for f in result["figures"]] == ["cell", "cell", "derived", "derived"]
    assert trace("96,478 of 99,441, about 91.0%.", rows, ["delivered", "total"])["unmatched"] == ["91.0%"]


def test_no_figures_no_caveat():
    assert trace("Mumbai leads.", ROWS, COLS) == {"figures": [], "matched": 0, "unmatched": []}


def test_offsets_point_at_the_figure_in_the_text():
    text = "Delhi had 133 orders."
    figure = trace(text, ROWS, COLS)["figures"][0]
    assert text[figure["start"]:figure["end"]].strip() == "133"
