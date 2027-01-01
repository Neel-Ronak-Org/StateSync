"""
tests/test_sql_gate_hardening.py
SQL for a built-in dataset may not name StateSync's own schemas: the reader role must read workspace_docs for
document search, so a model-written query naming it could read uploads the workspace was not given.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("CONFIG_DIR", str(REPO_ROOT / "config"))
sys.path.insert(0, str(REPO_ROOT / "mcp"))

if "psycopg_pool" not in sys.modules:
    try:
        import psycopg_pool  # noqa: F401
    except ImportError:
        import unittest.mock
        sys.modules["psycopg_pool"] = unittest.mock.MagicMock()

pytest.importorskip("pglast")
pytest.importorskip("psycopg")
from session import set_session  # noqa: E402
from tools.data_tools import check_internal_schemas, run_select  # noqa: E402


@pytest.mark.parametrize("sql", [
    "SELECT content_md FROM workspace_docs.chunks",
    "SELECT * FROM olist.orders WHERE order_id IN (SELECT document_id FROM WORKSPACE_DOCS.documents)",
    "WITH x AS (SELECT * FROM session_state.workspaces) SELECT * FROM x",
    "SELECT rolname FROM pg_catalog.pg_roles",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM live_sim.plans",
    "SELECT * FROM search.sample_terms",
])
def test_internal_schemas_are_refused_for_built_in_datasets(sql):
    rejection = check_internal_schemas(sql)
    assert rejection and "StateSync's own data" in rejection


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM olist.orders",
    "SELECT s.display_name FROM public.sellers s JOIN orders o ON o.seller_id = s.seller_id",
    "SELECT * FROM live.orders",
])
def test_dataset_tables_pass(sql):
    assert check_internal_schemas(sql) is None


def test_run_select_refuses_internal_schemas_before_touching_the_database():
    async def go():
        set_session(tenant_id="t-test")
        return await run_select("SELECT content_md FROM workspace_docs.chunks", max_rows=1)
    result = asyncio.run(go())
    assert result["ok"] is False and "StateSync's own data" in result["error"]["message"]
