"""The demo that ships with the code: it loads, its queries give the published figures, and it holds every page the
evaluation's 40 questions ask about."""

import json
import re
from pathlib import Path

import psycopg
import pytest

from statesync import company_db, demo, settings
from statesync.store import connections, library, workspaces

ROOT = Path(__file__).resolve().parents[2]
FILINGS = ROOT / "demo" / "filings.jsonl.gz"


@pytest.fixture(scope="module")
def figures(postgres_url) -> dict:
    """The demo's company database, made by the script the demo-db container runs. Returns the login."""
    script = (ROOT / "demo" / "database" / "create.sql").read_text()
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA IF EXISTS sec CASCADE; DROP ROLE IF EXISTS reader")
        for part in re.split(r"(?m)^(COPY .+;)$", script):
            if not part.startswith("COPY"):
                conn.execute(part)
                continue
            table, file = re.match(r"COPY (\w+) FROM '.*/(.+?)'", part).groups()
            with conn.cursor().copy(f"COPY {table} FROM STDIN WITH (FORMAT csv, HEADER)") as copy:
                copy.write((ROOT / "demo" / "database" / file).read_text())
        return {**demo.DATABASE, "host": conn.info.host, "port": conn.info.port, "dbname": conn.info.dbname}


async def test_a_new_statesync_gets_the_demo_once(database, figures, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_FILINGS", FILINGS)
    await demo.load_if_new(figures)
    await demo.load_if_new(figures)

    [workspace] = await workspaces.list_all()
    assert (workspace["name"], workspace["setup_state"]) == ("SEC filings", "approved")
    assert len(workspace["suggestions"]) == 6
    [folder] = await library.folders()
    assert folder["ready_count"] == 19 and folder["workspace_ids"] == [workspace["workspace_id"]]
    assert sum(d["chunk_count"] for d in await library.documents(folder["folder_id"])) == 9869

    examples = {e["question"]: e["sql_text"] for e in await workspaces.examples(workspace["workspace_id"])}
    revenue, top_five = [(await company_db.run(workspace["connection_id"], examples[q])).rows for q in demo.EXAMPLES]
    assert revenue[-1] == {"year": 2023, "company": "Walmart", "revenue": 611289000000}
    assert [r["company"] for r in top_five] == ["Microsoft", "Walmart", "Coca-Cola", "PepsiCo", "Nike"]


async def test_someone_elses_data_is_left_alone(api, workspace, figures, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_FILINGS", FILINGS)
    await demo.load_if_new(figures)
    assert [w["name"] for w in await workspaces.list_all()] == ["Shop"]


async def test_a_failed_load_leaves_nothing_behind(database, figures, monkeypatch):
    def broken(_):
        raise ValueError("not a filing")

    monkeypatch.setattr(settings, "DEMO_FILINGS", FILINGS)
    monkeypatch.setattr(demo, "read_filings", broken)
    await demo.load_if_new(figures)
    assert await connections.list_all() == [] and await library.folders() == []


def test_the_evaluation_asks_about_pages_the_demo_has():
    pages = {(f["title"], page) for f in demo.read_filings(FILINGS) for page, _ in f["passages"]}
    titles = {title for title, _ in pages}
    for question in json.loads((ROOT / "evals" / "questions.json").read_text()):
        if "page" in question:
            assert tuple(question["page"]) in pages, question["id"]
        if "document" in question:
            assert any(question["document"] in title for title in titles), question["id"]
