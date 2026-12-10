"""Opt-in run against the real Laya package (JEV_TEST_REAL_LAYA=1): contract, not accuracy."""

from __future__ import annotations

import math

import pytest

from jev_cot.lab.domains import DOMAINS

from .cases import FEATURE_CASES, QUESTIONS

pytestmark = pytest.mark.real_laya


@pytest.mark.parametrize(("name", "question"), QUESTIONS, ids=[q[0] for q in QUESTIONS])
def test_real_domain_contract(real_laya, name, question):
    dom, scores = real_laya.detect_domain(question)
    assert dom is None or dom in DOMAINS
    assert set(scores) == set(DOMAINS) and all(0.0 <= v <= 1.0 for v in scores.values())


@pytest.mark.parametrize(("name", "overrides"), FEATURE_CASES[:3], ids=[c[0] for c in FEATURE_CASES[:3]])
def test_real_action_contract(real_laya, feats_for, name, overrides):
    action, conf, _, ms = real_laya.decide(feats_for(overrides))
    assert action in real_laya.actions and math.isfinite(conf) and 0.0 <= conf <= 1.0 and ms >= 0
