"""
The door to the company's own Postgres. Everything that touches the company's data goes through here.

1. THE LOGIN MUST BE READ-ONLY. Before a connection is saved, and whenever it is tested again, `verify`
   refuses superusers, roles that can create roles or databases, and any login that may change a table.
2. EVERY QUERY IS READ-ONLY. It passes the SQL gate (sql_gate.py), runs in a READ ONLY transaction with a
   time limit, and the transaction is always rolled back.
3. THE PASSWORD IS ENCRYPTED with a key kept outside the database (settings.secret_key) and never returned.
4. STATESYNC'S OWN SERVICES ARE NEVER A TARGET. Their names, and loopback and link-local addresses, are
   refused. The address checked is the address connected to, so DNS cannot change in between.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import logging
import socket
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import psycopg
from cryptography.fernet import Fernet
from psycopg_pool import AsyncConnectionPool

from statesync import db, settings, sql_gate
from statesync.json_safe import to_json_safe
from statesync.problem import Problem

logger = logging.getLogger(__name__)

OWN_SERVICES = ("db", "backend", "parser", "web", "localhost")   # the service names in docker-compose.yml
CONNECT_TIMEOUT_S = 5
STATEMENT_TIMEOUT_S = 15
MAX_ROWS = 1000          # rows one query returns
MAX_TABLES = 60          # tables read from one database
SCHEMA_CACHE_S = 600     # after this, new tables and columns are noticed

_DANGEROUS_ROLES = ["pg_write_all_data", "pg_write_server_files", "pg_read_server_files",
                    "pg_execute_server_program"]
_USER_SCHEMAS = "n.nspname NOT IN ('pg_catalog', 'information_schema') AND n.nspname NOT LIKE 'pg\\_%%'"


class Refused(Problem):
    """A connection that must not be used, or cannot be."""

    def __init__(self, message: str) -> None:
        super().__init__(422, message)


class QueryFailed(Exception):
    """A query that was refused or that the database rejected. sqlstate is None when it never ran."""

    def __init__(self, message: str, sqlstate: str | None = None) -> None:
        super().__init__(message)
        self.message, self.sqlstate = message, sqlstate


@dataclass
class Result:
    columns: list[str]
    rows: list[dict[str, Any]]
    truncated: bool


@dataclass
class Column:
    name: str
    type: str
    nullable: bool
    comment: str | None
    holds: str = ""             # all its values or their range, when that is short (describe.py)
    samples: list[str] = field(default_factory=list)     # otherwise a few values, when the workspace's notes have them


@dataclass
class ForeignKey:
    column: str
    to_table: str
    to_column: str


@dataclass
class Table:
    name: str
    row_estimate: int
    comment: str | None
    columns: list[Column] = field(default_factory=list)
    foreign_keys: list[ForeignKey] = field(default_factory=list)


# ── Passwords ────────────────────────────────────────────────────────────────

def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"connections:" + settings.secret_key()).digest()))


def encrypt(password: str) -> str:
    return _fernet().encrypt(password.encode()).decode()


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode()).decode()


# ── Where a connection may go ────────────────────────────────────────────────

def _addresses(host: str) -> list[str]:
    try:
        found = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        return []
    return list(dict.fromkeys(str(info[4][0]) for info in found))


def check_host(host: str) -> str:
    """The address to connect to for `host`, or Refused. Blocking (DNS), so call it in a thread."""
    name = host.strip().lower().rstrip(".")
    addresses = _addresses(name)
    if not addresses:
        raise Refused(f"The host {host} could not be found.")
    own = {address for service in OWN_SERVICES for address in _addresses(service)}
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%")[0])
        if (name in OWN_SERVICES or address in own or ip.is_loopback or ip.is_link_local or ip.is_multicast
                or ip.is_unspecified):
            raise Refused(f"{host} points at StateSync itself. For a database on this computer, use "
                          f"host.docker.internal.")
    return addresses[0]


async def _login(row: dict[str, Any]) -> dict[str, Any]:
    """psycopg's arguments for a saved connection, or for one being added (`password` instead of `password_enc`)."""
    timeout_ms = STATEMENT_TIMEOUT_S * 1000
    return {"host": row["host"], "hostaddr": await asyncio.to_thread(check_host, row["host"]), "port": row["port"],
            "dbname": row["dbname"], "user": row["username"], "sslmode": row["sslmode"],
            "password": row["password"] if "password" in row else decrypt(row["password_enc"]),
            "connect_timeout": CONNECT_TIMEOUT_S, "application_name": "statesync", "autocommit": True,
            "options": f"-c default_transaction_read_only=on -c statement_timeout={timeout_ms} "
                       f"-c idle_in_transaction_session_timeout={timeout_ms}"}


