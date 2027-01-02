"""Reading what the two models send back (llm.py, jev.py)."""

from __future__ import annotations

import httpx
import pytest

from statesync import jev, llm


@pytest.mark.parametrize("reply, value", [
    ('{"a": 1}', {"a": 1}),
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ('Sure! Here it is: {"a": {"b": 2}} Hope it helps.', {"a": {"b": 2}}),
    ('{"a": "two\nlines"}', {"a": "two\nlines"}),
    ("no object", None), ("{broken", None), ("", None)])
def test_json_is_found_in_whatever_the_model_wrote_around_it(reply, value):
    assert llm.read_json(reply) == value


def test_a_code_fence_is_taken_off_and_nothing_else():
    assert llm.strip_fences("```sql\nSELECT 1\n```") == "SELECT 1"
    assert llm.strip_fences("SELECT '```'") == "SELECT '```'"


@pytest.fixture
def jev_says(monkeypatch):
    """Play the service: give each reply in turn, as (status, body)."""
    def play(*replies):
        left = list(replies)

        def answer(_: httpx.Request) -> httpx.Response:
            status, body = left.pop(0)
            return httpx.Response(status, json=body)

        client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        monkeypatch.setattr(jev, "_client", lambda: client)
        monkeypatch.setattr(jev, "RETRY_WAIT_S", 0)
    return play


QUESTIONS = {"route": jev.choice("Which?", {"sql": "the database", "docs": "the documents"}),
             "sure": jev.yes_no("Sure?")}
GOOD = (200, {"answers": {"route": {"choice": "docs", "probabilities": {"sql": 0.2, "docs": 0.8}},
                          "sure": {"noul": 0.7}}})


async def test_jevs_answers_are_read_and_a_busy_service_is_tried_twice(jev_says):
    jev_says((429, {}), GOOD)
    assert await jev.ask("...", QUESTIONS) == {"route": jev.Choice("docs", {"sql": 0.2, "docs": 0.8}), "sure": 0.7}


@pytest.mark.parametrize("replies", [
    [(503, {}), (503, {})], [(401, {})], [(200, {"answers": {}})], [(200, [])],
    [(200, {"answers": {"route": {"choice": "an option nobody offered"}, "sure": {"noul": 0.7}}})]])
async def test_anything_else_from_jev_means_unavailable(jev_says, replies):
    jev_says(*replies)
    with pytest.raises(jev.JevUnavailable):
        await jev.ask("...", QUESTIONS)
