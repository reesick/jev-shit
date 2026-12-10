"""``LayaGate.detect_domain`` on awkward questions."""

from __future__ import annotations

import pytest

from jev_cot.lab.domains import DOMAINS

from .cases import QUESTIONS

DOMAIN = next(iter(DOMAINS))


@pytest.mark.parametrize(("name", "question"), QUESTIONS, ids=[q[0] for q in QUESTIONS])
def test_any_question_yields_valid_domain_or_none(gate_for, name, question):
    gate = gate_for({"domain": {"choice": DOMAIN, "answer_confidence": 0.8}})
    dom, scores = gate.detect_domain(question)
    assert dom == DOMAIN
    assert set(scores) == set(DOMAINS) and scores[DOMAIN] == pytest.approx(0.8)


@pytest.mark.parametrize("choice", ["astrology", "", None, 7, "FINANCE "])
def test_unknown_domain_choice_is_none(gate_for, choice):
    dom, scores = gate_for({"domain": {"choice": choice, "answer_confidence": 0.9}}).detect_domain("q")
    assert dom is None and not any(scores.values())


def test_question_is_passed_through_unmodified(fake_router):
    from jev_cot.lab.laya_gate import LayaGate

    seen = []
    router = fake_router(lambda s, q: seen.append(s) or {"answers": {}})
    LayaGate(router).detect_domain("  ⚠ spaced  ")
    assert seen == ["  ⚠ spaced  "]
