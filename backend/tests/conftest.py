"""
What the tests share.

Almost everything runs for real: the tests need a Postgres, and use it both as StateSync's own database and as the
company's. Only the three things that cost money or a download are played: the language model, Jev and the embedding
model.

CI gives the Postgres address in TEST_DATABASE_URL. Without it a throwaway container is started and removed again;
where there is no Docker either, the tests that need it are skipped and say so.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections import defaultdict
from zlib import crc32

import httpx
import psycopg
import pytest

os.environ.update(APP_PASSWORD="open sesame", LLM_API_KEY="test", JEV_API_KEY="test")

from statesync import auth, company_db, db, embeddings, jev, llm, settings
from statesync.main import app
from statesync.pipeline import describe

IMAGE = "pgvector/pgvector:pg16"


@pytest.fixture(scope="session")
def postgres_url():
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    try:
        container = subprocess.run(
            ["docker", "run", "-d", "--rm", "-e", "POSTGRES_PASSWORD=test", "-p", "127.0.0.1::5432", IMAGE],
            check=True, capture_output=True, text=True, timeout=300).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"needs TEST_DATABASE_URL or Docker: {exc}")
    try:
        port = subprocess.run(["docker", "port", container, "5432"], check=True, capture_output=True,
                              text=True).stdout.split(":")[-1].strip()
        url = f"postgresql://postgres:test@127.0.0.1:{port}/postgres"
        for _ in range(60):
            try:
                psycopg.connect(url, connect_timeout=2).close()
                break
            except psycopg.OperationalError:
                time.sleep(0.5)
        yield url
    finally:
        subprocess.run(["docker", "stop", "-t", "0", container], capture_output=True)


@pytest.fixture(scope="session")
def shop(postgres_url) -> dict:
    """A company's database: orders and customers, with one login that can only read and one that can write.
    Returns the settings of the reading login."""
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute("""
            DROP SCHEMA IF EXISTS shop CASCADE;
            DROP ROLE IF EXISTS shop_reader; DROP ROLE IF EXISTS shop_writer;
            CREATE SCHEMA shop;
            CREATE TABLE shop.customers (id int PRIMARY KEY, name text NOT NULL, city text);
            CREATE TABLE shop.orders (id int PRIMARY KEY, customer_id int REFERENCES shop.customers,
                                      total numeric, placed_at timestamptz, note text);
            COMMENT ON TABLE shop.orders IS 'One row per order';
            INSERT INTO shop.customers VALUES (1, 'Asha', 'Pune'), (2, 'Ben', 'Delhi');
            INSERT INTO shop.orders VALUES (1, 1, 10, '2025-01-05', 'gift'), (2, 2, 20, '2025-02-05', NULL),
                                           (3, 2, 30, '2026-03-05', NULL);
            CREATE ROLE shop_reader LOGIN PASSWORD 'r'; CREATE ROLE shop_writer LOGIN PASSWORD 'w';
            GRANT USAGE ON SCHEMA shop TO shop_reader, shop_writer;
            GRANT SELECT ON ALL TABLES IN SCHEMA shop TO shop_reader, shop_writer;
            GRANT INSERT ON shop.orders TO shop_writer;""")
        info = conn.info
        return {"host": info.host, "port": info.port, "dbname": info.dbname, "username": "shop_reader",
                "password": "r", "sslmode": "disable"}


@pytest.fixture
def reachable(monkeypatch):
    """The test Postgres is on this computer, which StateSync would refuse to connect to."""
    monkeypatch.setattr(company_db, "check_host", lambda host: "127.0.0.1" if host == "localhost" else host)


@pytest.fixture
async def database(postgres_url, tmp_path, monkeypatch, reachable):
    """StateSync's own database, empty."""
    monkeypatch.setenv("SECRET_KEY_FILE", str(tmp_path / "secret.key"))
    settings.secret_key.cache_clear()
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    await db.open_pool(postgres_url)
    yield
    await company_db.close_all()
    await db.close_pool()
    describe._held_cache.clear()


@pytest.fixture
async def api(database):
    """The application, called by someone who is signed in."""
    auth.questions._events.clear()
    auth.sign_ins._events.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test/api",
                                 headers={"X-StateSync": "1"}) as client:
        client.cookies.set(auth.COOKIE, auth.new_session())
        yield client


@pytest.fixture
async def workspace(api, shop) -> dict:
    """A workspace on the shop's database."""
    added = (await api.post("/connections", json={"name": "Shop", **shop})).json()
    connection_id = added["connection"]["connection_id"]
    return (await api.post("/workspaces", json={"name": "Shop", "connection_id": connection_id})).json()["workspace"]


# ── The three things that are played ─────────────────────────────────────────

class Model:
    """The language model. `replies[job]` is a list of replies, given out in order; `prompts[job]` is what it read."""

    def __init__(self) -> None:
        self.replies: dict[str, list] = defaultdict(list)
        self.prompts: dict[str, list[str]] = defaultdict(list)

    async def complete(self, job, model, system, user, max_tokens, log, on_text=None):
        log.append({"role": job, "model": model, "ms": 1})
        self.prompts[job].append(f"{system}\n{user}")
        assert self.replies[job], f"an unexpected {job} call"
        reply = self.replies[job].pop(0)
        if isinstance(reply, Exception):
            raise reply
        if on_text:
            on_text(reply)
        return reply


@pytest.fixture
def model(monkeypatch) -> Model:
    played = Model()
    monkeypatch.setattr(llm, "complete", played.complete)
    return played


class Jev:
    """Jev. `route` is its choice; a passage is relevant when it contains `finds`; `down` makes it unreachable."""

    def __init__(self) -> None:
        self.route, self.needs_answer, self.finds, self.down = "sql", 0.0, None, False
        self.situations: list[str] = []

    async def ask(self, situation, questions):
        self.situations.append(situation)
        if self.down:
            raise jev.JevUnavailable("HTTP 503")
        if "route" in questions:
            return {"route": jev.Choice(self.route, {self.route: 0.9}), "documents_need_answer": self.needs_answer}
        return {"contains": 0.9 if self.finds and self.finds in situation.split("\n\n", 1)[1] else 0.1}


@pytest.fixture
def played_jev(monkeypatch) -> Jev:
    played = Jev()
    monkeypatch.setattr(jev, "ask", played.ask)
    return played


@pytest.fixture
def word_vectors(monkeypatch):
    """Texts are close when they share words: enough to test a search without the real model."""
    def embed(texts):
        vectors = []
        for text in texts:
            vector = [0.001] * 384
            for word in re.findall(r"[a-z0-9]+", text.removeprefix(embeddings.QUESTION_PREFIX).lower()):
                vector[crc32(word.encode()) % 384] += 1
            vectors.append(embeddings.as_vector(vector))
        return vectors
    monkeypatch.setattr(embeddings, "_embed", embed)
