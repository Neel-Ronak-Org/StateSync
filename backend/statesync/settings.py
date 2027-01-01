"""
What differs between installations, read from the environment (see .env.example).

Numbers that are part of how a step works (how many passages to read, how often to retry) are constants at
the top of the module that uses them, next to the reason for the value.
"""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


DATABASE_URL = _env("DATABASE_URL", "postgresql://statesync:statesync@db:5432/statesync")
PARSER_URL = _env("PARSER_URL", "http://parser:8095")
APP_PASSWORD = _env("APP_PASSWORD")

# Any OpenAI-compatible host. The large model writes SQL and answers; the small one does short side jobs.
LLM_BASE_URL = _env("LLM_BASE_URL", "https://api.cheaperinference.com/v1")
LLM_API_KEY = _env("LLM_API_KEY")
LARGE_MODEL = _env("LARGE_MODEL", "gpt-oss-120b")
SMALL_MODEL = _env("SMALL_MODEL", "qwen-3-8-27b")

# Jev picks the source of a question and re-orders passages (jev.py). Without a key both sources are searched.
JEV_URL = _env("JEV_URL", "https://opencode.ai/zen/v1/systemone")
JEV_API_KEY = _env("JEV_API_KEY")
JEV_MODEL = _env("JEV_MODEL", "jev-1.13")

# The demo's documents. If this file is there, a new StateSync is filled with the demo (demo.py).
DEMO_FILINGS = Path(_env("DEMO_FILINGS", "/demo/filings.jsonl.gz"))


@lru_cache
def secret_key() -> bytes:
    """The key that signs sign-in cookies and encrypts database passwords. Made on first start and kept in a
    file outside the database, so a copy of the database alone does not give the passwords away."""
    path = Path(_env("SECRET_KEY_FILE", "/data/secret.key"))
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600)
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip().encode()


def check() -> None:
    """Refuse to start half-configured: a missing key should fail here, not at someone's first question."""
    missing = [name for name in ("APP_PASSWORD", "LLM_API_KEY") if not globals()[name]]
    if missing:
        raise RuntimeError(f"Set {' and '.join(missing)} in .env (see .env.example).")
    secret_key()
