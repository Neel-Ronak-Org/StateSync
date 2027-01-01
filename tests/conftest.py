"""A real, empty Postgres for the tests that need one.

CI gives its address in TEST_DATABASE_URL. Without it, a throwaway container is started and removed again; where
there is no Docker either, those tests are skipped and say so.
"""

from __future__ import annotations

import os
import subprocess
import time

import pytest

IMAGE = "pgvector/pgvector:pg16"


@pytest.fixture(scope="session")
def postgres_url():
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    import psycopg
    try:
        container = subprocess.run(
            ["docker", "run", "-d", "--rm", "-e", "POSTGRES_PASSWORD=test", "-p", "127.0.0.1::5432", IMAGE],
            check=True, capture_output=True, text=True, timeout=300).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"needs TEST_DATABASE_URL or Docker: {exc}")
    try:
        port = subprocess.run(["docker", "port", container, "5432"], check=True, capture_output=True,
                              text=True).stdout.split(":")[-1].strip()
        url = f"postgresql://postgres:test@127.0.0.1:{port}/postgres"
        for _ in range(60):
            try:
                psycopg.connect(url, connect_timeout=2).close()
                break
            except psycopg.OperationalError:
                time.sleep(0.5)
        yield url
    finally:
        subprocess.run(["docker", "stop", "-t", "0", container], capture_output=True)
