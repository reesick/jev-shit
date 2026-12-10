"""Opt-in Laya gate: exercised with a fake Router, so no laya install or weights are needed."""

from __future__ import annotations

from typing import Any

import pytest

from jev_cot.lab import ask as qa
from jev_cot.lab import laya_gate as lg
from jev_cot.lab.domains import DOMAINS
from jev_cot.lab.laya_gate import LayaGate, LayaUnavailable


class FakeRouter:
    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.calls: list[tuple[Any, dict[str, Any]]] = []

    def predict(self, state: Any, questions: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((state, questions))
        return {"answers": {k: v for k, v in self.answers.items() if k in questions}}


def test_decide_returns_jev_shaped_tuple() -> None:
    gate = LayaGate(FakeRouter({"action": {"choice": "RETRIEVE", "confidence": 0.8}}))
    action, conf, probs, ms = gate.decide({"a": 1.0, "b": 0.5})
    assert action == "RETRIEVE" and conf == 0.8 and ms >= 0
    assert probs["RETRIEVE"] == 0.8 and set(probs) == set(gate.actions)


def test_decide_confidence_falls_back_to_probs() -> None:
    gate = LayaGate(FakeRouter({"action": {"choice": "STOP", "probs": {"STOP": 0.6}}}))
    assert gate.decide({"a": 1.0})[:2] == ("STOP", 0.6)


@pytest.mark.parametrize("answers", [{}, {"action": {}}, {"action": {"choice": "DANCE"}}])
def test_decide_unusable_answer_stops(answers: dict[str, Any]) -> None:
    action, conf, _, _ = LayaGate(FakeRouter(answers)).decide({"a": 1.0})
    assert (action, conf) == ("STOP", 0.0)


def test_detect_domain() -> None:
    dom = next(iter(DOMAINS))
    gate = LayaGate(FakeRouter({"domain": {"choice": dom, "confidence": 0.9}}))
    assert gate.detect_domain("anything")[0] == dom
    assert LayaGate(FakeRouter({"domain": {"choice": "nope"}})).detect_domain("x")[0] is None


def test_missing_laya_raises_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(__import__("sys").modules, "laya", None)  # forces ImportError
    with pytest.raises(LayaUnavailable, match="not installed"):
        LayaGate().decide({"a": 1.0})


def test_ask_rejects_unknown_gate_and_reports_missing_laya(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="gate must be"):
        qa.ask("q?", gate="nope", jev=None, model="m", host="h")
    monkeypatch.setattr(lg, "_default", None)
    monkeypatch.setitem(__import__("sys").modules, "laya", None)
    with pytest.raises(ValueError, match="not installed"):
        qa.ask("What is the Rule of 72 at 8%?", gate="laya", jev=None, model="m", host="h")


def test_ask_with_laya_gate_stops_immediately(monkeypatch: pytest.MonkeyPatch) -> None:
    # STOP on the first decision, then stub the answer writer so no Ollama is needed.
    monkeypatch.setattr(qa.Run, "answer", lambda self: "stub answer")
    gate = LayaGate(FakeRouter({"action": {"choice": "STOP", "confidence": 0.9}}))
    out = qa.ask(
        "What is the Rule of 72 at 8%?", gate="laya", jev=None, model="m", host="h", laya=gate
    )
    assert out["gate"] == "laya"
    assert out["steps"][0]["source"] == "laya" and out["steps"][0]["action"] == "STOP"


def test_answer_confidence_preferred_over_entropy_confidence() -> None:
    # Laya's plain ``confidence`` is a normalised entropy; gating uses ``answer_confidence``.
    gate = LayaGate(
        FakeRouter({"action": {"choice": "RETRIEVE", "confidence": 0.2, "answer_confidence": 0.77}})
    )
    action, conf, _, _ = gate.decide({"x": 1.0})
    assert action == "RETRIEVE" and conf == 0.77
