"""Connecting a database and teaching StateSync about it, through the API."""

from __future__ import annotations

import json

import psycopg
import pytest

from statesync import db, draft_notes, llm
from statesync.store import workspaces


async def until_done(api, workspace_id: str) -> dict:
    for task in list(draft_notes._tasks):
        await task
    return (await api.get(f"/workspaces/{workspace_id}/draft")).json()["job"]


async def test_starting_again_on_an_existing_database_keeps_what_is_in_it(api, workspace, postgres_url):
    await db.close_pool()
    await db.open_pool(postgres_url)
    assert (await api.get("/workspaces")).json()["workspaces"] == [workspace]


async def test_a_connection_never_shows_its_password(api, workspace, postgres_url):
    saved = (await api.get("/connections")).json()["connections"][0]
    assert saved["username"] == "shop_reader" and not any("password" in key for key in saved)
    with psycopg.connect(postgres_url) as conn:
        stored, = conn.execute("SELECT password_enc FROM connections").fetchone()
    assert stored != "r" and len(stored) > 50


@pytest.mark.parametrize("change, status", [
    ({"name": " "}, 422), ({"host": "user@db"}, 422), ({"host": "nowhere.invalid"}, 422), ({"port": 0}, 422),
    ({"sslmode": "allow"}, 422), ({"password": "wrong"}, 422), ({"name": "Shop"}, 422)])
async def test_a_connection_that_cannot_work_is_refused_with_a_reason(api, workspace, shop, change, status):
    reply = await api.post("/connections", json={"name": "Second", **shop, **change})
    assert reply.status_code == status and reply.json()["detail"]


async def test_a_connection_in_use_cannot_be_deleted(api, workspace):
    url = f"/connections/{workspace['connection_id']}"
    refused = await api.delete(url)
    assert refused.status_code == 409 and "1 workspace uses" in refused.json()["detail"]
    await api.delete(f"/workspaces/{workspace['workspace_id']}")
    assert (await api.delete(url)).status_code == 204


async def test_the_diagram_has_the_tables_and_the_foreign_key_between_them(api, workspace):
    shape = (await api.get(f"/workspaces/{workspace['workspace_id']}/tables")).json()
    assert [t["name"] for t in shape["tables"]] == ["customers", "orders"]
    assert shape["edges"] == [{"from_table": "orders", "from_column": "customer_id",
                               "to_table": "customers", "to_column": "id"}]


async def test_drafted_notes_are_used_only_once_approved_and_never_replace_the_owners(api, workspace, model):
    workspace_id = workspace["workspace_id"]
    url = f"/workspaces/{workspace_id}"
    reply = {"tables": [{"table": "orders", "description": "Orders placed.",
                         "columns": {"total": "Order value.", "invented": "No such column."}},
                        {"table": "customers", "description": "People who buy.", "columns": {"city": "Home city."}}],
             "definitions": [{"term": "Revenue", "definition": "The sum of order totals."}]}
    model.replies["notes"] = [json.dumps(reply)]
    assert (await api.post(f"{url}/draft")).status_code == 202
    assert await until_done(api, workspace_id) == {"state": "done", "done": 1, "total": 1, "error": None}
    assert "'Pune'" in model.prompts["notes"][0]                                # real values, so codes can be explained

    notes = {(n["table_name"], n["column_name"]): n for n in (await api.get(f"{url}/notes")).json()["notes"]}
    assert notes[("orders", "total")]["description"] == "Order value." and len(notes) == 10
    assert (await workspaces.what_is_known(workspace_id))["orders", "total"]["note"] is None    # not approved yet

    await api.put(f"{url}/notes", json={"items": [
        {"table_name": "orders", "column_name": "total", "description": "Value in rupees."}]})
    await api.put(f"{url}/definitions", json={"items": [{"term": "revenue", "definition": "Totals, without tax."}]})
    model.replies["notes"] = [json.dumps(reply)]
    await api.post(f"{url}/draft")
    await until_done(api, workspace_id)
    approved = (await api.post(f"{url}/approve")).json()
    assert approved["workspace"]["setup_state"] == "approved" and approved["approved_definitions"] == 1
    known = await workspaces.knowledge(workspace_id, "What was revenue in 2025?")
    assert (await workspaces.what_is_known(workspace_id))["orders", "total"]["note"] == "Value in rupees."
    assert known["definitions"] == [{"term": "revenue", "definition": "Totals, without tax."}]
    assert (await workspaces.knowledge(workspace_id, "How many orders?"))["definitions"] == []


@pytest.mark.parametrize("replies, error", [(["nonsense", "{}"], "could not be described"),
                                            ([llm.Unavailable(503, "The model is busy.")], "The model is busy.")])
async def test_a_draft_that_fails_says_so(api, workspace, model, replies, error):
    model.replies["notes"] = replies
    await api.post(f"/workspaces/{workspace['workspace_id']}/draft")
    job = await until_done(api, workspace["workspace_id"])
    assert job["state"] == "failed" and error in job["error"]


async def test_approved_answers_must_be_sql_that_may_run_and_are_found_by_their_question(api, workspace):
    url = f"/workspaces/{workspace['workspace_id']}/examples"
    refused = await api.post(url, json={"question": "Tidy up", "sql": "DELETE FROM orders"})
    assert refused.status_code == 422 and "only a SELECT" in refused.json()["detail"]
    await api.post(url, json={"question": "How many orders?", "sql": "SELECT 1 FROM orders"})
    await api.post(url, json={"question": "how many ORDERS", "sql": "SELECT count(*) FROM orders"})
    assert [e["sql_text"] for e in (await api.get(url)).json()["examples"]] == ["SELECT count(*) FROM orders"]
    assert (await api.request("DELETE", url, json={"question": "How many orders?"})).json() == {"removed": 1}


def test_questions_are_the_same_when_their_words_are_and_similar_when_most_are():
    assert workspaces.normalize("What's  the TOTAL, by city?") == workspaces.normalize("whats the total by city")
    assert workspaces.similarity("Total revenue by city", "What was the total revenue per city?") == 1
    assert workspaces.similarity("Total revenue by city", "Late deliveries in May") == 0


@pytest.mark.parametrize("method, path", [("GET", "/workspaces/nope"), ("DELETE", "/workspaces/nope"),
                                          ("GET", "/workspaces/nope/notes"), ("POST", "/workspaces/nope/draft"),
                                          ("DELETE", "/connections/nope"), ("GET", "/workspaces/nope/folders")])
async def test_what_does_not_exist_is_a_404(api, method, path):
    assert (await api.request(method, path)).status_code == 404
