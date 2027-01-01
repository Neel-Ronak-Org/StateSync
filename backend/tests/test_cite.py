"""The source numbers in an answer (pipeline/cite.py): only real ones are shown, in the order they appear."""

from __future__ import annotations

import pytest

from statesync.pipeline.cite import SourceNumbers


def shown(text: str, given: int = 5, pieces_of: int = 1000) -> tuple[str, list[int]]:
    numbers = SourceNumbers(given)
    out = [numbers.read(text[i:i + pieces_of]) for i in range(0, len(text), pieces_of)]
    return "".join(out) + numbers.rest(), numbers.cited


@pytest.mark.parametrize("pieces_of", [1, 3, 1000])      # however the text happens to be cut while it is written
def test_sources_are_renumbered_in_the_order_they_appear(pieces_of):
    text = "It closed 257 stores [4]. Sales fell [2][4], as it expected [4, 1]."
    assert shown(text, pieces_of=pieces_of) == (
        "It closed 257 stores [1]. Sales fell [2] [1], as it expected [1] [3].", [4, 2, 1])


@pytest.mark.parametrize("pieces_of", [1, 1000])
def test_a_number_that_was_never_given_disappears(pieces_of):
    assert shown("Sales fell [7]. Costs rose [1][0].", pieces_of=pieces_of) == ("Sales fell. Costs rose [1].", [1])


def test_the_form_gpt_oss_falls_back_to_is_read():
    assert shown("Sales fell【3†L1-L4】 and costs rose 【3】.") == ("Sales fell [1] and costs rose [1].", [3])


def test_other_brackets_are_left_alone():
    text = "The plan [see below] covers [A] and ends with ["
    assert shown(text, pieces_of=1) == (text, [])
