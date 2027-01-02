"""Workspaces and what their owner teaches them. Text written through these routes is the owner's own."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from statesync import company_db, draft_notes
from statesync.auth import spend_question
from statesync.store import workspaces

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


class NewWorkspace(BaseModel):
    name: str
    connection_id: str
    business_context: str = ""


class WorkspaceChanges(BaseModel):
    name: str | None = None
    business_context: str | None = None


class Note(BaseModel):
    table_name: str
    column_name: str = ""
    description: str | None = None


class Notes(BaseModel):
    items: list[Note]


class Definition(BaseModel):
    term: str
    definition: str


class Definitions(BaseModel):
    items: list[Definition]


class Example(BaseModel):
    question: str
    sql: str


class ExampleQuestion(BaseModel):
    question: str


@router.get("")
async def list_workspaces() -> dict[str, Any]:
    return {"workspaces": await workspaces.list_all()}


@router.post("", status_code=201)
async def create_workspace(body: NewWorkspace) -> dict[str, Any]:
    return {"workspace": await workspaces.create(body.name, body.connection_id, body.business_context)}


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: str) -> dict[str, Any]:
    return {"workspace": await workspaces.get(workspace_id)}


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: str, body: WorkspaceChanges) -> dict[str, Any]:
    return {"workspace": await workspaces.update(workspace_id, body.name, body.business_context)}


@router.delete("/{workspace_id}", status_code=204)
async def delete_workspace(workspace_id: str) -> None:
    await workspaces.delete(workspace_id)


@router.get("/{workspace_id}/tables")
async def list_tables(workspace_id: str) -> dict[str, Any]:
    """The database's shape, for the schema diagram: tables, columns and the foreign keys between them."""
    tables = await company_db.tables((await workspaces.get(workspace_id))["connection_id"])
    names = {t.name for t in tables}
    return {
        "tables": [{"name": t.name, "row_estimate": t.row_estimate, "columns": [
            {"name": c.name, "type": c.type, "nullable": c.nullable,
             "foreign_key": any(k.column == c.name for k in t.foreign_keys)} for c in t.columns]} for t in tables],
        "edges": [{"from_table": t.name, "from_column": k.column, "to_table": k.to_table, "to_column": k.to_column}
                  for t in tables for k in t.foreign_keys if k.to_table in names],
    }


@router.get("/{workspace_id}/notes")
async def list_notes(workspace_id: str) -> dict[str, Any]:
    return {"notes": await workspaces.notes(workspace_id)}


@router.put("/{workspace_id}/notes")
async def save_notes(workspace_id: str, body: Notes) -> dict[str, Any]:
    items = [item.model_dump() for item in body.items]
    return {"updated": await workspaces.save_notes(workspace_id, items, source="owner")}


@router.post("/{workspace_id}/draft", status_code=202, dependencies=[Depends(spend_question)])
async def start_draft(workspace_id: str) -> dict[str, Any]:
    return {"job": await draft_notes.start(workspace_id)}


@router.get("/{workspace_id}/draft")
async def draft_status(workspace_id: str) -> dict[str, Any]:
    return {"job": draft_notes.status(workspace_id)}


@router.post("/{workspace_id}/approve")
async def approve(workspace_id: str) -> dict[str, Any]:
    return await workspaces.approve(workspace_id)


@router.get("/{workspace_id}/definitions")
async def list_definitions(workspace_id: str) -> dict[str, Any]:
    return {"definitions": await workspaces.definitions(workspace_id)}


@router.put("/{workspace_id}/definitions")
async def save_definitions(workspace_id: str, body: Definitions) -> dict[str, Any]:
    items = [item.model_dump() for item in body.items]
    return {"definitions": await workspaces.save_definitions(workspace_id, items, source="owner")}


@router.delete("/{workspace_id}/definitions/{definition_id}", status_code=204)
async def delete_definition(workspace_id: str, definition_id: str) -> None:
    await workspaces.delete_definition(workspace_id, definition_id)


@router.get("/{workspace_id}/examples")
async def list_examples(workspace_id: str) -> dict[str, Any]:
    return {"examples": await workspaces.examples(workspace_id)}


@router.post("/{workspace_id}/examples")
async def add_example(workspace_id: str, body: Example) -> dict[str, Any]:
    """A thumbs-up: this SQL is right for this question."""
    return {"example_id": await workspaces.add_example(workspace_id, body.question, body.sql)}


@router.delete("/{workspace_id}/examples")
async def remove_example(workspace_id: str, body: ExampleQuestion) -> dict[str, Any]:
    return {"removed": await workspaces.remove_example(workspace_id, body.question)}
