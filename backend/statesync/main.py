"""The backend: one FastAPI application, started with `uvicorn statesync.main:app`."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from statesync import auth, company_db, db, demo, settings
from statesync.api import ask, connections, library, workspaces
from statesync.problem import Problem
from statesync.store.library import fail_interrupted

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings.check()
    await db.open_pool(settings.DATABASE_URL)
    await fail_interrupted()
    await demo.load_if_new()
    yield
    await company_db.close_all()
    await db.close_pool()


app = FastAPI(title="StateSync", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.exception_handler(Problem)
async def show_problem(_: Request, problem: Problem) -> JSONResponse:
    headers = {"Retry-After": str(problem.retry_after_s)} if isinstance(problem, auth.TooMany) else None
    return JSONResponse({"detail": problem.message}, problem.status, headers)


class Password(BaseModel):
    password: str


public = APIRouter(prefix="/api")


@public.get("/health")
async def health() -> dict[str, Any]:
    await db.fetch_one("SELECT 1 AS ok")
    return {"status": "ok"}


@public.post("/session", status_code=204)
async def sign_in(body: Password, request: Request, response: Response) -> None:
    auth.sign_in(request, response, body.password)


@public.delete("/session", status_code=204)
async def sign_out(request: Request, response: Response) -> None:
    auth.require_header(request)
    response.delete_cookie(auth.COOKIE)


app.include_router(public)
for module in (ask, connections, library, workspaces):
    app.include_router(module.router, prefix="/api", dependencies=[Depends(auth.require_sign_in)])