def _first_line(exc: Exception) -> str:
    return (str(exc).strip().splitlines() or [type(exc).__name__])[0][:255]   # libpq never includes the password


# ── Checking a login ─────────────────────────────────────────────────────────

async def verify(row: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(the schemas the login can read, warnings), or Refused with the reason."""
    login = await _login(row)
    try:
        async with await psycopg.AsyncConnection.connect(**login) as conn:
            return await _inspect_login(conn)
    except psycopg.Error as exc:
        raise Refused(f"Could not connect: {_first_line(exc)}") from None


async def _inspect_login(conn: psycopg.AsyncConnection) -> tuple[list[str], list[str]]:
    powers = await (await conn.execute(
        "SELECT rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls "
        "FROM pg_roles WHERE rolname = current_user")).fetchone()
    names = ("is a superuser", "can create roles", "can create databases", "can replicate",
             "can bypass row-level security")
    held = [name for name, has in zip(names, powers or (), strict=True) if has]
    if held:
        raise Refused(f"This login {', '.join(held)}. Use a login that can only read.")

    roles = await (await conn.execute(
        "SELECT rolname FROM pg_roles WHERE rolname = ANY(%s) AND pg_has_role(current_user, oid, 'MEMBER')",
        (_DANGEROUS_ROLES,))).fetchall()
    if roles:
        raise Refused(f"This login is a member of {', '.join(r[0] for r in roles)}. Use a login that can only read.")

    writable = await (await conn.execute(
        "SELECT n.nspname || '.' || c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        f"WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND {_USER_SCHEMAS} "
        "AND has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE') LIMIT 3", ())).fetchall()
    if writable:
        raise Refused(f"This login can change data (for example in {', '.join(w[0] for w in writable)}). "
                      f"Use a login that can only read.")

    schemas = [r[0] for r in await (await conn.execute(
        f"SELECT n.nspname FROM pg_namespace n WHERE {_USER_SCHEMAS} AND has_schema_privilege(n.oid, 'USAGE') "
        "AND EXISTS (SELECT 1 FROM pg_class c WHERE c.relnamespace = n.oid AND c.relkind IN ('r', 'p', 'v', 'm') "
        "            AND has_table_privilege(c.oid, 'SELECT')) ORDER BY 1 LIMIT 50", ())).fetchall()]
    if not schemas:
        raise Refused("This login cannot read any table. Grant it SELECT on the tables to analyse.")

    creatable = await (await conn.execute(
        f"SELECT 1 FROM pg_namespace n WHERE {_USER_SCHEMAS} AND has_schema_privilege(n.oid, 'CREATE') LIMIT 1",
        ())).fetchone()
    warnings = ["This login may create tables. StateSync only ever reads, but a login without that right is "
                "safer."] if creatable else []
    return schemas, warnings


# ── Reading ──────────────────────────────────────────────────────────────────

_pools: dict[str, tuple[dict[str, Any], AsyncConnectionPool]] = {}   # connection id -> (its login, its pool)
_tables: dict[str, tuple[float, list[Table]]] = {}                   # connection id -> (read at, its tables)
_pool_lock = asyncio.Lock()


async def forget(connection_id: str) -> None:
    """Drop what is kept in memory about a connection, after it is edited or deleted."""
    _tables.pop(connection_id, None)
    async with _pool_lock:
        known = _pools.pop(connection_id, None)
    if known:
        await known[1].close()


async def close_all() -> None:
    for connection_id in list(_pools):
        await forget(connection_id)


async def _pool(connection_id: str, login: dict[str, Any]) -> AsyncConnectionPool:
    async with _pool_lock:
        known = _pools.get(connection_id)
        if known and known[0] == login:
            return known[1]
        if known:
            await known[1].close()
        pool = AsyncConnectionPool(kwargs=login, min_size=0, max_size=4, max_idle=300, open=False)
        await pool.open(wait=False)
        _pools[connection_id] = (login, pool)
        return pool


@asynccontextmanager
async def _read_only(connection_id: str) -> AsyncIterator[tuple[psycopg.AsyncConnection, str]]:
    """(connection, schema name) in a READ ONLY transaction that is rolled back. Table names in a query resolve
    to the connection's schema."""
    row = await db.fetch_one("SELECT * FROM connections WHERE connection_id = %s", (connection_id,))
    if row is None or not row["schema_name"]:
        raise Refused("This database is not connected, or has no schema chosen.")
    pool = await _pool(connection_id, await _login(row))
    try:
        async with pool.connection(timeout=CONNECT_TIMEOUT_S) as conn:
            await conn.execute("BEGIN READ ONLY")
            try:
                await conn.execute("SELECT set_config('search_path', %s, true)", (quote(row["schema_name"]),))
                yield conn, row["schema_name"]
            finally:
                await conn.execute("ROLLBACK")
    except (psycopg.OperationalError, TimeoutError) as exc:
        if isinstance(exc, psycopg.errors.QueryCanceled):
            raise
        raise Refused(f"The database could not be reached: {_first_line(exc)}") from None


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


async def tables(connection_id: str) -> list[Table]:
    """Every table and view the login can read, with columns and foreign keys."""
    known = _tables.get(connection_id)
    if known and time.monotonic() - known[0] < SCHEMA_CACHE_S:
        return known[1]
    async with _read_only(connection_id) as (conn, schema):
        listed = await (await conn.execute(
            "SELECT c.oid, c.relname, GREATEST(c.reltuples::bigint, 0), obj_description(c.oid, 'pg_class') "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = %s AND c.relkind IN ('r', 'p', 'v', 'm') AND has_table_privilege(c.oid, 'SELECT') "
            "ORDER BY c.relname LIMIT %s", (schema, MAX_TABLES))).fetchall()
        found = {oid: Table(name, rows, comment) for oid, name, rows, comment in listed}
        for oid, name, type_name, nullable, comment in await (await conn.execute(
                "SELECT attrelid, attname, format_type(atttypid, atttypmod), NOT attnotnull, "
                "col_description(attrelid, attnum) FROM pg_attribute "
                "WHERE attrelid = ANY(%s) AND attnum > 0 AND NOT attisdropped ORDER BY attrelid, attnum",
                (list(found),))).fetchall():
            found[oid].columns.append(Column(name, type_name, nullable, comment))
        # From pg_constraint: information_schema hides foreign keys from a login that may only SELECT.
        for oid, column, to_table, to_column in await (await conn.execute(
                "SELECT con.conrelid, a.attname, target.relname, b.attname FROM pg_constraint con "
                "JOIN pg_class target ON target.oid = con.confrelid "
                "CROSS JOIN LATERAL unnest(con.conkey, con.confkey) AS pair(from_num, to_num) "
                "JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = pair.from_num "
                "JOIN pg_attribute b ON b.attrelid = con.confrelid AND b.attnum = pair.to_num "
                "WHERE con.contype = 'f' AND con.conrelid = ANY(%s) ORDER BY con.conrelid, a.attname",
                (list(found),))).fetchall():
            found[oid].foreign_keys.append(ForeignKey(column, to_table, to_column))
    result = list(found.values())
    _tables[connection_id] = (time.monotonic(), result)
    return result


async def sample(connection_id: str, table: str, columns: list[str] | None, limit: int) -> list[dict[str, Any]]:
    """A few rows of a table. `table` and `columns` must come from tables(), never from a model."""
    async with _read_only(connection_id) as (conn, schema):
        names = ", ".join(quote(c) for c in columns) if columns else "*"
        cursor = await conn.execute(f"SELECT {names} FROM {quote(schema)}.{quote(table)} LIMIT {int(limit)}")
        return _rows(cursor, await cursor.fetchall())


async def run(connection_id: str, sql: str, max_rows: int = MAX_ROWS) -> Result:
    """Run a query a model (or an approved example) wrote. Raises QueryFailed when it is refused or fails."""
    try:
        async with _read_only(connection_id) as (conn, schema):
            reason = sql_gate.refusal(sql, schema)
            if reason:
                raise QueryFailed(f"Rejected: {reason}.")
            cursor = await conn.execute(sql)
            fetched = await cursor.fetchmany(max_rows + 1)
            columns = [d.name for d in cursor.description or []]
            return Result(columns, _rows(cursor, fetched[:max_rows]), len(fetched) > max_rows)
    except psycopg.Error as exc:
        raise QueryFailed(str(exc), exc.sqlstate) from None


def _rows(cursor: Any, fetched: list[tuple]) -> list[dict[str, Any]]:
    names = [d.name for d in cursor.description or []]
    return [to_json_safe(dict(zip(names, row, strict=True))) for row in fetched]
