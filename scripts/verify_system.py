"""
Whole-system smoke check for a running JEV Lab server.

    uv run python scripts/verify_system.py [--base http://127.0.0.1:8000] [--laya] [--ollama]

Hits every API route with a real request and checks the status code and the shape of the
answer. Routes that need Ollama are expected to answer 503 when it is not running, which
counts as a pass (the server explains the failure instead of crashing). Exit code is the
number of failed checks.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

FEATURES = {
    "num_steps_taken": 0.0, "num_retrievals": 0.0, "num_computations": 0.0, "num_branches": 0.0,
    "evidence_count": 0.0, "coverage_signal": 0.0, "last_retrieval_gain": 0.0,
    "distinct_documents_seen": 0.0, "steps_since_progress": 0.0, "context_ktokens": 0.9,
    "has_computed": 0.0, "has_branched": 0.0, "question_complexity": 1.0,
    "numeric_question": 0.0, "ambiguity_signal": 0.15,
}


def call(base: str, method: str, path: str, body: Any = None, timeout: float = 180) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode("utf-8", "replace"), e.code
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        return status, raw


def has(*keys: str) -> Callable[[Any], bool]:
    return lambda j: isinstance(j, dict) and all(k in j for k in keys)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--laya", action="store_true", help="also check the Laya routes (slow first call)")
    ap.add_argument("--ollama", action="store_true", help="expect Ollama to be up")
    a = ap.parse_args()
    base = a.base.rstrip("/")

    status, tasks = call(base, "GET", "/api/tasks")
    task_id = tasks[0]["id"] if status == 200 and tasks else "missing"
    down = (503,) if not a.ollama else ()

    checks: list[tuple[str, str, str, Any, tuple[int, ...], Callable[[Any], bool]]] = [
        ("health", "GET", "/api/health", None, (200,), has("results_ready", "ollama")),
        ("live", "GET", "/api/health/live", None, (200,), lambda j: True),
        ("ready", "GET", "/api/health/ready", None, (200,), lambda j: True),
        ("version", "GET", "/api/version", None, (200,), lambda j: isinstance(j, dict)),
        ("metrics", "GET", "/metrics", None, (200,), lambda j: isinstance(j, str) and len(j) > 0),
        ("results", "GET", "/api/results", None, (200,), lambda j: isinstance(j, dict) and len(j) > 0),
        ("tasks", "GET", "/api/tasks", None, (200,), lambda j: isinstance(j, list) and len(j) > 0),
        ("race (simulated LLM)", "POST", "/api/race", {"task_id": task_id}, (200,), lambda j: isinstance(j, dict)),
        ("predict", "POST", "/api/predict", {"features": FEATURES}, (200,), lambda j: isinstance(j, dict)),
        ("predict rejects missing features", "POST", "/api/predict", {"features": {}}, (422,), lambda j: True),
        ("domains", "GET", "/api/domains", None, (200,), lambda j: isinstance(j, list) and len(j) == 5),
        ("ask rejects bad gate", "POST", "/api/ask", {"question": "hello there", "gate": "nope"}, (422,), lambda j: True),
        ("ask (jev, needs Ollama)", "POST", "/api/ask", {"question": "What are the symptoms of dengue fever?", "gate": "jev"}, (200, *down), lambda j: True),
        ("decide (needs Ollama)", "POST", "/api/decide", {"question": "Should I buy or rent a house?"}, (200, *down, 502), lambda j: True),
        ("experiment status", "GET", "/api/experiment/status", None, (200,), lambda j: isinstance(j, dict)),
        ("dashboard index", "GET", "/", None, (200,), lambda j: isinstance(j, str) and "<div id=\"root\"" in j),
        ("laya status", "GET", "/api/laya/status", None, (200,), has("installed", "jev_ready")),
        ("use cases list", "GET", "/api/usecases", None, (200,), lambda j: isinstance(j, (list, dict))),
        ("prompt health", "GET", "/api/prompt/health", None, (200,), lambda j: isinstance(j, dict)),
        ("prompt decisions", "POST", "/api/prompt/decisions",
         {"prompt": "What are the symptoms of dengue, and how much is a 5 lakh loan EMI at 9% for 5 years?"},
         (200,), has("decisions", "context", "disclaimer", "rendered")),
        ("prompt rejects empty", "POST", "/api/prompt/decisions", {"prompt": ""}, (422,), lambda j: True),
    ]
    if a.laya:
        checks.append(("laya compare", "POST", "/api/laya/compare", {"question": "Which crop rotation improves soil nitrogen?"},
                       (200,), has("domain", "jev", "laya")))

    fails = 0
    for name, method, path, body, ok_status, shape in checks:
        t0 = time.perf_counter()
        try:
            status, j = call(base, method, path, body)
            good = status in ok_status and (status != 200 or shape(j))
            note = "" if good else (str(j)[:160] if not isinstance(j, str) else j[:160])
        except Exception as exc:  # network failure is a failed check, not a crash
            status, good, note = 0, False, repr(exc)
        ms = (time.perf_counter() - t0) * 1000
        fails += not good
        print(f"{'PASS' if good else 'FAIL'}  {status:>3}  {ms:8.0f} ms  {method:4} {path:28} {name}  {note}")
    print(f"\n{len(checks) - fails}/{len(checks)} checks passed")
    return fails


if __name__ == "__main__":
    sys.exit(main())
