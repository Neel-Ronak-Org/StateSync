"""The door to the company's database, on a real Postgres: who may connect, and that nothing can be written.

The SQL checker (test_sql_gate.py) is the first line. The two checks behind it must each stop a write on their own, so
these tests go around the checker and run the write directly.
"""

from __future__ import annotations

import psycopg
import pytest

from statesync import company_db
from statesync.pipeline.errors import explain


@pytest.fixture
async def connection_id(workspace) -> str:
    return workspace["connection_id"]


async def test_a_read_only_login_is_accepted_and_sees_its_schema(shop, reachable):
    assert await company_db.verify(shop) == (["shop"], [])


@pytest.mark.parametrize("user, password, why", [("shop_writer", "w", "can change data"),
                                                 ("postgres", None, "is a superuser")])
async def test_a_login_that_can_write_is_refused(shop, postgres_url, reachable, user, password, why):
    password = password or psycopg.conninfo.conninfo_to_dict(postgres_url)["password"]
    with pytest.raises(company_db.Refused, match=why):
        await company_db.verify({**shop, "username": user, "password": password})


async def test_the_session_refuses_a_write_even_from_a_login_that_could(shop, reachable):
    login = await company_db._login({**shop, "username": "shop_writer", "password": "w"})
    async with await psycopg.AsyncConnection.connect(**login) as conn:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            await conn.execute("INSERT INTO shop.orders VALUES (4, 1, 30)")


async def test_the_login_refuses_a_write_even_in_an_ordinary_session(shop):
    with psycopg.connect(host=shop["host"], port=shop["port"], dbname=shop["dbname"], user="shop_reader",
                         password="r") as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM shop.orders")


async def test_a_slow_query_is_stopped(connection_id, monkeypatch):
    monkeypatch.setattr(company_db, "STATEMENT_TIMEOUT_S", 0.2)
    await company_db.forget(connection_id)
    slow = "SELECT count(*) FROM generate_series(1, 2000000000) g, orders"
    with pytest.raises(company_db.QueryFailed) as failed:
        await company_db.run(connection_id, slow)
    assert explain(slow, failed.value).category == "timeout"


def test_our_own_services_and_local_addresses_are_never_targets(monkeypatch):
    names = {"db": ["172.19.0.2"], "db.example.com": ["203.0.113.7"], "sneaky.example.com": ["172.19.0.2"],
             "loop.example.com": ["127.0.0.1"], "meta.example.com": ["169.254.169.254"],
             "host.docker.internal": ["192.168.65.254"]}
    monkeypatch.setattr(company_db, "_addresses", lambda host: names.get(host, []))
    assert company_db.check_host("db.example.com") == "203.0.113.7"
    assert company_db.check_host("host.docker.internal") == "192.168.65.254"
    for host in ("db", "DB.", "localhost", "sneaky.example.com", "loop.example.com", "meta.example.com", "nowhere"):
        with pytest.raises(company_db.Refused):
            company_db.check_host(host)


async def test_tables_come_with_columns_comments_and_foreign_keys(connection_id):
    customers, orders = await company_db.tables(connection_id)
    assert (customers.name, orders.name, orders.comment) == ("customers", "orders", "One row per order")
    assert [(c.name, c.type, c.nullable) for c in customers.columns] == [
        ("id", "integer", False), ("name", "text", False), ("city", "text", True)]
    assert orders.foreign_keys == [company_db.ForeignKey("customer_id", "customers", "id")]


async def test_a_query_finds_its_tables_without_a_schema_name_and_stops_at_the_row_limit(connection_id):
    result = await company_db.run(connection_id, "SELECT id, total FROM orders ORDER BY id", max_rows=2)
    assert (result.columns, result.rows, result.truncated) == (
        ["id", "total"], [{"id": 1, "total": 10}, {"id": 2, "total": 20}], True)


@pytest.mark.parametrize("sql, category", [
    ("SELECT o.nope FROM orders o", "unknown_column"),
    ("SELECT * FROM shipments", "unknown_table"),
    ("SELECT id FROM orders o JOIN customers c ON o.customer_id = c.id", "ambiguous_column"),
    ("SELECT * FROM orders WHERE placed_at > 1735689600", "type_mismatch"),
    ("SELECT * FROM orders WHERE placed_at > 'soon'", "type_mismatch"),
    ("SELECT * FROM orders WHERE id = 'one'", "type_mismatch"),
    ("SELECT total / 0 FROM orders", "other"),
    ("SELECT customer_id, total FROM orders GROUP BY customer_id", "aggregation"),
    ("SELECT FROM orders WHERE", "syntax"),
    ("SELECT pg_sleep(1) FROM orders", "function_not_allowed"),
    ("SELECT 'invented' AS answer", "no_data_source"),
    ("DELETE FROM orders", "permission_denied"),
    ("SELECT rolname FROM pg_roles", "permission_denied"),
])
async def test_every_way_a_query_can_fail_is_given_its_reason(connection_id, sql, category):
    with pytest.raises(company_db.QueryFailed) as failed:
        await company_db.run(connection_id, sql)
    assert explain(sql, failed.value).category == category
