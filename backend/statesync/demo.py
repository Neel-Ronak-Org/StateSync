"""
Fills a new StateSync with the demo: ten US companies, their figures in a database (the demo-db container) and 19 of
their annual reports as documents. demo/README.md says where the data comes from.

It goes through the same functions as the web app, with one shortcut: the reports come already cut into passages and
embedded, because doing that for 9,869 passages takes minutes.
"""

from __future__ import annotations

import base64
import gzip
import json
import logging
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from statesync import settings
from statesync.db import connection
from statesync.embeddings import as_vector
from statesync.store import connections, library, workspaces

logger = logging.getLogger(__name__)

NAME = "SEC filings"
DATABASE = {"name": "SEC figures", "host": "demo-db", "port": 5432, "dbname": "demo", "username": "reader",
            "password": "reader", "sslmode": "disable"}
ABOUT = ("Yearly figures that ten US companies reported to the SEC, and 19 of their annual reports (10-K). Fiscal "
         "years are named after the calendar year in which they end: Walmart's fiscal 2022 ended in January 2022.")
DEFINITIONS = {
    "free cash flow": "operating_cash_flow minus capital_expenditure, for the same company and year.",
    "operating margin": "operating_income divided by revenue, as a percentage.",
    "debt": "The metric long_term_debt.",
}
EXAMPLES = {
    "Show Walmart and Amazon revenue for each year from 2018 to 2023.":
        "SELECT period_end_year AS year, company, value AS revenue\nFROM annual_metrics\n"
        "WHERE metric = 'revenue' AND company IN ('Walmart', 'Amazon') AND period_end_year BETWEEN 2018 AND 2023\n"
        "ORDER BY year, company",
    "Which five companies had the highest net income in fiscal 2022?":
        "SELECT company, value AS net_income\nFROM annual_metrics\n"
        "WHERE metric = 'net_income' AND period_end_year = 2022\nORDER BY value DESC\nLIMIT 5",
}
SUGGESTIONS = [
    "Show Walmart and Amazon revenue for each year from 2018 to 2023.",
    "What does Boeing's 2022 10-K say about the main risks it faces?",
    "Which company had the highest revenue in fiscal 2022, and how does that company describe its e-commerce strategy "
    "in its 10-K?",
    "Which company had the highest free cash flow in fiscal 2022?",
    "How did Walmart describe its e-commerce strategy in its 2020 10-K?",
    "What was Tesla's revenue in fiscal 2022?",      # not in the data: shows what happens then
]


async def load_if_new(database: dict[str, Any] = DATABASE) -> None:
    """Load the demo into a StateSync nobody has used yet. If it fails, the app starts empty and the log says why."""
    if not settings.DEMO_FILINGS.exists() or await connections.list_all() or await library.folders():
        return
    logger.info("loading the demo data")
    added = folder = None
    try:
        added = (await connections.add(database))["connection"]
        folder = await library.create_folder(NAME)
        for filing in read_filings(settings.DEMO_FILINGS):
            await _add_filing(folder["folder_id"], filing)
        await _add_workspace(added["connection_id"], folder["folder_id"])
        logger.info("the demo data is ready")
    except Exception:
        logger.exception("the demo data could not be loaded")
        if folder:
            await library.delete_folder(folder["folder_id"])
        if added:
            await connections.delete(added["connection_id"])


def read_filings(path: Path) -> Iterator[dict[str, Any]]:
    """One filing per line: title, pages, bytes, sha256, passages ([page, text]) and their vectors, packed."""
    with gzip.open(path, "rt", encoding="utf-8") as lines:
        for line in lines:
            filing = json.loads(line)
            packed = base64.b64decode(filing["vectors"])                     # 384 two-byte numbers per passage
            filing["vectors"] = [as_vector(list(v)) for v in struct.iter_unpack("<384e", packed)]
            yield filing


async def _add_filing(folder_id: str, filing: dict[str, Any]) -> None:
    document = await library.start_document(
        folder_id, title=filing["title"], filename=filing["title"] + ".pdf", content_type="application/pdf",
        pages=filing["pages"], size=filing["bytes"], sha256=filing["sha256"])
    passages = [{"ordinal": i, "page": page, "text": text} for i, (page, text) in enumerate(filing["passages"])]
    await library.store_passages(document["document_id"], passages, filing["vectors"])
    await library.finish_document(document["document_id"])


async def _add_workspace(connection_id: str, folder_id: str) -> None:
    workspace_id = (await workspaces.create(NAME, connection_id, ABOUT))["workspace_id"]
    await library.set_workspace_folders(workspace_id, [folder_id])
    await workspaces.scan(workspace_id)              # the database's own comments become the notes
    await workspaces.save_definitions(workspace_id, [{"term": t, "definition": d} for t, d in DEFINITIONS.items()],
                                      source="owner")
    await workspaces.approve(workspace_id)
    for question, sql in EXAMPLES.items():
        await workspaces.add_example(workspace_id, question, sql)
    async with connection() as conn:
        await conn.execute("UPDATE workspaces SET suggestions = %s WHERE workspace_id = %s",
                           (Jsonb(SUGGESTIONS), workspace_id))
