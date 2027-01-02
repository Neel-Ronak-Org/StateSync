"""The evaluation's own scoring (evals/score.py): a wrong score would mislead every later change."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EVALS = Path(__file__).resolve().parents[2] / "evals"
sys.path.insert(0, str(EVALS))

from score import is_correct, right_source, sourced_statements  # noqa: E402

NETFLIX = {"kind": "database", "numbers": [29697844000]}


@pytest.mark.parametrize("answer, right", [
    ("Netflix's revenue was $29.7 billion.", True),
    ("Revenue came to 29,697,844 thousand dollars.", True),
    ("It was $29,697,844,000.", True),
    ("Revenue was $29.7 million.", False),
    ("Revenue was $31.6 billion.", False),
    ("No figure is available.", False),
])
def test_a_number_counts_in_any_unit_but_not_at_the_wrong_scale(answer, right):
    assert is_correct(NETFLIX, answer, [], "sql") is right


def test_a_number_shown_only_in_the_result_table_counts():
    assert is_correct(NETFLIX, "See the table.", [{"revenue": 29697844000}], "sql")


def test_every_required_word_must_be_there():
    question = {"kind": "documents", "all": ["Apple", "Sony"], "any": ["HP", "LG"]}
    assert is_correct(question, "Apple, Sony and LG.", [], "docs")
    assert not is_correct(question, "Apple and LG.", [], "docs")
    assert not is_correct(question, "Apple and Sony.", [], "docs")


def test_a_question_the_data_cannot_answer_is_right_only_when_it_is_declined():
    question = {"kind": "neither"}
    assert is_correct(question, "That is not in the connected data.", [], "sql")
    assert is_correct(question, "I answer questions about your data.", [], "neither")
    assert not is_correct(question, "Tesla's revenue was $81.5 billion.", [], "sql")


def test_the_source_must_be_the_right_page_of_the_right_filing():
    page = {"page": ["Coca-Cola 2021 10-K", 35]}
    assert right_source(page, [{"title": "COCACOLA 2021 10K", "page": 35}])
    assert not right_source(page, [{"title": "COCACOLA 2022 10K", "page": 35}])
    assert right_source({"document": "Coca-Cola 2021 10-K"}, [{"title": "COCACOLA 2021 10K", "page": 2}])
    assert right_source({}, []) is None


@pytest.mark.parametrize("answer, counted", [
    ("It closed 257 stores [1]. Sales fell.", (1, 2)),
    ("The largest were:\n- Apple [1]\n- Sony [2] [3]", (2, 2)),
    ("Sales fell in the U.S. by 3% [1]. [2] Costs rose.", (1, 2)),
])
def test_statements_with_a_source_are_counted(answer, counted):
    assert sourced_statements(answer) == counted


def test_the_questions_are_well_formed():
    questions = json.loads((EVALS / "questions.json").read_text())
    assert len(questions) == 40 and len({q["id"] for q in questions}) == 40
    for question in questions:
        assert question["kind"] == "neither" or question.keys() & {"numbers", "all", "any"}, question["id"]
