"""The company databases people connected. Checking a login and reading the data is company_db.py's job."""

from __future__ import annotations

import uuid
from typing import Any

from statesync import company_db
from statesync.db import connection, fetch_all, fetch_one
from statesync.problem import Problem, clean_text, invalid, not_found

NAME_MAX = 60
FIELD_MAX = 255
SSL_MODES = ("disable", "prefer", "require", "verify-ca", "verify-full")

# Every column except the encrypted password.
_VIEW = """
    SELECT c.connection_id, c.name, c.host, c.port, c.dbname, c.username, c.sslmode, c.schema_name, c.status,
           c.check_detail, c.checked_at, c.created_at,
           ARRAY(SELECT workspace_id FROM workspaces w WHERE w.connection_id = c.connection_id) AS workspace_ids
    FROM connections c
"""


async def list_all() -> list[dict]:
    return await fetch_all(_VIEW + "ORDER BY c.name")


async def get(connection_id: str) -> dict:
    found = await fetch_one(_VIEW + "WHERE c.connection_id = %s", (connection_id,))
    if found is None:
        raise not_found("connection")
    return found


async def add(fields: dict[str, Any]) -> dict[str, Any]:
    """Check the login and save it. Returns the connection, the schemas it can read and any warnings."""
    row = {"name": clean_text(fields["name"], NAME_MAX, "The name"),
           "host": clean_text(fields["host"], FIELD_MAX, "The host"), "port": fields["port"],
           "dbname": clean_text(fields["dbname"], FIELD_MAX, "The database"),
           "username": clean_text(fields["username"], FIELD_MAX, "The user"),
           "password": fields["password"], "sslmode": fields["sslmode"]}
    if any(ch.isspace() or ch in "/@?#" for ch in row["host"]):
        raise invalid("The host must be a name or address only (no spaces, slashes or @).")
    if row["sslmode"] not in SSL_MODES:
        raise invalid(f"sslmode must be one of {', '.join(SSL_MODES)}.")
    if await fetch_one("SELECT 1 FROM connections WHERE name = %s", (row["name"],)):
        raise invalid("A connection with that name already exists.")
    schemas, warnings = await company_db.verify(row)
    connection_id = "cn_" + uuid.uuid4().hex[:16]
    async with connection() as conn:
        await conn.execute(
            "INSERT INTO connections (connection_id, name, host, port, dbname, username, password_enc, sslmode, "
            "schema_name, check_detail) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (connection_id, row["name"], row["host"], row["port"], row["dbname"], row["username"],
             company_db.encrypt(row["password"]), row["sslmode"], schemas[0] if len(schemas) == 1 else None,
             " ".join(warnings) or None))
    return {"connection": await get(connection_id), "schemas": schemas, "warnings": warnings}


async def test(connection_id: str) -> dict[str, Any]:
    """Check the saved login again and record the outcome."""
    row = await fetch_one("SELECT * FROM connections WHERE connection_id = %s", (connection_id,))
    if row is None:
        raise not_found("connection")
    try:
        schemas, warnings = await company_db.verify(row)
        status, detail = "ok", " ".join(warnings) or None
    except company_db.Refused as exc:
        schemas, warnings, status, detail = [], [], "failed", exc.message
    async with connection() as conn:
        await conn.execute("UPDATE connections SET status = %s, check_detail = %s, checked_at = now() "
                           "WHERE connection_id = %s", (status, detail, connection_id))
    await company_db.forget(connection_id)
    return {"connection": await get(connection_id), "schemas": schemas, "warnings": warnings}


async def choose_schema(connection_id: str, schema_name: str) -> dict:
    if (await get(connection_id))["workspace_ids"]:
        raise invalid("Workspaces use this connection's schema; it cannot change under them. Add another connection "
                      "for a different schema.")
    checked = await test(connection_id)
    if checked["connection"]["status"] == "failed":
        raise invalid(checked["connection"]["check_detail"])
    if schema_name not in checked["schemas"]:
        raise invalid(f"This login cannot read any table in {schema_name!r}.")
    async with connection() as conn:
        await conn.execute("UPDATE connections SET schema_name = %s WHERE connection_id = %s",
                           (schema_name, connection_id))
    return await get(connection_id)


async def delete(connection_id: str) -> None:
    used_by = len((await get(connection_id))["workspace_ids"])
    if used_by:
        raise Problem(409, f"{used_by} workspace{'s use' if used_by > 1 else ' uses'} this connection. "
                           f"Delete {'them' if used_by > 1 else 'it'} first.")
    async with connection() as conn:
        await conn.execute("DELETE FROM connections WHERE connection_id = %s", (connection_id,))
    await company_db.forget(connection_id)
