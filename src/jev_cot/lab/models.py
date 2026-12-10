"""
jev_cot.lab.models
==================
Bookkeeping for every model the server runs (JEV gate, Laya, the LLM): when it loaded, how long
loading took, how many calls it served and how long they took. ``/api/models/status`` reads
``REGISTRY``.

Per-request timings (model load, LLM, gate) are collected in a context variable and turned into a
``Server-Timing`` header by the timing middleware in ``ops.py``.
"""

from __future__ import annotations

import threading
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

# One mutable dict per request; the middleware sets it, code anywhere in the request adds to it.
_TIMINGS: ContextVar[dict[str, float] | None] = ContextVar("jev_timings", default=None)


def start_request() -> dict[str, float]:
    t: dict[str, float] = {}
    _TIMINGS.set(t)
    return t


def add_timing(name: str, ms: float) -> None:
    """Add ``ms`` to the current request's ``name`` timing (no-op outside a request)."""
    t = _TIMINGS.get()
    if t is not None:
        t[name] = t.get(name, 0.0) + float(ms)


@dataclass
class ModelStat:
    id: str
    kind: str
    label: str
    loaded: bool = False
    load_ms: float | None = None
    loaded_at: str | None = None
    calls: int = 0
    total_ms: float = 0.0
    last_used_at: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "label": self.label,
            "loaded": self.loaded,
            "load_ms": None if self.load_ms is None else round(self.load_ms, 2),
            "loaded_at": self.loaded_at,
            "calls": self.calls,
            "avg_ms": round(self.total_ms / self.calls, 3) if self.calls else None,
            "last_used_at": self.last_used_at,
        }


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class Registry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stats: dict[str, ModelStat] = {}

    def _get(self, mid: str, kind: str, label: str | None) -> ModelStat:
        st = self._stats.get(mid)
        if st is None:
            st = self._stats[mid] = ModelStat(mid, kind, label or mid)
        elif label:
            st.label = label
        return st

    def declare(self, mid: str, kind: str, label: str) -> None:
        with self._lock:
            self._get(mid, kind, label)

    def record_load(self, mid: str, ms: float, *, kind: str, label: str | None = None) -> None:
        with self._lock:
            st = self._get(mid, kind, label)
            st.loaded, st.load_ms, st.loaded_at = True, float(ms), _now()
        add_timing("model_load", ms)

    def record_call(self, mid: str, ms: float, *, kind: str, label: str | None = None) -> None:
        with self._lock:
            st = self._get(mid, kind, label)
            st.loaded = True
            st.calls += 1
            st.total_ms += float(ms)
            st.last_used_at = _now()

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [s.public() for s in self._stats.values()]


REGISTRY = Registry()
