"""Shared fixtures for the Laya edge-case tests."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import pytest

from jev_cot.lab.env import FEATURES
from jev_cot.lab.laya_gate import LayaGate
from jev_cot.lab.tasks import by_split, generate_tasks
from jev_cot.lab.training import train_jev


class FakeRouter:
    """Stands in for ``laya.Router``: returns ``result`` verbatim, or raises it if an exception."""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls = 0

    def predict(self, state: Any, questions: dict[str, Any]) -> Any:
        self.calls += 1
        if isinstance(self.result, BaseException):
            raise self.result
        if callable(self.result):
            return self.result(state, questions)
        return self.result


@pytest.fixture
def fake_router() -> Callable[[Any], FakeRouter]:
    return FakeRouter


@pytest.fixture
def gate_for(fake_router: Callable[[Any], FakeRouter]) -> Callable[[Any], LayaGate]:
    """``gate_for(answers)`` wraps a ``{"answers": ...}`` result; ``gate_for(raw=...)`` is verbatim."""

    def make(answers: Any = None, *, raw: Any = None) -> LayaGate:
        return LayaGate(fake_router(raw if raw is not None else {"answers": answers}))

    return make


@pytest.fixture
def feats_for() -> Callable[[dict[str, float]], dict[str, float]]:
    """All-zero feature dict; an override key ``"*"`` sets every feature."""

    def make(overrides: dict[str, float]) -> dict[str, float]:
        base = dict.fromkeys(FEATURES, 0.0)
        if "*" in overrides:
            base = dict.fromkeys(FEATURES, overrides["*"])
        return {**base, **{k: v for k, v in overrides.items() if k != "*"}}

    return make


@pytest.fixture(scope="session")
def jev_model() -> Any:
    tasks = generate_tasks(seed=42, per_company=8)
    return train_jev(
        by_split(tasks, "train"), by_split(tasks, "calib"), dagger_rounds=1, seeds=(0,)
    ).model


@pytest.fixture(scope="session")
def real_laya() -> LayaGate:
    """A LayaGate over the real package; opt in with JEV_TEST_REAL_LAYA=1."""
    if os.environ.get("JEV_TEST_REAL_LAYA") != "1":
        pytest.skip("set JEV_TEST_REAL_LAYA=1 to run against the real Laya package")
    pytest.importorskip("laya")
    return LayaGate()
