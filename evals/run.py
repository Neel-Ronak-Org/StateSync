"""Asks the 40 questions in questions.json through the running app and scores the answers.

    python3 evals/run.py
    python3 evals/run.py --only db --save evals/results/today.json

It needs the demo data and both API keys, takes about three minutes and costs a few cents. Questions run four at a
time. The conversations it creates are deleted afterwards.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

from score import is_correct, right_source, sourced_statements

HERE = Path(__file__).parent
ROUTES = {"database": "sql", "documents": "docs", "both": "hybrid", "neither": "neither"}


class Api:
    """The app, signed in, asking in one workspace."""

    def __init__(self, url: str, password: str, workspace: str) -> None:
        self.url = url.rstrip("/") + "/api"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        self.call("POST", "/session", {"password": password})
        workspaces = self.call("GET", "/workspaces")["workspaces"]
        self.workspace = next(w["workspace_id"] for w in workspaces if w["name"] == workspace)

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        with self._open(method, path, body) as response:
            return json.loads(response.read() or b"{}")

    def _open(self, method: str, path: str, body: dict | None) -> Any:
        return self.opener.open(urllib.request.Request(
            self.url + path, method=method, data=json.dumps(body).encode() if body else None,
            headers={"X-StateSync": "1", "Content-Type": "application/json"}), timeout=300)

    def ask(self, question: str, session: str) -> dict:
        """The finished answer, with how long it took until the first words ("first_words") and until the end
        ("seconds"). The app limits questions per minute, so this waits when told to."""
        body = {"question": question, "workspace_id": self.workspace, "session_id": session}
        while True:
            start, first_words = time.monotonic(), None
            try:
                with self._open("POST", "/ask", body) as response:
                    for news in map(json.loads, response):
                        now = round(time.monotonic() - start, 1)
                        if "text" in news and first_words is None:
                            first_words = now
                        if "turn" in news:
                            return {**news["turn"], "first_words": first_words or now, "seconds": now}
                        if "problem" in news:
                            raise RuntimeError(news["problem"])
            except urllib.error.HTTPError as exc:
                if exc.code != 429:
                    raise
                time.sleep(float(exc.headers.get("Retry-After", 5)))


def run_one(api: Api, question: dict) -> dict:
    session = str(uuid.uuid4())
    result = {"id": question["id"], "kind": question["kind"], "question": question["question"]}
    try:
        if "after" in question:
            api.ask(question["after"], session)
        turn = api.ask(question["question"], session)
        sources = [{"title": c["title"], "page": c["page"]} for c in turn["citations"] if c["kind"] == "passage"]
        result |= {key: turn[key] for key in ("first_words", "seconds", "route", "answer", "sql")}
        result |= {"sources": sources, "correct": is_correct(question, turn["answer"], turn["rows"], turn["route"]),
                   "right_route": turn["route"] == ROUTES[question["kind"]],
                   "right_source": right_source(question, sources)}
        if turn["trace"]["passages"]:
            result["sourced"], result["statements"] = sourced_statements(turn["answer"])
    except (RuntimeError, urllib.error.HTTPError) as exc:
        result |= {"correct": False, "right_route": False, "right_source": None, "error": str(exc)}
    finally:
        with suppress(urllib.error.URLError):
            api.call("DELETE", f"/conversations/{session}")
    return result


def share(results: list[dict], field: str) -> str:
    judged = [r[field] for r in results if r.get(field) is not None]
    return f"{sum(judged)}/{len(judged)}" if judged else "-"


def report(results: list[dict]) -> str:
    lines = [f"{'':<12}{'answers right':>15}{'route right':>13}{'source right':>14}{'first words':>13}{'complete':>10}"]
    groups = [(kind, [r for r in results if r["kind"] == kind]) for kind in ROUTES] + [("all", results)]
    for name, group in groups:
        answered = [r for r in group if "seconds" in r]
        first, done = (f"{statistics.median(r[f] for r in answered):.1f} s" if answered else "-"
                       for f in ("first_words", "seconds"))
        lines.append(f"{name:<12}{share(group, 'correct'):>15}{share(group, 'right_route'):>13}"
                     f"{share(group, 'right_source'):>14}{first:>13}{done:>10}")
    counted = [r for r in results if r.get("statements")]
    lines += ["", f"Statements from documents that name their source: {sum(r['sourced'] for r in counted)}"
                  f"/{sum(r['statements'] for r in counted)}"]
    wrong = [r for r in results if not r["correct"]]
    if wrong:
        lines += ["", "Wrong:"]
        for r in wrong:
            lines += [f"  {r['id']}  {r['question'][:90]}", f"         -> {(r.get('error') or r['answer'])[:150]!r}"]
    return "\n".join(lines)


def app_password() -> str:
    """From the environment, else from .env, as docker compose reads it."""
    if "APP_PASSWORD" in os.environ:
        return os.environ["APP_PASSWORD"]
    for line in (HERE.parent / ".env").read_text().splitlines():
        if line.startswith("APP_PASSWORD="):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise SystemExit("Set APP_PASSWORD, or add it to .env.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:3000")
    parser.add_argument("--workspace", default="SEC filings")
    parser.add_argument("--only", help="ask only the questions whose id starts with this")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    questions = [q for q in json.loads((HERE / "questions.json").read_text()) if q["id"].startswith(args.only or "")]
    api = Api(args.url, app_password(), args.workspace)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda q: run_one(api, q), questions))
    print(report(results))
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
