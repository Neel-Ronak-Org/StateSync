"""
Questions from start to finish: asked through the API, answered from a real database and a real document search.
The models are played, so each test decides what they say and checks what the code does with it.
"""

from __future__ import annotations

import json

import pytest

from statesync import llm
from statesync.pipeline.write_answer import OUT_OF_SCOPE
from statesync.pipeline.write_sql import RETRY_CAVEAT
from statesync.store import library

BY_CUSTOMER = ("SELECT c.name, sum(o.total) AS spent FROM orders o JOIN customers c ON c.id = o.customer_id "
               "GROUP BY c.name ORDER BY spent DESC")


def written(text: str, chart: dict | None = None) -> str:
    return json.dumps({"answer_text": text, "chart": chart})


@pytest.fixture
def ask(api, workspace):
    async def send(question: str, session_id: str = "s1") -> dict:
        reply = await api.post("/ask", json={"question": question, "session_id": session_id,
                                             "workspace_id": workspace["workspace_id"]})
        assert reply.status_code == 200, reply.text
        return reply.json()
    return send


@pytest.fixture
async def policy(workspace, word_vectors) -> None:
    """Two documents the workspace searches."""
    folder = await library.create_folder("Policies")
    await library.set_workspace_folders(workspace["workspace_id"], [folder["folder_id"]])
    documents = {"Returns policy": ["Large refunds need approval from a manager.", "Gifts cannot be returned."],
                 "Customer notes": ["Ben prefers deliveries on Saturday mornings."]}
    for title, pages in documents.items():
        document = await library.start_document(folder["folder_id"], title=title, filename=title,
                                                content_type="text/plain", pages=len(pages), size=1, sha256=title)
        await library.add_passages(document, [{"ordinal": n, "page": n + 1, "text": t} for n, t in enumerate(pages)])
        await library.finish_document(document["document_id"])


# ── From the database ────────────────────────────────────────────────────────

async def test_a_database_question(ask, model, played_jev):
    model.replies["sql"] = ["SELECT name FROM customers", f"```sql\n{BY_CUSTOMER};\n```"]
    chart = {"mark": "bar", "encoding": {"x": {"field": "name", "type": "nominal"},
                                         "y": {"field": "spent", "type": "quantitative"}}}
    model.replies["answer"] = [written("Ben spent most: 50, against 10 for Asha.", chart)]
    turn = await ask("Who spent most?")
    assert (turn["route"], turn["sql"], turn["turn_index"]) == ("sql", BY_CUSTOMER, 1)
    assert turn["rows"] == [{"name": "Ben", "spent": 50}, {"name": "Asha", "spent": 10}]
    assert turn["chart"]["data"] == {"values": turn["rows"]}
    assert turn["citations"] == [{"kind": "sql", "ref": BY_CUSTOMER}]
    assert turn["trace"]["figures"]["unmatched"] == [] and turn["trace"]["caveats"] == []
    assert turn["trace"]["samples"][0]["table"] == "customers"
    assert "Asha" in model.prompts["sql"][1]                             # the second draft has seen real rows
    assert "orders(id, customer_id, total" in played_jev.situations[0]   # the router has seen the tables
    assert "customers.city: Delhi, Pune" in played_jev.situations[0]     # and what the rows cover


async def test_an_approved_answer_runs_as_it_is(api, workspace, ask, model, played_jev):
    await api.post(f"/workspaces/{workspace['workspace_id']}/examples",
                   json={"question": "Who spent most?", "sql": BY_CUSTOMER})
    model.replies["answer"] = [written("Ben.")]
    turn = await ask("who spent MOST")
    assert turn["trace"]["verified"] and turn["sql"] == BY_CUSTOMER and "sql" not in model.prompts


async def test_a_failed_query_is_corrected_and_the_answer_says_so(ask, model, played_jev):
    model.replies["sql"] = ["SELECT o.amount FROM orders o", "SELECT o.amount FROM orders o", BY_CUSTOMER]
    model.replies["answer"] = [written("Ben.")]
    turn = await ask("Who spent most?")
    assert [f["category"] for f in turn["trace"]["failures"]] == ["unknown_column"]
    assert "column o.amount does not exist" in model.prompts["sql"][2] and turn["sql"] == BY_CUSTOMER
    assert turn["trace"]["caveats"] == [RETRY_CAVEAT]


