"""The company databases."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from statesync.store import connections

router = APIRouter(prefix="/connections", tags=["connections"])


class NewConnection(BaseModel):
    name: str
    host: str
    port: int = Field(default=5432, ge=1, le=65535)
    dbname: str
    username: str
    password: str = Field(max_length=512)
    sslmode: str = "prefer"


class SchemaChoice(BaseModel):
    schema_name: str


@router.get("")
async def list_connections() -> dict[str, Any]:
    return {"connections": await connections.list_all()}


@router.post("", status_code=201)
async def add_connection(body: NewConnection) -> dict[str, Any]:
    return await connections.add(body.model_dump())


@router.post("/{connection_id}/test")
async def test_connection(connection_id: str) -> dict[str, Any]:
    return await connections.test(connection_id)


@router.put("/{connection_id}/schema")
async def choose_schema(connection_id: str, body: SchemaChoice) -> dict[str, Any]:
    return {"connection": await connections.choose_schema(connection_id, body.schema_name)}


@router.delete("/{connection_id}", status_code=204)
async def delete_connection(connection_id: str) -> None:
    await connections.delete(connection_id)
