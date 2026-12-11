"""Lazy loaders for the controllers: the trained JEV model, and optional Laya."""

from __future__ import annotations

import importlib.util
from functools import lru_cache
from typing import Any

from jev_cot.lab import features, pipeline
from jev_cot.lab.jev import LabJEV
from jev_cot.lab.usecases.base import LayaAdapter


@lru_cache(maxsize=1)
def get_jev() -> LabJEV | None:
    """The trained JEV model, or ``None`` when ``artifacts/lab/jev_model`` does not exist."""
    if not features.jev_enabled():
        return None
    path = pipeline.ARTIFACTS / "jev_model"
    if not (path / "meta.json").exists():
        return None
    model = LabJEV.load(path)
    model.decide({f: 0.0 for f in model.features})  # warm up: the first call is slow
    return model


def laya_installed() -> bool:
    return importlib.util.find_spec("laya") is not None


def get_laya() -> LayaAdapter | None:
    """Laya wrapped for the controller, or ``None`` when the optional package is missing."""
    if not (features.laya_enabled() and laya_installed()):
        return None
    from jev_cot.lab.laya_gate import default_gate

    return LayaAdapter(default_gate())


def gate_kwargs(gate: str, use_laya_router: bool = False) -> dict[str, Any]:
    """Keyword arguments for ``Engine.ask`` for one gate name."""
    out: dict[str, Any] = {}
    if gate == "jev":
        out["jev"] = get_jev()
    if gate == "laya" or use_laya_router:
        out["laya"] = get_laya()
    return out
