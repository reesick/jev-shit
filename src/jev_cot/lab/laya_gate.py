"""
jev_cot.lab.laya_gate
=====================
Opt-in third controller for Ask JEV, backed by Laya (https://github.com/NandhaKishorM/laya),
a typed-decision model: one forward pass answers a dict of typed questions about a text state.

* ``LayaGate.decide(feats)`` has the same shape as ``LabJEV.decide`` and picks the next action.
* ``LayaGate.detect_domain(question)`` is an alternative to the BM25 ``detect_domain``.

``laya`` is imported lazily, so nothing changes when it is not installed
(``pip install "jev-cot[laya]"``). Weights are fetched from the Hugging Face Hub on first use.

Environment: ``JEV_LAYA_DEVICE`` (cuda, mps, xpu or cpu; default is Laya's auto-pick) and
``JEV_LAYA_MODEL`` (``english``, ``multilingual`` or ``typed-decisions``; default ``english``).
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from typing import Any

from jev_cot.lab import features
from jev_cot.lab.domains import DOMAINS
from jev_cot.lab.models import REGISTRY, add_timing

log = logging.getLogger(__name__)

ACTION_CRITERIA: dict[str, str] = {
    "RETRIEVE": "the evidence is missing or thin: search the knowledge base for more passages",
    "COMPUTE": "the question needs arithmetic and the figures are already in hand",
    "BRANCH": "the question compares or has several parts: look up each side separately",
    "CONTINUE": "make progress with another reasoning step without a tool call",
    "STOP": "the evidence covers the question: write the answer now",
}


class LayaUnavailable(RuntimeError):
    """Raised when the optional ``laya`` package is missing or cannot load."""


def _load_router() -> Any:
    if not features.laya_enabled():
        raise LayaUnavailable(features.LAYA_OFF)
    try:
        from laya import Router  # lazy: optional dependency
    except ImportError as exc:
        raise LayaUnavailable(
            'Laya is not installed. Run `uv sync --extra laya` or `pip install "jev-cot[laya]"`.'
        ) from exc
    kwargs: dict[str, Any] = {"default": os.environ.get("JEV_LAYA_MODEL", "english")}
    if device := os.environ.get("JEV_LAYA_DEVICE"):
        kwargs["device"] = device
    REGISTRY.declare("laya", "router", "Laya " + kwargs["default"])
    # Router() is lazy: the checkpoint loads on the first predict, which _timed records as the load.
    return Router(**kwargs)


def _describe(feats: dict[str, float]) -> str:
    return "; ".join(f"{k}={round(float(v), 3)}" for k, v in feats.items())


def _answer(res: Any, name: str) -> tuple[str | None, float]:
    """Pull (choice, confidence) out of a Laya result, tolerating missing keys."""
    try:
        ans = res["answers"][name]
    except (KeyError, TypeError):
        return None, 0.0
    if not isinstance(ans, dict):
        return None, 0.0
    choice = ans.get("choice")
    probs = ans.get("probs") or ans.get("probabilities") or {}
    # ``answer_confidence`` is max(p), the number Laya documents for gating; plain
    # ``confidence`` is a normalised entropy and reads much lower.
    conf = ans.get("answer_confidence")
    if conf is None and isinstance(probs, dict) and choice in probs:
        conf = probs[choice]
    if conf is None:
        conf = ans.get("confidence")
    label = choice if isinstance(choice, str) and choice else None
    try:
        value = float(conf if conf is not None else 0.0)
    except (TypeError, ValueError):
        return label, 0.0
    # Clamp: NaN, inf and out-of-range values must not leak into the controller.
    return label, min(1.0, max(0.0, value)) if math.isfinite(value) else 0.0


class LayaGate:
    """Chooses the next controller action (and optionally the domain) with Laya."""

    def __init__(self, router: Any | None = None, actions: tuple[str, ...] | None = None) -> None:
        self._router = router
        self._lock = threading.Lock()
        self.actions = tuple(actions or ACTION_CRITERIA)
        self._warm = False

    @property
    def router(self) -> Any:
        with self._lock:
            if self._router is None:
                self._router = _load_router()
            return self._router

    @staticmethod
    def _predict(router: Any, state: Any, questions: dict[str, Any]) -> Any:
        """Call Laya; a failing router degrades to an empty result instead of crashing the run."""
        try:
            return router.predict(state, questions)
        except Exception:  # noqa: BLE001 - any inference failure must degrade, not abort
            log.warning("laya predict failed; degrading", exc_info=True)
            return None

    def _timed(self, router: Any, state: Any, questions: dict[str, Any], timing: str) -> tuple[Any, float]:
        """Predict and record it. The first call loads the checkpoint, so it counts as model load
        (load + first inference) and stays out of the per-call average."""
        t0 = time.perf_counter()
        res = self._predict(router, state, questions)
        ms = (time.perf_counter() - t0) * 1000.0
        if not self._warm:
            self._warm = True
            REGISTRY.record_load("laya", ms, kind="router")
        else:
            REGISTRY.record_call("laya", ms, kind="router")
            add_timing(timing, ms)
        return res, ms

    def decide(self, feats: dict[str, float]) -> tuple[str, float, dict[str, float], float]:
        """Return (action, confidence, probs, measured_ms) for one state."""
        questions = {
            "action": {
                "type": "choice",
                "instructions": "Pick the next step of a retrieval-and-reasoning controller.",
                "criteria": {a: ACTION_CRITERIA.get(a, a) for a in self.actions},
            }
        }
        router = self.router  # LayaUnavailable (not installed) must propagate
        res, ms = self._timed(router, _describe(feats), questions, "gate")
        choice, conf = _answer(res, "action")
        if choice not in self.actions:
            # An unusable answer must not loop the controller: stopping is the safe action.
            choice, conf = "STOP", 0.0
        probs = {a: 0.0 for a in self.actions}
        probs[choice] = round(conf, 5)
        return choice, conf, probs, ms

    def detect_domain(self, question: str) -> tuple[str | None, dict[str, float]]:
        """Pick the knowledge-base domain with a Laya ``choice`` question."""
        questions = {
            "domain": {
                "type": "choice",
                "instructions": "Which knowledge base should answer this question?",
                "criteria": {k: d["label"] for k, d in DOMAINS.items()},
            }
        }
        router = self.router  # may load the model; that time is recorded as model_load
        res, _ = self._timed(router, question, questions, "router")
        choice, conf = _answer(res, "domain")
        scores = {k: 0.0 for k in DOMAINS}
        if choice not in DOMAINS:
            return None, scores
        scores[choice] = round(conf, 3)
        return choice, scores


_default: LayaGate | None = None
_default_lock = threading.Lock()


def default_gate() -> LayaGate:
    """Process-wide gate, so the model loads once."""
    global _default
    with _default_lock:
        if _default is None:
            _default = LayaGate()
        return _default
