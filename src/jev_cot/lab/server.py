"""
jev_cot.lab.server
==================
FastAPI backend for the JEV Lab dashboard.

    uv run jev-lab            # runs the experiment if needed, serves UI on :8000

Endpoints (all JSON):
    GET  /api/health              service, artifact and LLM status
    GET  /api/results             the full experiment results
    GET  /api/tasks               held-out test tasks for the Live Race
    POST /api/race                run Self-Gate vs JEV on one task, step-by-step traces
    POST /api/predict             What-If: JEV's decision + SHAP for an arbitrary state
    POST /api/experiment/run      re-run the whole experiment in the background
    GET  /api/experiment/status   progress log of that run
    GET  /api/domains             Ask JEV knowledge bases and reference questions
    POST /api/ask                 Ask JEV: answer a question under the JEV or LLM gate
    GET  /api/health/live         liveness probe (process is up)
    GET  /api/health/ready        readiness probe (model and results loaded)
    GET  /api/version             build and model metadata
    GET  /metrics                 Prometheus metrics

Configuration comes from environment variables; see ``jev_cot.lab.ops``.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
import webbrowser
from dataclasses import asdict
from typing import Any

import requests
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from jev_cot.lab import features, llm, pipeline
from jev_cot.lab.env import FEATURES, Episode
from jev_cot.lab.jev import LabJEV
from jev_cot.lab.models import REGISTRY
from jev_cot.lab.ops import Metrics, RateLimiter, Settings, configure_logging, make_middleware
from jev_cot.lab.policies import (
    JEVPolicy,
    OllamaSelfGate,
    OraclePolicy,
    SelfGateSim,
    run_episode,
)
from jev_cot.lab.tasks import Task, generate_tasks

ROOT = pipeline.ROOT
ARTIFACTS = pipeline.ARTIFACTS
WEB_DIST = ROOT / "web" / "dist"
SETTINGS = Settings()
OLLAMA_HOST = SETTINGS.ollama_host
VERSION = "1.1.0"


class _State:
    results: dict[str, Any] | None = None
    model: LabJEV | None = None
    tasks: dict[str, Task] = {}
    run_log: list[str] = []
    running: bool = False
    run_error: str | None = None


S = _State()


def load_artifacts() -> None:
    res = ARTIFACTS / "results.json"
    if res.exists():
        S.results = json.loads(res.read_text(encoding="utf-8"))
        seed = S.results["meta"]["seed"]
        per_company = 16 if S.results["meta"].get("quick") else 40
        S.tasks = {t.id: t for t in generate_tasks(seed=seed, per_company=per_company)}
        real = ARTIFACTS / "real_llm.json"
        if real.exists():  # optional: written by `jev-lab-real`
            S.results["real_llm"] = json.loads(real.read_text(encoding="utf-8"))
    if features.jev_enabled() and (ARTIFACTS / "jev_model" / "meta.json").exists():
        t0 = time.perf_counter()
        S.model = LabJEV.load(ARTIFACTS / "jev_model")
        S.model.decide({f: 0.0 for f in S.model.features})  # warm up: first call is slow
        REGISTRY.record_load("jev", (time.perf_counter() - t0) * 1000, kind="gate", label="JEV (XGBoost)")
    if llm.groq_key():
        REGISTRY.declare("llm:groq", "llm", f"{llm.groq_model()} (groq)")


configure_logging(SETTINGS)
METRICS = Metrics()
LIMITER = RateLimiter(SETTINGS.rate_limit_per_min)

app = FastAPI(
    title="JEV Lab API",
    version=VERSION,
    description="Calibrated control for adaptive LLM reasoning: experiment results, "
    "live comparisons and the Ask JEV domain assistant.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(SETTINGS.cors_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
app.middleware("http")(make_middleware(SETTINGS, LIMITER, METRICS))

from jev_cot.lab import prompt_api  # noqa: E402  (routers must register before the SPA catch-all)
from jev_cot.lab.usecases import api as usecases_api  # noqa: E402

app.include_router(usecases_api.router)
app.include_router(prompt_api.router)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "results_ready": S.results is not None,
        "model_ready": S.model is not None,
        "generated_at": S.results["meta"]["generated_at"] if S.results else None,
        "llm": llm.status(),
        "features": features.snapshot(),
        "experiment_running": S.running,
        "version": VERSION,
    }


@app.get("/api/health/live")
def live() -> dict[str, str]:
    return {"status": "alive"}


@app.get("/api/health/ready", response_model=None)
def ready() -> dict[str, Any] | JSONResponse:
    body = {"results_ready": S.results is not None, "model_ready": S.model is not None}
    if all(body.values()):
        return {"status": "ready", **body}
    return JSONResponse({"status": "not_ready", **body}, status_code=503)


@app.get("/api/version")
def version() -> dict[str, Any]:
    m = S.model
    model = (
        None
        if m is None
        else {
            "size": m.size,
            "features": len(m.features),
            "classes": list(m.classes),
            "calibration": m.calibration_method,
            "temperature": m.temperature,
        }
    )
    return {
        "service": "jev-lab",
        "version": VERSION,
        "model": model,
        "experiment_generated_at": S.results["meta"]["generated_at"] if S.results else None,
    }


@app.get("/metrics", include_in_schema=False)
def metrics() -> PlainTextResponse:
    return PlainTextResponse(METRICS.prometheus(), media_type="text/plain; version=0.0.4")


def _need_results() -> dict[str, Any]:
    if S.results is None:
        raise HTTPException(
            503, "No experiment results yet. Run: uv run python -m jev_cot.lab.pipeline"
        )
    if S.model is None:
        raise HTTPException(503, features.jev_missing_detail())
    return S.results


@app.get("/api/results")
def results() -> dict[str, Any]:
    return _need_results()


@app.get("/api/tasks")
def tasks() -> list[dict[str, Any]]:
    return list(_need_results()["test_tasks"])


def _trace(ep: Episode) -> dict[str, Any]:
    return {
        "steps": [asdict(s) for s in ep.log],
        "result": ep.result,
        "final_answer": ep.final_answer_text(),
        "evidence": ep.evidence,
    }


class RaceRequest(BaseModel):
    task_id: str
    seed: int = 7
    tau: float = Field(0.0, ge=0.0, le=1.0)
    llm: str = "sim"  # "sim" or an Ollama model name


@app.post("/api/race")
def race(req: RaceRequest) -> dict[str, Any]:
    _need_results()
    assert S.model is not None
    task = S.tasks.get(req.task_id)
    if task is None:
        raise HTTPException(404, f"unknown task {req.task_id}")
    if req.llm == "sim":
        llm_gate: Any = SelfGateSim()
    else:
        if not (llm.template_mode() or llm.groq_key()):
            raise HTTPException(503, "No LLM is available: set GROQ_API_KEY in .env.")
        llm_gate = OllamaSelfGate(model=req.llm, host=OLLAMA_HOST)
    t0 = time.perf_counter()
    try:
        llm_ep = run_episode(task, req.seed, llm_gate, trace=True)
        jev_ep = run_episode(
            task,
            req.seed,
            JEVPolicy(S.model, tau=req.tau, fallback=llm_gate, explain=True),
            trace=True,
        )
    except llm.LLMUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except (llm.LLMError, requests.RequestException) as exc:
        raise HTTPException(502, f"LLM call failed: {exc}") from exc
    oracle_ep = run_episode(task, req.seed, OraclePolicy())
    return {
        "task": task.public(),
        "llm_backend": req.llm,
        "parse_failures": getattr(llm_gate, "parse_failures", 0),
        "selfgate": _trace(llm_ep),
        "jev": _trace(jev_ep),
        "oracle": {"result": oracle_ep.result, "actions": [s.action for s in oracle_ep.log]},
        "wall_ms": (time.perf_counter() - t0) * 1000,
    }


MAX_FEATURE_ABS = 1e30  # XGBoost works in float32: larger values become inf and it refuses them


class PredictRequest(BaseModel):
    features: dict[str, float]

    @field_validator("features")
    @classmethod
    def _finite_and_in_range(cls, v: dict[str, float]) -> dict[str, float]:
        bad = [k for k, x in v.items() if not math.isfinite(x) or abs(x) > MAX_FEATURE_ABS]
        if bad:
            raise ValueError(f"features must be finite numbers within ±{MAX_FEATURE_ABS:g}: {bad}")
        return v


@app.post("/api/predict")
def predict(req: PredictRequest) -> dict[str, Any]:
    _need_results()
    assert S.model is not None
    missing = [f for f in S.model.features if f not in req.features]
    if missing:
        raise HTTPException(422, f"missing features: {missing}")
    action, conf, probs, ms = S.model.decide(req.features)
    raw = S.model.predict_proba_rows([req.features], calibrated=False)[0]
    return {
        "action": action,
        "confidence": conf,
        "probs": probs,
        "raw_probs": {c: float(p) for c, p in zip(S.model.classes, raw, strict=True)},
        "latency_ms": ms,
        "explanations": {
            c: S.model.explain(req.features, c, top=len(FEATURES)) for c in S.model.classes
        },
    }


@app.get("/api/domains")
def domains() -> list[dict[str, Any]]:
    from jev_cot.lab.domains import public_domains

    return public_domains()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)
    domain: str = "auto"
    gate: str = Field("jev", pattern="^(jev|llm|laya)$")
    model: str = "auto"  # Groq (JEV_GROQ_MODEL); "template" mode answers offline
    tau: float = Field(0.0, ge=0.0, le=1.0)


@app.post("/api/ask")
def ask_endpoint(req: AskRequest) -> dict[str, Any]:
    """Answer a domain question under one controller (JEV or the LLM itself)."""
    from jev_cot.lab.ask import ask

    if req.gate == "jev" and S.model is None:
        raise HTTPException(409, features.jev_missing_detail())
    METRICS.ask_gate[req.gate] += 1
    try:
        return ask(
            req.question,
            gate=req.gate,
            jev=S.model,
            model=req.model,
            host=OLLAMA_HOST,
            domain=req.domain,
            tau=req.tau,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except llm.LLMUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except llm.LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
    except requests.ConnectionError as exc:
        raise HTTPException(503, "No LLM is available: set GROQ_API_KEY in .env.") from exc
    except requests.RequestException as exc:
        raise HTTPException(502, f"LLM call failed: {exc}") from exc


class LayaCompareRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)


@app.get("/api/models/status")
def models_status() -> dict[str, Any]:
    """Load time, call count and average latency of every model the server has used."""
    provider, name = llm.resolve("auto")
    return {
        "models": REGISTRY.snapshot(),
        "llm": {
            "provider": provider if (llm.template_mode() or llm.groq_key()) else None,
            "model": name,
            "configured": bool(llm.groq_key()),
        },
    }


class System1Request(BaseModel):
    example_id: str | None = None
    text: str | None = Field(None, min_length=2, max_length=2000)
    llm: bool = True  # also run System 2 (the LLM) on the same input


@app.get("/api/system1/examples")
def system1_examples() -> list[dict[str, Any]]:
    from jev_cot.lab import system1

    return system1.public_examples()


@app.post("/api/system1/run")
def system1_run(req: System1Request) -> dict[str, Any]:
    """The same input through System 1 (Laya, typed JSON decisions) and System 2 (the LLM)."""
    from jev_cot.lab import system1
    from jev_cot.lab.laya_gate import LayaUnavailable

    ex = system1.example(req.example_id) if req.example_id else None
    if req.example_id and ex is None:
        raise HTTPException(404, f"unknown example {req.example_id}")
    if ex is None and not req.text:
        raise HTTPException(422, "give example_id or text")
    text = req.text or ex["text"]  # type: ignore[index]
    questions = (ex or system1.EXAMPLES[0])["questions"]
    out: dict[str, Any] = {"text": text}
    try:
        out["system1"] = system1.run_system1(text, questions)
    except LayaUnavailable as exc:
        out["system1"] = {"error": str(exc)}
    if req.llm:
        try:
            out["system2"] = system1.run_system2(text, questions)
        except llm.LLMUnavailable as exc:
            out["system2"] = {"error": str(exc)}
        except llm.LLMError as exc:
            out["system2"] = {"error": f"LLM call failed: {exc}"}
    return out


def _dir_mb(p: Any) -> float | None:
    from pathlib import Path

    p = Path(p)
    if not p.exists():
        return None
    # The Hugging Face cache links snapshot files to shared blobs: follow each link once.
    files = {f.resolve() for f in ([p] if p.is_file() else p.rglob("*")) if f.resolve().is_file()}
    return round(sum(f.stat().st_size for f in files) / 1e6, 1)


@app.get("/api/system/paths")
def system_paths() -> dict[str, Any]:
    """Where every model and dataset the server uses lives on disk."""
    from pathlib import Path

    from jev_cot.lab import store

    hub = Path(
        os.environ.get("HF_HUB_CACHE")
        or Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub"
    )
    laya_dir = hub / "models--convaiinnovations--laya"
    snaps = sorted((laya_dir / "snapshots").glob("*/model.safetensors"))
    laya_weights = snaps[0].resolve() if snaps else laya_dir
    jev_dir = ARTIFACTS / "jev_model"
    db = store.summary()
    return {
        "database": db,
        "models": [
            {"name": "JEV gate (XGBoost)", "path": str(jev_dir / "booster.json"),
             "size_mb": _dir_mb(jev_dir), "enabled": features.jev_enabled()},
            {"name": f"Laya ({os.environ.get('JEV_LAYA_MODEL', 'english')} weights)",
             "path": str(laya_weights), "size_mb": _dir_mb(laya_weights),
             "enabled": features.laya_enabled()},
            {"name": "Laya cache folder (config, tokenizer, links)", "path": str(laya_dir),
             "size_mb": _dir_mb(laya_dir), "enabled": features.laya_enabled()},
            {"name": f"Groq {llm.groq_model()}", "path": llm.GROQ_URL, "size_mb": None,
             "enabled": bool(llm.groq_key()) and not llm.template_mode()},
        ],
        "rag": {
            "knowledge_base": f"{db['path']} :: kb_passages",
            "use_cases": f"{db['path']} :: <use_case>__<table>",
            "index": "BM25, built in memory from the database when the server starts",
        },
        "results": str(ARTIFACTS),
    }


@app.get("/api/laya/status")
def laya_status() -> dict[str, Any]:
    import importlib.util

    return {
        "installed": importlib.util.find_spec("laya") is not None,
        "enabled": features.laya_enabled(),
        "model": os.environ.get("JEV_LAYA_MODEL", "english"),
        "jev_ready": S.model is not None,
    }


@app.post("/api/laya/compare")
def laya_compare(req: LayaCompareRequest) -> dict[str, Any]:
    """Run one question through JEV and through Laya, with no LLM needed.

    Both controllers drive the same retrieval and calculator tools, so the two traces show
    how each one routes the question and which steps it chooses.
    """
    from types import SimpleNamespace

    from jev_cot.lab.ask import ask, detect_domain
    from jev_cot.lab.laya_gate import LayaUnavailable, default_gate

    if S.model is None:
        raise HTTPException(409, features.jev_missing_detail())
    gate = default_gate()
    t0 = time.perf_counter()
    bm_dom, bm_scores = detect_domain(req.question)
    bm_ms = (time.perf_counter() - t0) * 1000
    try:
        t0 = time.perf_counter()
        ly_dom, ly_scores = gate.detect_domain(req.question)
        ly_ms = (time.perf_counter() - t0) * 1000
    except LayaUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    cached = SimpleNamespace(detect_domain=lambda _q: (ly_dom, ly_scores), decide=gate.decide)
    METRICS.ask_gate["jev"] += 1
    METRICS.ask_gate["laya"] += 1
    try:
        jev_trace = ask(
            req.question, gate="jev", jev=S.model, model="", host=OLLAMA_HOST,
            domain="auto", trace_only=True,
        )
        laya_trace = ask(
            req.question, gate="laya", jev=S.model, model="", host=OLLAMA_HOST,
            domain="laya", laya=cached, trace_only=True,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {
        "question": req.question,
        "domain": {
            "bm25": {"domain": bm_dom, "scores": bm_scores, "ms": bm_ms},
            "laya": {"domain": ly_dom, "scores": ly_scores, "ms": ly_ms},
        },
        "jev": jev_trace,
        "laya": laya_trace,
    }


def _run_experiment(quick: bool) -> None:
    S.running, S.run_error = True, None
    S.run_log = []
    sink = S.run_log.append
    pipeline.LOG_SINKS.append(sink)
    try:
        pipeline.run(quick=quick)
        load_artifacts()
    except Exception as exc:  # surfaced to the UI, never swallowed
        S.run_error = f"{type(exc).__name__}: {exc}"
        S.run_log.append(f"ERROR {S.run_error}")
    finally:
        pipeline.LOG_SINKS.remove(sink)
        S.running = False


class RunRequest(BaseModel):
    quick: bool = False


@app.post("/api/experiment/run")
def run_experiment(req: RunRequest) -> dict[str, Any]:
    if S.running:
        raise HTTPException(409, "an experiment is already running")
    threading.Thread(target=_run_experiment, args=(req.quick,), daemon=True).start()
    return {"started": True}


@app.get("/api/experiment/status")
def experiment_status() -> dict[str, Any]:
    return {"running": S.running, "log": S.run_log, "error": S.run_error}


# ── Static frontend (built by `npm run build` in web/) ──────────────────────
if (WEB_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str) -> Any:
    if path == "api" or path.startswith("api/"):
        # An unknown API route must fail loudly, not come back as the dashboard's HTML.
        raise HTTPException(404, f"no API route /{path}")
    root = WEB_DIST.resolve()
    target = (root / path).resolve()
    # Serve only files inside web/dist: "%2e%2e/" segments must not reach the rest of the disk.
    if path and target.is_relative_to(root) and target.is_file():
        return FileResponse(target)
    index = WEB_DIST / "index.html"
    if index.exists():
        return FileResponse(index)
    return {
        "message": "JEV Lab API is running. Build the UI with: cd web && npm install && npm run build"  # noqa: E501
    }


load_artifacts()


def main() -> None:
    import argparse

    import uvicorn

    ap = argparse.ArgumentParser(description="JEV Lab: experiment + dashboard server")
    ap.add_argument("--host", default=SETTINGS.host)
    ap.add_argument("--port", type=int, default=SETTINGS.port)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--rerun", action="store_true", help="re-run the experiment before serving")
    args = ap.parse_args()
    if args.rerun or not (ARTIFACTS / "results.json").exists():
        pipeline.run()
        load_artifacts()
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{args.port}")).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
