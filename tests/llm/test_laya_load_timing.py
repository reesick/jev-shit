"""Laya's checkpoint loads on the first predict: that call is the load time, not a normal call."""

from jev_cot.lab import models
from jev_cot.lab.laya_gate import LayaGate


class FakeRouter:
    def predict(self, state, questions):
        return {"answers": {"action": {"choice": "STOP", "answer_confidence": 0.9}}}


def test_first_predict_is_recorded_as_load_then_calls(monkeypatch) -> None:
    reg = models.Registry()
    monkeypatch.setattr("jev_cot.lab.laya_gate.REGISTRY", reg)
    gate = LayaGate(FakeRouter())
    gate.decide({"x": 1.0})
    laya = next(m for m in reg.snapshot() if m["id"] == "laya")
    assert laya["load_ms"] is not None and laya["calls"] == 0
    gate.decide({"x": 1.0})
    gate.decide({"x": 1.0})
    laya = next(m for m in reg.snapshot() if m["id"] == "laya")
    assert laya["calls"] == 2
