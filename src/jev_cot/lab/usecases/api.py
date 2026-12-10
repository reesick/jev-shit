"""HTTP routes for the data-driven use cases (institution, marketing, healthcare)."""

from __future__ import annotations

import json
import time
from typing import Any

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import jev_cot.lab.usecases  # noqa: F401  (registers every use case module)
from jev_cot.lab import pipeline
from jev_cot.lab.laya_gate import LayaUnavailable
from jev_cot.lab.usecases.base import (
    GATES,
    REGISTRY,
    Ctx,
    Forbidden,
    UseCaseError,
    get_engine,
)
from jev_cot.lab.usecases.gates import gate_kwargs, laya_installed

router = APIRouter(prefix="/api/usecases", tags=["usecases"])


def _engine(use_case: str) -> Any:
    if use_case not in REGISTRY:
        raise HTTPException(404, f"unknown use case {use_case}")
    return get_engine(use_case)


@router.get("")
def list_use_cases() -> list[dict[str, Any]]:
    out = []
    for uc in REGISTRY.values():
        eng = get_engine(uc.id)
        ov = uc.overview(eng.data, Ctx(uc.roles[0]))
        out.append(
            {
                "id": uc.id,
                "title": uc.title,
                "blurb": uc.blurb,
                "roles": list(uc.roles),
                "meta": ov.get("meta", {}),
                "groups": ov.get("groups", []),
                "sample_users": ov.get("sample_users", []),
                "n_questions": len(eng._questions),
                "intents": [{"id": i.id, "title": i.title, "roles": list(i.roles)} for i in uc.intents.values()],
            }
        )
    return out


@router.get("/{use_case}/overview")
def overview(use_case: str, dept: str | None = None) -> dict[str, Any]:
    eng = _engine(use_case)
    out = eng.uc.overview(eng.data, Ctx("director", dept))
    out["laya_installed"] = laya_installed()
    return out


@router.get("/{use_case}/questions")
def questions(use_case: str) -> dict[str, Any]:
    eng = _engine(use_case)
    return {
        "roles": list(eng.uc.roles),
        "questions": [
            {k: v for k, v in q.__dict__.items() if k != "variants"} | {"intent_title": eng.uc.intents[q.intent].title}
            for q in eng._questions
        ],
    }


@router.get("/{use_case}/evaluation")
def evaluation(use_case: str) -> dict[str, Any]:
    _engine(use_case)
    path = pipeline.ARTIFACTS / f"usecase_{use_case}.json"
    if not path.exists():
        raise HTTPException(404, f"No evaluation yet. Run: python -m jev_cot.lab.usecases.evaluate {use_case}")
    return json.loads(path.read_text(encoding="utf-8"))


class AskRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)
    role: str
    dept: str | None = None
    user_id: str | None = None
    gate: str = Field("jev", pattern="^(jev|laya|baseline)$")
    laya_router: bool = False
    phrase: bool = False  # ask the configured LLM (Groq or Ollama) to reword the summary


def _ollama_phrase(text: str, host: str, model: str = "auto") -> str | None:
    """Reword a summary with the configured LLM (Groq 70B if set, else Ollama). None on failure."""
    from jev_cot.lab.llm import LLMError, LLMUnavailable, generate

    try:
        c = generate(
            "Reword this for a busy decision-maker in 2 plain sentences. Keep every number "
            "exactly and add nothing that is not in the text." + chr(10) * 2 + text,
            model=model,
            host=host,
            max_tokens=160,
        )
        return c.text or None
    except (LLMError, LLMUnavailable, requests.RequestException):
        return None


@router.post("/{use_case}/ask")
def ask(use_case: str, req: AskRequest) -> dict[str, Any]:
    eng = _engine(use_case)
    kwargs = gate_kwargs(req.gate, req.laya_router)
    if req.gate == "jev" and kwargs.get("jev") is None:
        raise HTTPException(409, "The JEV model is not trained yet. Run the experiment first.")
    if (req.gate == "laya" or req.laya_router) and kwargs.get("laya") is None:
        raise HTTPException(503, 'Laya is not installed. Run: uv sync --extra laya  (then restart)')
    t0 = time.perf_counter()
    try:
        out = eng.ask(
            req.question,
            Ctx(req.role, req.dept, req.user_id),
            req.gate,
            use_laya_router=req.laya_router,
            **kwargs,
        )
    except Forbidden as exc:
        raise HTTPException(403, str(exc)) from exc
    except UseCaseError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LayaUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    out["phrased"] = None
    if req.phrase:
        out["phrased"] = _ollama_phrase(out["summary"], pipeline_ollama_host())
    out["total_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return out


def pipeline_ollama_host() -> str:
    from jev_cot.lab.ops import Settings

    return Settings().ollama_host


__all__ = ["router", "GATES"]
