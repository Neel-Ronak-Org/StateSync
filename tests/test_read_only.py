"""The two checks behind the SQL checker, on a real Postgres: each must stop a write on its own.

The checker (test_sql_gate.py) is the first line. These tests go around it and run the write directly.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict

REPO_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("CONFIG_DIR", str(REPO_ROOT / "config"))
sys.path.insert(0, str(REPO_ROOT / "mcp"))

from connections import Refused, connect_kwargs, verify  # noqa: E402


@pytest.fixture(scope="module")
def shop(postgres_url):
    """A customer's database with three logins: one that can only read, one that can write, and the superuser."""
    with psycopg.connect(postgres_url, autocommit=True) as conn:
        conn.execute("""
            DROP SCHEMA IF EXISTS shop CASCADE;
            DROP ROLE IF EXISTS shop_reader; DROP ROLE IF EXISTS shop_writer;
            CREATE SCHEMA shop;
            CREATE TABLE shop.orders (id int PRIMARY KEY, total numeric);
            INSERT INTO shop.orders VALUES (1, 10), (2, 20);
            CREATE ROLE shop_reader LOGIN PASSWORD 'r'; CREATE ROLE shop_writer LOGIN PASSWORD 'w';
            GRANT USAGE ON SCHEMA shop TO shop_reader, shop_writer;
            GRANT SELECT ON shop.orders TO shop_reader, shop_writer;
            GRANT INSERT ON shop.orders TO shop_writer;""")
    return conninfo_to_dict(postgres_url)


def login(shop: dict, user: str, password: str) -> dict:
    host = shop["host"]
    return connect_kwargs(host, host, int(shop["port"]), shop["dbname"], user, password, "disable")


def test_a_read_only_login_is_accepted_and_sees_its_schema(shop):
    schemas, _ = asyncio.run(verify(login(shop, "shop_reader", "r")))
    assert schemas == ["shop"]


@pytest.mark.parametrize("user, password, why", [
    ("shop_writer", "w", "can change data"),
    ("postgres", "test", "is a superuser"),
])
def test_a_login_that_can_write_is_refused(shop, user, password, why):
    with pytest.raises(Refused, match=why):
        asyncio.run(verify(login(shop, user, shop["password"] if user == shop["user"] else password)))


def test_the_session_refuses_a_write_even_from_a_login_that_could(shop):
    async def write():
        async with await psycopg.AsyncConnection.connect(**login(shop, "shop_writer", "w")) as conn:
            await conn.execute("INSERT INTO shop.orders VALUES (3, 30)")
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        asyncio.run(write())


def test_the_login_refuses_a_write_even_in_an_ordinary_session(shop):
    with psycopg.connect(host=shop["host"], port=shop["port"], dbname=shop["dbname"], user="shop_reader",
                         password="r") as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM shop.orders")


def test_a_slow_query_is_stopped(shop):
    async def sleep():
        async with await psycopg.AsyncConnection.connect(**login(shop, "shop_reader", "r")) as conn:
            await conn.execute("SET statement_timeout = 200")
            await conn.execute("SELECT pg_sleep(5)")
    assert "statement_timeout=" in login(shop, "shop_reader", "r")["options"]
    with pytest.raises(psycopg.errors.QueryCanceled):
        asyncio.run(sleep())
