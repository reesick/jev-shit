"""
jev_cot.lab.llm
===============
One place for every LLM call JEV Lab makes (Ask JEV answers, the LLM self-gate, the Live Race
with a real model, use-case phrasing).

* Model names starting with ``groq/`` go to Groq's OpenAI-compatible API (hosted Llama 3.3 70B by
  default). ``"auto"`` or an empty name means Groq when ``GROQ_API_KEY`` is set, else Ollama.
* Anything else is an Ollama model name served by the local Ollama host.

The API key is read from the environment (``.env`` is loaded once) and is never logged, echoed or
returned. Each call is timed and counted in ``models.REGISTRY`` so the dashboard can show it.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any

import requests
from dotenv import find_dotenv, load_dotenv

from jev_cot.lab import models

# The project's .env (found from the working directory), so it works however the server starts.
load_dotenv(find_dotenv(usecwd=True))

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_PREFIX = "groq/"
TIMEOUT_S = 120
REASONING_BUDGET = 256  # extra tokens for a reasoning model's hidden thinking


def _is_reasoning(model: str) -> bool:
    return "gpt-oss" in model


_OSS_CITE = re.compile(r"【(\d+)†[^】]*】")
_OSS_TAG = re.compile(r"【([^】]*)】")


def _clean(text: str) -> str:
    """gpt-oss cites as 【1†L1】; the app's convention is [1]."""
    text = _OSS_CITE.sub(r"[\1]", text)
    return _OSS_TAG.sub(lambda m: f"({m.group(1).strip().lower()})", text)


class LLMUnavailable(RuntimeError):
    """No LLM provider is reachable or configured (HTTP 503)."""


class LLMError(RuntimeError):
    """The provider answered with an error (HTTP 502)."""


def groq_key() -> str | None:
    return os.environ.get("GROQ_API_KEY") or None


def groq_model() -> str:
    # Groq retired its Llama 70B chat models for new keys; gpt-oss-120b is its largest general model.
    return os.environ.get("JEV_GROQ_MODEL", "openai/gpt-oss-120b")


def default_model() -> str:
    """The model the UI should offer first."""
    return f"{GROQ_PREFIX}{groq_model()}" if groq_key() else "llama3.2:3b"


def resolve(model: str | None) -> tuple[str, str]:
    """Return (provider, model id at that provider)."""
    m = (model or "").strip()
    if m in ("", "auto"):
        return ("groq", groq_model()) if groq_key() else ("ollama", "llama3.2:3b")
    if m.startswith(GROQ_PREFIX):
        return "groq", m[len(GROQ_PREFIX) :] or groq_model()
    return "ollama", m


@dataclass
class Completion:
    text: str
    ms: float
    tok_in: int
    tok_out: int
    provider: str
    model: str


def generate(
    prompt: str,
    *,
    model: str | None,
    host: str,
    max_tokens: int,
    temperature: float = 0.0,
) -> Completion:
    provider, name = resolve(model)
    t0 = time.perf_counter()
    if provider == "groq":
        key = groq_key()
        if not key:
            raise LLMUnavailable("Groq is not configured. Set GROQ_API_KEY in .env.")
        body: dict[str, Any] = {
            "model": name,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if _is_reasoning(name):
            # Hidden reasoning counts against max_tokens: a 6-token gate call came back empty.
            # Low effort keeps it to ~35 tokens; the extra budget leaves room for the answer.
            body |= {"reasoning_effort": "low", "include_reasoning": False}
            body["max_tokens"] = max_tokens + REASONING_BUDGET
        try:
            r = requests.post(
                GROQ_URL,
                headers={"Authorization": f"Bearer {key}"},
                json=body,
                timeout=TIMEOUT_S,
            )
        except requests.RequestException as exc:
            raise LLMUnavailable(f"Cannot reach Groq: {type(exc).__name__}") from exc
        if r.status_code == 401:
            raise LLMError("Groq rejected the API key (401). Check GROQ_API_KEY.")
        if r.status_code == 429:
            raise LLMError("Groq rate limit reached (429). Wait a moment and try again.")
        if not r.ok:
            raise LLMError(f"Groq returned HTTP {r.status_code}.")
        data = r.json()
        text = _clean(str(data["choices"][0]["message"]["content"] or "").strip())
        usage = data.get("usage") or {}
        tin, tout = int(usage.get("prompt_tokens") or len(prompt) // 4), int(usage.get("completion_tokens") or 0)
    else:
        try:
            r = requests.post(
                f"{host}/api/generate",
                json={
                    "model": name,
                    "prompt": prompt,
                    "stream": False,
                    "options": {"temperature": temperature, "num_predict": max_tokens},
                },
                timeout=180,
            )
        except requests.ConnectionError as exc:
            raise LLMUnavailable(
                "No LLM is available: Ollama is not running and GROQ_API_KEY is not set."
            ) from exc
        if not r.ok:
            raise LLMError(f"Ollama returned HTTP {r.status_code} for model {name}.")
        data = r.json()
        text = str(data.get("response", "")).strip()
        tin, tout = int(data.get("prompt_eval_count") or len(prompt) // 4), int(data.get("eval_count") or 0)
    ms = (time.perf_counter() - t0) * 1000
    models.REGISTRY.record_call(f"llm:{provider}", ms, label=f"{name} ({provider})", kind="llm")
    models.add_timing("llm", ms)
    return Completion(text, ms, tin, tout, provider, name)


def status(ollama: dict[str, Any]) -> dict[str, Any]:
    """Provider-neutral LLM status for /api/health. ``ollama`` is the existing Ollama probe."""
    models_list: list[str] = []
    if groq_key():
        models_list.append(f"{GROQ_PREFIX}{groq_model()}")
    if ollama.get("up"):
        models_list += list(ollama.get("models") or [])
    provider = "groq" if groq_key() else ("ollama" if ollama.get("up") else None)
    return {
        "up": bool(models_list),
        "provider": provider,
        "model": default_model() if models_list else None,
        "models": models_list,
    }
