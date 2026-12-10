"""Shared fixtures for the use-case tests."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import jev_cot.lab.usecases  # noqa: F401  (registers use cases)
from jev_cot.lab.usecases import api as usecases_api
from jev_cot.lab.usecases.base import Ctx, Engine, get_engine
from jev_cot.lab.usecases.gates import get_jev


@pytest.fixture(scope="session")
def engine() -> Engine:
    return get_engine("institution")


@pytest.fixture(scope="session")
def data(engine: Engine) -> Any:
    return engine.data


@pytest.fixture(scope="session")
def jev() -> Any:
    model = get_jev()
    if model is None:
        pytest.skip("artifacts/lab/jev_model is missing (run the experiment first)")
    return model


class ScriptedGate:
    """A gate that plays a fixed list of actions, then STOP. Makes controller tests deterministic."""

    name = "scripted"

    def __init__(self, actions: list[str]) -> None:
        self.actions = list(actions)
        self.i = 0

    def decide(self, feats: dict[str, float]) -> tuple[str, float, dict[str, float], float]:
        a = self.actions[self.i] if self.i < len(self.actions) else "STOP"
        self.i += 1
        return a, 0.9, {a: 0.9}, 0.01


@pytest.fixture
def scripted() -> Callable[[list[str]], ScriptedGate]:
    return ScriptedGate


class FakeLaya:
    """Stands in for ``LayaAdapter``: scripted step gate plus a router that returns ``route``."""

    name = "laya"

    def __init__(self, actions: list[str] | None = None, route: Any = None) -> None:
        self.gate = ScriptedGate(actions or ["STOP"])
        self.route = route

    def decide(self, feats: dict[str, float]) -> tuple[str, float, dict[str, float], float]:
        return self.gate.decide(feats)

    def route_choice(self, text: str, criteria: dict[str, str]) -> str | None:
        if isinstance(self.route, BaseException):
            raise self.route
        return self.route


@pytest.fixture
def fake_laya() -> Callable[..., FakeLaya]:
    return FakeLaya


@pytest.fixture
def ctx_for(data: Any) -> Callable[..., Ctx]:
    def make(role: str, dept: str | None = None, user_id: str | None = None) -> Ctx:
        if role == "student" and user_id is None:
            user_id = data.students[0]["student_id"]
        if role == "professor" and dept is None:
            dept = "CSE"
        return Ctx(role, dept, user_id)

    return make


@pytest.fixture(scope="session")
def client() -> TestClient:
    app = FastAPI()
    app.include_router(usecases_api.router)
    return TestClient(app)
