"""End-to-end engine runs: every preset question, gate baseline and (if the model loads) gate jev."""

from __future__ import annotations

from dataclasses import asdict

import pytest

from jev_cot.lab.usecases import healthcare
from jev_cot.lab.usecases.base import MAX_STEPS

from .conftest import ctx_of


def pytest_generate_tests(metafunc):
    if "uc_q" in metafunc.fixturenames:
        from jev_cot.lab.usecases import healthcare as h
        from jev_cot.lab.usecases import marketing as m

        pairs = [("marketing", q) for q in m.questions(m.build_data(42))]
        pairs += [("healthcare", q) for q in h.questions(h.build_data(42))]
        metafunc.parametrize("uc_q", pairs, ids=[f"{u}-{q.id}" for u, q in pairs])


def _engine(request, name):
    return request.getfixturevalue("mkt" if name == "marketing" else "hc")


def test_baseline_retrieves_once_then_stops(request, uc_q):
    name, q = uc_q
    out = _engine(request, name).ask(q.text, ctx_of(q), "baseline")
    assert [s["action"] for s in out["steps"]] == ["RETRIEVE", "STOP"]
    assert out["complete"] is False and out["decisions"] == []
    assert out["intent"]["id"] == q.intent
    assert "no decisions" in out["summary"]
    assert out["advisory"]


def test_jev_gate_runs_every_preset_question(request, jev_model, uc_q):
    name, q = uc_q
    eng = _engine(request, name)
    out = eng.ask(q.text, ctx_of(q), "jev", jev=jev_model)
    assert out["intent"]["id"] == q.intent
    assert len(out["steps"]) <= MAX_STEPS + 1
    assert out["steps"][-1]["action"] == "STOP"
    assert out["metrics"]["decisions_made"] >= 1
    if out["complete"]:
        ref, _ = eng.reference(q)
        assert out["decisions"] == [asdict(d) for d in ref.decisions]
        assert out["headline"] == ref.headline
        if name == "healthcare":
            assert all(healthcare.NOTE in d["detail"] for d in out["decisions"])
            assert healthcare.NOTE in out["headline"]


def test_jev_completes_most_questions(request, jev_model):
    done = total = 0
    for name in ("marketing", "healthcare"):
        eng = _engine(request, name)
        for q in eng._questions:
            total += 1
            done += eng.ask(q.text, ctx_of(q), "jev", jev=jev_model)["complete"]
    assert done / total >= 0.5, f"JEV completed only {done}/{total}"


def test_engine_run_is_repeatable(request, jev_model):
    eng = _engine(request, "marketing")
    q = eng._questions[0]
    a = eng.ask(q.text, ctx_of(q), "jev", jev=jev_model)
    b = eng.ask(q.text, ctx_of(q), "jev", jev=jev_model)
    assert [s["action"] for s in a["steps"]] == [s["action"] for s in b["steps"]]
    assert a["decisions"] == b["decisions"]


def test_laya_gate_is_optional(request):
    from jev_cot.lab.usecases.base import UseCaseError
    from jev_cot.lab.usecases.gates import get_laya

    eng = _engine(request, "marketing")
    q = eng._questions[0]
    if get_laya() is None:
        with pytest.raises(UseCaseError):
            eng.ask(q.text, ctx_of(q), "laya", laya=None)
