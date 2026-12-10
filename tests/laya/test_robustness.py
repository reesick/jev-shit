"""Feature edge cases: Laya gate must not crash, and JEV must stay valid on the same inputs."""

from __future__ import annotations

import math

import pytest

from .cases import FEATURE_CASES

IDS = [c[0] for c in FEATURE_CASES]


@pytest.mark.parametrize(("name", "overrides"), FEATURE_CASES, ids=IDS)
def test_laya_gate_survives_odd_features(gate_for, feats_for, name, overrides):
    gate = gate_for({"action": {"choice": "RETRIEVE", "answer_confidence": 0.7}})
    action, conf, _, _ = gate.decide(feats_for(overrides))
    assert action in gate.actions and math.isfinite(conf)


@pytest.mark.parametrize(("name", "overrides"), FEATURE_CASES, ids=IDS)
def test_jev_parity_on_odd_features(jev_model, feats_for, name, overrides):
    action, conf, probs, ms = jev_model.decide(feats_for(overrides))
    assert action in jev_model.classes and 0.0 <= conf <= 1.0 and ms >= 0
    assert sum(probs.values()) == pytest.approx(1.0, abs=1e-3)


def test_laya_gate_tolerates_missing_feature_keys(gate_for):
    gate = gate_for({"action": {"choice": "STOP", "answer_confidence": 0.7}})
    assert gate.decide({})[0] == "STOP"


def test_jev_missing_feature_keys_is_a_clean_keyerror(jev_model):
    # Documents current JEV behaviour: a missing key raises KeyError rather than guessing.
    with pytest.raises(KeyError):
        jev_model.decide({})
