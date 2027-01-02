"""Asks the 40 questions in questions.json through the running app and scores the answers.

    python3 evals/run.py                         # against http://localhost:8090
    python3 evals/run.py --save evals/results/today.json

It needs the demo data and both API keys, takes about five minutes and costs a few cents. Questions run four
at a time. The conversations it creates are deleted afterwards.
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
from pathlib import Path

from score import is_correct, right_source

HERE = Path(__file__).parent
ROUTES = {"database": "sql", "documents": "docs", "both": "hybrid", "neither": "neither"}


class Api:
    def __init__(self, url: str, token: str, workspace: str) -> None:
        self.url, self.token, self.workspace = url.rstrip("/"), token, workspace

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.url + path, method=method, data=json.dumps(body).encode() if body else None,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=300) as response:
            return json.loads(response.read() or b"{}")

    def ask(self, question: str, session: str) -> dict:
        return self.call("POST", "/query", {"query": question, "workspace_id": self.workspace, "session_id": session})


def run_one(api: Api, question: dict) -> dict:
    session = str(uuid.uuid4())
    result = {"id": question["id"], "kind": question["kind"], "question": question["question"]}
    try:
        if "after" in question:
            api.ask(question["after"], session)
        start = time.monotonic()
        response = api.ask(question["question"], session)
        seconds = time.monotonic() - start
        trace = response.get("state_trace") or {}
        answer = response.get("answer_text") or ""
        sources = [{"title": c.get("title") or "", "page": c.get("page")}
                   for c in response.get("citations") or [] if c["kind"] == "chunk"]
        result |= {"seconds": round(seconds, 1), "route": trace.get("route"), "answer": answer, "sources": sources,
                   "sql": trace.get("executed_sql"),
                   "correct": is_correct(question, answer, trace.get("sql_rows") or response.get("rows") or [],
                                         trace.get("route")),
                   "right_route": trace.get("route") == ROUTES[question["kind"]],
                   "right_source": right_source(question, sources)}
    except urllib.error.HTTPError as exc:
        result |= {"correct": False, "right_route": False, "right_source": None,
                   "error": f"HTTP {exc.code}: {exc.read().decode()[:300]}"}
    finally:
        try:
            api.call("DELETE", f"/sessions/{session}")
        except urllib.error.URLError:
            pass
    return result


def share(results: list[dict], field: str) -> str:
    judged = [r[field] for r in results if r.get(field) is not None]
    return f"{sum(judged)}/{len(judged)}" if judged else "-"


def report(results: list[dict]) -> str:
    lines = [f"{'':<12}{'answers right':>15}{'route right':>13}{'source right':>14}{'median wait':>13}"]
    groups = [(kind, [r for r in results if r["kind"] == kind]) for kind in ROUTES] + [("all", results)]
    for name, group in groups:
        waits = [r["seconds"] for r in group if "seconds" in r]
        lines.append(f"{name:<12}{share(group, 'correct'):>15}{share(group, 'right_route'):>13}"
                     f"{share(group, 'right_source'):>14}{f'{statistics.median(waits):.1f} s' if waits else '-':>13}")
    wrong = [r for r in results if not r["correct"]]
    if wrong:
        lines += ["", "Wrong:"] + [f"  {r['id']}  {r['question'][:90]}\n         -> {(r.get('error') or r['answer'])[:150]!r}"
                                   for r in wrong]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api", default="http://localhost:8090")
    parser.add_argument("--workspace", required=True, help="the id of the workspace holding the demo data")
    parser.add_argument("--token-file", default=str(HERE.parent / "secrets" / "api_token_dev"))
    parser.add_argument("--only", help="ask only the questions whose id starts with this")
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    token = os.environ.get("STATESYNC_API_TOKEN") or Path(args.token_file).read_text().strip()
    questions = [q for q in json.loads((HERE / "questions.json").read_text()) if q["id"].startswith(args.only or "")]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda q: run_one(Api(args.api, token, args.workspace), q), questions))
    print(report(results))
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        args.save.write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