async def test_an_empty_result_is_questioned_once_and_then_believed(ask, model, played_jev):
    nobody = "SELECT name FROM customers WHERE city = 'Goa'"
    model.replies["sql"] = [nobody, nobody, nobody]
    model.replies["answer"] = [written("No customers in Goa were found.")]
    turn = await ask("Which customers live in Goa?")
    assert turn["sql"] == nobody and turn["rows"] == [] and len(model.prompts["sql"]) == 3
    assert "matched no records" in model.prompts["answer"][0]


async def test_after_four_failures_the_person_is_told_and_no_model_makes_something_up(ask, model, played_jev):
    model.replies["sql"] = ["SELECT nope FROM orders"] * 5
    turn = await ask("Who spent most?")
    assert turn["sql"] is None and turn["citations"] == [] and len(turn["trace"]["failures"]) == 4
    assert "couldn't write a query" in turn["answer"] and "answer" not in model.prompts


async def test_a_request_to_change_data_is_refused_at_once(ask, model, played_jev):
    model.replies["sql"] = ["DELETE FROM orders"] * 2
    turn = await ask("Delete every order")
    assert "only run single queries that read" in turn["answer"] and len(turn["trace"]["failures"]) == 1


async def test_a_figure_that_is_not_in_the_result_is_pointed_out(ask, model, played_jev):
    model.replies["sql"] = [BY_CUSTOMER] * 2
    model.replies["answer"] = [written("Ben spent 50, up 12%.")]
    turn = await ask("Who spent most?")
    assert turn["trace"]["figures"]["unmatched"] == ["12%"] and "12%" in turn["trace"]["caveats"][0]


# ── From the documents ───────────────────────────────────────────────────────

async def test_a_documents_question_reads_the_passages_in_jevs_order(ask, policy, model, played_jev):
    played_jev.route, played_jev.finds = "docs", "Gifts cannot"
    model.replies["answer"] = [written("Gifts cannot be returned.")]
    turn = await ask("What is the returns policy on large refunds for gifts?")
    passages = turn["trace"]["passages"]
    assert (passages[0]["page"], passages[0]["relevance"]) == (2, 0.9) and passages[0]["rank_searched"] > 0
    assert turn["citations"][0]["title"] == "Returns policy" and turn["citations"][0]["page"] == 2
    context = model.prompts["answer"][0]
    assert context.index("Gifts cannot") < context.index("Large refunds")
    assert turn["sql"] is None and "sql" not in model.prompts


async def test_data_the_database_lacks_is_looked_for_in_the_documents(ask, policy, model, played_jev):
    model.replies["sql"] = ["SELECT 'none' AS answer"]
    model.replies["answer"] = [written("A manager must approve it.")]
    turn = await ask("Who approves large refunds?")
    assert turn["route"] == "sql" and turn["citations"][0]["kind"] == "passage"
    assert "does not hold the data" in model.prompts["answer"][0]


# ── From both, or neither ────────────────────────────────────────────────────

async def test_a_question_for_both_sources_is_split(ask, policy, model, played_jev):
    played_jev.route = "both"
    model.replies["split"] = [json.dumps({"database": "Who spent most?", "documents": "Who approves large refunds?"})]
    model.replies["sql"] = [BY_CUSTOMER] * 2
    model.replies["answer"] = [written("Ben; a manager approves refunds.")]
    turn = await ask("Who spent most, and who approves large refunds?")
    assert turn["trace"]["database_part"] == "Who spent most?"
    assert turn["trace"]["search"]["text"] == "Who approves large refunds?"
    assert {c["kind"] for c in turn["citations"]} == {"sql", "passage"}


async def test_a_documents_part_that_depends_on_the_database_waits_for_its_answer(ask, policy, model, played_jev):
    played_jev.route, played_jev.needs_answer = "both", 0.8
    model.replies["split"] = [json.dumps({"database": "Who spent most?",
                                          "documents": "When does that customer prefer deliveries?"})]
    model.replies["sql"] = [BY_CUSTOMER] * 2
    model.replies["follow-up"] = ["When does Ben prefer deliveries?"]
    model.replies["answer"] = [written("Ben, on Saturdays.")]
    turn = await ask("When does the customer who spent most prefer deliveries?")
    assert '"Ben"' in model.prompts["follow-up"][0]
    assert turn["trace"]["passages"][0]["title"] == "Customer notes"


