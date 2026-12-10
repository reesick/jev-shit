"""
Regression loop: run every check the project has, several rounds in a row, and report anything
that fails or flips between rounds (flaky).

    uv run python scripts/regression_loop.py [--rounds 3] [--base http://127.0.0.1:8000]
                                             [--skip-build] [--skip-llm] [--quick]

Checks per round:
  pytest       full Python suite
  node         extension JS tests
  build        web build (round 1 only; it is deterministic)
  api          scripts/verify_system.py --laya against the running server
  pages        every dashboard page in headless Edge: loads, renders, no console errors from our code
  llm          one live LLM call through /api/ask (Groq or Ollama), with timing headers present

The server must already be running at --base (it is never started or stopped here). Exit code is
the number of checks that failed in at least one round.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PAGES = ["usecases", "prompt", "ask", "laya", "decide", "race", "overview", "results",
         "frontier", "calibration", "explain", "ablations", "method", "system"]
# Edge/Chrome stderr: [pid:tid:time:INFO:CONSOLE:1] "message", source: http://host/ (1)
OUR_CONSOLE = re.compile(r'CONSOLE[:(]\d+\)?\] "(?P<msg>(?:[^"\\]|\\.)*)", source: (?P<src>\S+)')
BAD_MSG = re.compile(r"error|uncaught|failed|exception", re.I)


def run(cmd: list[str] | str, timeout: int, cwd: Path = ROOT, shell: bool = False) -> tuple[bool, str]:
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, shell=shell)
        ok, out = p.returncode == 0, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        ok, out = False, f"timed out after {timeout}s"
    return ok, f"[{time.perf_counter() - t0:.0f}s] " + out.strip().splitlines()[-1:][0] if out.strip() else ""


def check_pytest() -> tuple[bool, str]:
    return run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], 900)


def check_node() -> tuple[bool, str]:
    node = shutil.which("node")
    if not node:
        return True, "skipped: node not found"
    tests = [str(p) for p in (ROOT / "extension" / "test").glob("*.test.js")]
    return run([node, "--test", *tests], 120)


def check_build() -> tuple[bool, str]:
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if not npm:
        return True, "skipped: npm not found"
    env_cache = "npm_config_cache=D:/tmp/npm-cache"
    os.environ.setdefault("npm_config_cache", env_cache.split("=", 1)[1])
    return run(f'"{npm}" run build', 300, cwd=ROOT / "web", shell=True)


def check_api(base: str) -> tuple[bool, str]:
    return run([sys.executable, str(ROOT / "scripts" / "verify_system.py"), "--base", base, "--laya"], 600)


def browser() -> Path | None:
    return next((p for p in (EDGE, CHROME) if p.exists()), None)


def check_pages(base: str, shots: Path) -> tuple[bool, str]:
    exe = browser()
    if exe is None:
        return True, "skipped: no Edge/Chrome"
    bad: list[str] = []
    for page in PAGES:
        prof = tempfile.mkdtemp(prefix="jevprof-", dir=os.environ.get("TMP"))
        shot = shots / f"{page}.png"
        cmd = [str(exe), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               "--disable-extensions", f"--user-data-dir={prof}", "--enable-logging=stderr", "--v=0",
               "--window-size=1400,1600", "--virtual-time-budget=9000", f"--screenshot={shot}",
               f"{base}/#/{page}"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=90)
            log = p.stderr
        except subprocess.TimeoutExpired:
            bad.append(f"{page}: timeout")
            continue
        finally:
            shutil.rmtree(prof, ignore_errors=True)
        if not shot.exists() or shot.stat().st_size < 5000:
            bad.append(f"{page}: no screenshot")
        for m in OUR_CONSOLE.finditer(log):
            # Headless Chrome logs console.error and uncaught exceptions at INFO level, so judge
            # by the message. Only our own origin counts (other extensions are not ours).
            if base.split("//")[1] in m.group("src") and BAD_MSG.search(m.group("msg")):
                bad.append(f"{page}: console error {m.group('msg')[:80]}")
    return not bad, "; ".join(bad) or f"{len(PAGES)} pages rendered, no console errors from our code"


def check_llm(base: str) -> tuple[bool, str]:
    body = json.dumps({"question": "What is the difference between simple and compound interest?",
                       "gate": "jev", "model": "auto"}).encode()
    req = urllib.request.Request(f"{base}/api/ask", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            data, timing = json.loads(r.read()), r.headers.get("Server-Timing", "")
    except Exception as exc:  # report, never crash the loop
        return False, f"{type(exc).__name__}: {str(exc)[:120]}"
    ok = bool(data.get("answer")) and "llm;dur=" in timing
    return ok, f"model={data.get('model')} llm_calls={data['metrics']['llm_calls']} timing=[{timing}]"


def main() -> int:
    # Windows consoles default to cp1252; test output contains symbols such as "ℹ".
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--skip-build", action="store_true")
    ap.add_argument("--skip-llm", action="store_true")
    ap.add_argument("--quick", action="store_true", help="skip pytest after round 1")
    a = ap.parse_args()
    shots = ROOT / "artifacts" / "regression" / "pages"
    shots.mkdir(parents=True, exist_ok=True)

    history: dict[str, list[bool]] = {}
    for rnd in range(1, a.rounds + 1):
        print(f"\n=== round {rnd}/{a.rounds} ===", flush=True)
        checks = [("pytest", check_pytest)] if rnd == 1 or not a.quick else []
        checks += [("node", check_node)]
        if rnd == 1 and not a.skip_build:
            checks += [("build", check_build)]
        checks += [("api", lambda: check_api(a.base)), ("pages", lambda: check_pages(a.base, shots))]
        if not a.skip_llm:
            checks += [("llm", lambda: check_llm(a.base))]
        for name, fn in checks:
            ok, note = fn()
            history.setdefault(name, []).append(ok)
            print(f"{'PASS' if ok else 'FAIL'}  {name:7} {note}", flush=True)

    print("\n=== summary ===")
    failed = 0
    for name, res in history.items():
        state = "stable pass" if all(res) else "FLAKY" if any(res) else "FAIL"
        failed += not all(res)
        print(f"{name:7} {state:12} {sum(res)}/{len(res)} rounds passed")
    (ROOT / "artifacts" / "regression" / "last_run.json").write_text(
        json.dumps({"rounds": a.rounds, "history": history}, indent=2), encoding="utf-8")
    return failed


if __name__ == "__main__":
    sys.exit(main())
