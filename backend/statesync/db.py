"""StateSync's own database (schema.sql). The company's database is never reached from here: see company_db.py."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

SCHEMA_FILE = Path(__file__).resolve().parents[1] / "schema.sql"
_SCHEMA_LOCK = 7_283_001   # any fixed number: two processes starting at once must not create the tables together

_pool: AsyncConnectionPool | None = None


async def open_pool(url: str) -> None:
    """Connect, and create the tables on a new database."""
    global _pool
    _pool = AsyncConnectionPool(url, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=False)
    await _pool.open(wait=True)
    async with connection() as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(%s)", (_SCHEMA_LOCK,))
        await conn.execute(SCHEMA_FILE.read_text())


async def close_pool() -> None:
    global _pool
    if _pool:
        await _pool.close()
    _pool = None


def connection() -> AbstractAsyncContextManager[AsyncConnection]:
    """A connection in one transaction: committed when the block ends, rolled back if it raises."""
    assert _pool is not None, "open_pool() has not run"
    return _pool.connection()


async def fetch_all(sql: str, params: tuple | dict = ()) -> list[dict]:
    async with connection() as conn:
        return await (await conn.execute(sql, params)).fetchall()


async def fetch_one(sql: str, params: tuple | dict = ()) -> dict | None:
    async with connection() as conn:
        return await (await conn.execute(sql, params)).fetchone()