async def test_when_jev_is_down_both_sources_are_searched(ask, policy, model, played_jev):
    played_jev.down = True
    model.replies["split"] = ["no idea"]
    model.replies["sql"] = [BY_CUSTOMER] * 2
    model.replies["answer"] = [written("Ben.")]
    turn = await ask("Who spent most?")
    assert turn["route"] == "hybrid" and turn["trace"]["router"]["unavailable"] == "HTTP 503"
    assert turn["rows"] and turn["trace"]["passages"][0]["relevance"] is None


async def test_a_question_neither_source_holds_gets_a_fixed_reply(ask, model, played_jev):
    played_jev.route = "neither"
    turn = await ask("What will the weather be?")
    assert turn["answer"] == OUT_OF_SCOPE and turn["trace"]["model_calls"] == []


# ── Conversations ────────────────────────────────────────────────────────────

async def test_a_follow_up_is_completed_from_the_conversation(ask, model, played_jev):
    model.replies["sql"] = [BY_CUSTOMER] * 4
    model.replies["answer"] = [written("Ben."), written("Ben again.")]
    model.replies["follow-up"] = ["Who spent most in 2026?"]
    await ask("Who spent most?")
    turn = await ask("And in 2026?")
    assert (turn["question"], turn["standalone"], turn["turn_index"]) == ("And in 2026?", "Who spent most in 2026?", 2)
    assert "Q: Who spent most?\nA: Ben." in model.prompts["follow-up"][0]
    assert "Who spent most in 2026?" in model.prompts["sql"][2]


async def test_a_follow_up_still_runs_as_typed_when_it_cannot_be_completed(ask, model, played_jev):
    model.replies["sql"] = [BY_CUSTOMER] * 4
    model.replies["answer"] = [written("Ben.")] * 2
    model.replies["follow-up"] = [llm.Unavailable(503, "busy")]
    await ask("Who spent most?")
    assert (await ask("And in 2026?"))["standalone"] == "And in 2026?"


async def test_a_reopened_conversation_shows_what_was_shown(api, ask, model, played_jev):
    model.replies["sql"] = [BY_CUSTOMER] * 2
    model.replies["answer"] = [written("Ben.")]
    shown = await ask("Who spent most?")
    listed, = (await api.get("/conversations")).json()["conversations"]
    assert (listed["first_question"], listed["turn_count"]) == ("Who spent most?", 1)
    reopened, = (await api.get("/conversations/s1")).json()["turns"]
    assert reopened.pop("created_at") and reopened == shown
    assert (await api.get("/conversations/s1/turns/1/rows")).json() == {"rows": shown["rows"]}
    assert (await api.delete("/conversations/s1")).status_code == 204
    assert (await api.get("/conversations/s1")).json() == {"turns": []}


async def test_a_conversation_stays_in_its_workspace(api, workspace, ask, model, played_jev):
    played_jev.route = "neither"
    await ask("Hello?")
    other = (await api.post("/workspaces", json={"name": "Other", "connection_id": workspace["connection_id"]})).json()
    reply = await api.post("/ask", json={"question": "Hello?", "session_id": "s1",
                                         "workspace_id": other["workspace"]["workspace_id"]})
    assert reply.status_code == 409


async def test_when_the_language_model_is_down_the_person_is_told(api, workspace, model, played_jev):
    model.replies["sql"] = [llm.Unavailable(503, "The language model is busy right now.")]
    reply = await api.post("/ask", json={"question": "Who spent most?", "workspace_id": workspace["workspace_id"]})
    assert (reply.status_code, reply.json()["detail"]) == (503, "The language model is busy right now.")


async def test_a_blank_question_is_refused(api, workspace):
    reply = await api.post("/ask", json={"question": "  ", "workspace_id": workspace["workspace_id"]})
    assert reply.status_code == 422
