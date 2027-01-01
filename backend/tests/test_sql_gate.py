"""The SQL checker (sql_gate.py): what a model may and may not send to a database."""

from __future__ import annotations

import pytest

from statesync.sql_gate import MAX_SQL_CHARS, refusal


def check(sql: str) -> str | None:
    return refusal(sql, "sales")


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM orders",
    'SELECT * FROM "sales"."orders" LIMIT 5',
    "SELECT company, value FROM annual_metrics WHERE metric = 'revenue' ORDER BY value DESC LIMIT 1",
    "WITH r AS (SELECT * FROM orders) SELECT count(*) FROM r",
    "SELECT date_trunc('month', placed_at), sum(total)::numeric(12, 2) FROM orders GROUP BY 1",
    "SELECT EXTRACT(YEAR FROM placed_at)::int, lag(sum(total)) OVER (ORDER BY 1) FROM orders GROUP BY 1",
    "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY total) FROM orders",
    "SELECT name FROM customers WHERE name ILIKE 'a%' AND name SIMILAR TO '%(x|y)%'",
    "SELECT COALESCE(NULLIF(total, 0), 1), GREATEST(a, b) FROM orders WHERE placed_at > now() - interval '1 year'",
    "SELECT a.total FROM orders a UNION ALL SELECT b.total FROM old_orders b",
])
def test_ordinary_questions_pass(sql):
    assert check(sql) is None


@pytest.mark.parametrize("sql, why", [
    ("DELETE FROM orders", "only a SELECT"),
    ("DROP TABLE orders", "only a SELECT"),
    ("EXPLAIN ANALYZE SELECT * FROM orders", "only a SELECT"),
    ("SELECT 1 FROM orders; DROP TABLE orders", "exactly one statement"),
    ("WITH gone AS (DELETE FROM orders RETURNING *) SELECT * FROM gone", "change data"),
    ("SELECT * INTO copy FROM orders", "creates a table"),
    ("SELECT * FROM orders FOR UPDATE", "lock rows"),
    ("SELECT * FROM", "does not parse"),
    ("", "exactly one statement"),
])
def test_anything_but_one_plain_select_is_refused(sql, why):
    assert why in check(sql)


@pytest.mark.parametrize("sql, function", [
    ("SELECT query_to_xml('select * from secrets', true, false, '') FROM orders", "query_to_xml"),
    ("SELECT table_to_xml('pg_authid', true, false, '') FROM orders", "table_to_xml"),
    ("SELECT database_to_xml(true, false, '') FROM orders", "database_to_xml"),
    ("SELECT pg_catalog.pg_sleep(60) FROM orders", "pg_sleep"),
    ("SELECT * FROM orders WHERE pg_read_file('/etc/passwd') IS NOT NULL", "pg_read_file"),
    ("SELECT dblink('host=x', 'select 1') FROM orders", "dblink"),
    ("SELECT * FROM orders, pg_ls_dir('/') f", "pg_ls_dir"),
    ("WITH s AS (SELECT set_config('role', 'x', false) FROM orders) SELECT * FROM s", "set_config"),
    ("SELECT current_setting('data_directory') FROM orders", "current_setting"),
    ("SELECT repeat('x', 1000000000) FROM orders", "repeat"),
])
def test_a_function_not_on_the_list_is_refused_by_name(sql, function):
    assert function in check(sql)


@pytest.mark.parametrize("sql", [
    "SELECT rolname FROM pg_catalog.pg_roles",
    "SELECT rolname FROM pg_roles",  # pg_catalog is searched even when it is not named
    "SELECT * FROM information_schema.tables",
    "SELECT o.id, (SELECT string_agg(usename, ',') FROM pg_user) FROM orders o",
])
def test_system_tables_are_refused_wherever_they_appear(sql):
    assert "system table" in check(sql)


@pytest.mark.parametrize("sql", [
    "SELECT 'host=localhost password=hunter2' AS connection_string",
    "SELECT current_user",
    "WITH x AS (SELECT 'invented' AS c) SELECT * FROM x",
])
def test_an_answer_invented_without_reading_a_table_is_refused(sql):
    assert "reads no table" in check(sql)


def test_long_sql_is_refused():
    assert "longer than" in check("SELECT " + "1," * MAX_SQL_CHARS + "1 FROM orders")


@pytest.mark.parametrize("sql", [
    "SELECT * FROM orders JOIN public.sellers ON true",
    "SELECT * FROM orders WHERE id IN (SELECT id FROM hr.salaries)",
    "WITH x AS (SELECT * FROM hr.salaries) SELECT * FROM x",
])
def test_only_the_schema_that_was_chosen_can_be_read(sql):
    assert "outside this workspace" in check(sql)
