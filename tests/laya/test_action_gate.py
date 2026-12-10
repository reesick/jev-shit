"""``LayaGate.decide``: label validation and confidence coercion."""

from __future__ import annotations

import math

import pytest

from .cases import ACTION_ANSWERS, CONFIDENCES

FEATS = {"a": 1.0}


@pytest.mark.parametrize(("name", "answers", "expected"), ACTION_ANSWERS, ids=[c[0] for c in ACTION_ANSWERS])
def test_action_is_always_one_of_the_allowed_labels(gate_for, name, answers, expected):
    gate = gate_for(answers)
    action, conf, probs, ms = gate.decide(FEATS)
    assert action == (expected or "STOP")
    assert action in gate.actions and 0.0 <= conf <= 1.0 and ms >= 0
    assert set(probs) == set(gate.actions)


@pytest.mark.parametrize(("name", "raw"), CONFIDENCES, ids=[c[0] for c in CONFIDENCES])
def test_confidence_is_clamped_to_unit_interval(gate_for, name, raw):
    ans = {"choice": "RETRIEVE"}
    if raw is not None:
        ans["answer_confidence"] = raw
    _, conf, probs, _ = gate_for({"action": ans}).decide(FEATS)
    assert math.isfinite(conf) and 0.0 <= conf <= 1.0
    assert all(0.0 <= p <= 1.0 for p in probs.values())


def test_numeric_string_confidence_is_accepted(gate_for):
    _, conf, _, _ = gate_for({"action": {"choice": "RETRIEVE", "answer_confidence": "0.6"}}).decide(FEATS)
    assert conf == pytest.approx(0.6)
