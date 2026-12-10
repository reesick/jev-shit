"""The decision engine: routing, the controller loop, gates, and reference agreement."""

from __future__ import annotations

import pytest

from jev_cot.lab.usecases.base import Ctx, Forbidden, Unroutable, UseCaseError
from jev_cot.lab.usecases.institution import INSTITUTION

from .cases import MIN_ROUTER_ACCURACY

QUESTIONS = INSTITUTION.questions(INSTITUTION.build_data(42))
IDS = [q.id for q in QUESTIONS]


def test_at_least_sixteen_presets_across_four_roles() -> None:
    assert len(QUESTIONS) >= 16
    assert {q.role for q in QUESTIONS} == {"director", "admin", "professor", "student"}


def test_router_accuracy_on_presets_and_paraphrases(engine) -> None:
    cases = [(q.text, q) for q in QUESTIONS] + [(v, q) for q in QUESTIONS for v in q.variants]
    hits = sum(engine.route_rules(t, Ctx(q.role))[0] == q.intent for t, q in cases)
    assert hits / len(cases) >= MIN_ROUTER_ACCURACY


def test_unroutable_question_is_rejected(engine) -> None:
    with pytest.raises(Unroutable):
        engine.route_rules("Tell me a joke about penguins please", Ctx("director"))


def test_student_questions_default_to_own_standing(engine) -> None:
    assert engine.route_rules("Am I okay this semester?", Ctx("student", user_id="S0001"))[0] == "own_standing"


@pytest.mark.parametrize("q", QUESTIONS, ids=IDS)
def test_jev_computes_and_decisions_match_reference(engine, jev, q) -> None:
    out = engine.ask(q.text, Ctx(q.role, q.dept, q.user_id), "jev", jev=jev)
    ref, _ = engine.reference(q)
    assert out["intent"]["id"] == q.intent
    assert out["complete"] is True
    assert [(d["action"], d["count"]) for d in out["decisions"]] == [d.signature() for d in ref.decisions]
    assert out["steps"][-1]["action"] == "STOP"


@pytest.mark.parametrize("q", QUESTIONS, ids=IDS)
def test_baseline_retrieves_but_makes_no_decisions(engine, q) -> None:
    out = engine.ask(q.text, Ctx(q.role, q.dept, q.user_id), "baseline")
    assert [s["action"] for s in out["steps"]] == ["RETRIEVE", "STOP"]
    assert out["complete"] is False and out["decisions"] == []
    assert "stopped before the data analysis" in out["summary"]


def test_scripted_full_path_equals_reference_with_breakdown(engine, scripted) -> None:
    q = next(q for q in QUESTIONS if q.needs_branch)
    gate = scripted(["RETRIEVE", "COMPUTE", "BRANCH"])
    out = _ask_with(engine, q, gate)
    ref, rows = engine.reference(q)
    assert out["breakdown"] == rows and len(rows) >= 2
    assert [(d["action"], d["count"]) for d in out["decisions"]] == [d.signature() for d in ref.decisions]


def _ask_with(engine, q, gate):
    return engine.ask(q.text, Ctx(q.role, q.dept, q.user_id), "laya", laya=gate)


def test_stop_immediately_yields_no_decisions(engine, scripted) -> None:
    q = QUESTIONS[0]
    out = _ask_with(engine, q, scripted(["STOP"]))
    assert out["decisions"] == [] and out["metrics"]["computed"] is False


def test_no_progress_guard_stops_a_looping_gate(engine, scripted) -> None:
    q = QUESTIONS[0]
    out = _ask_with(engine, q, scripted(["CONTINUE"] * 20))
    assert out["steps"][-1]["source"] == "guard"
    assert len(out["steps"]) <= 4


def test_step_limit_guard(engine, scripted) -> None:
    q = QUESTIONS[0]
    out = _ask_with(engine, q, scripted(["RETRIEVE"] * 20))
    assert len(out["steps"]) <= 8 + 1


def test_unknown_action_is_ignored_not_crashed(engine, scripted) -> None:
    q = QUESTIONS[0]
    out = _ask_with(engine, q, scripted(["ESCALATE", "RETRIEVE", "COMPUTE"]))
    assert out["complete"] is True
    assert "ignored" in out["steps"][0]["note"]


def test_branch_is_unproductive_when_only_one_group_is_visible(engine, scripted) -> None:
    q = next(q for q in QUESTIONS if q.role == "professor")
    out = _ask_with(engine, q, scripted(["BRANCH", "RETRIEVE", "COMPUTE"]))
    assert out["steps"][0]["productive"] is False
    assert "nothing to compare" in out["steps"][0]["note"]


def test_features_have_the_fifteen_jev_inputs(engine, scripted) -> None:
    out = _ask_with(engine, QUESTIONS[0], scripted(["RETRIEVE"]))
    from jev_cot.lab.env import FEATURES

    assert set(out["steps"][0]["features"]) == set(FEATURES)


def test_laya_router_is_used_when_it_answers(engine, fake_laya) -> None:
    q = QUESTIONS[0]
    laya = fake_laya(["RETRIEVE", "COMPUTE"], route=q.intent)
    out = engine.ask(q.text, Ctx(q.role), "laya", laya=laya, use_laya_router=True)
    assert out["intent"]["router"] == "laya"


def test_laya_router_failure_falls_back_to_rules(engine, fake_laya) -> None:
    q = QUESTIONS[0]
    laya = fake_laya(["RETRIEVE", "COMPUTE"], route=RuntimeError("boom"))
    out = engine.ask(q.text, Ctx(q.role), "laya", laya=laya, use_laya_router=True)
    assert out["intent"]["router"] == "rules" and out["intent"]["id"] == q.intent


def test_laya_router_garbage_label_falls_back_to_rules(engine, fake_laya) -> None:
    q = QUESTIONS[0]
    out = engine.ask(q.text, Ctx(q.role), "laya", laya=fake_laya(["STOP"], route="not_an_intent"), use_laya_router=True)
    assert out["intent"]["router"] == "rules"


def test_laya_router_cannot_bypass_role_permissions(engine, fake_laya) -> None:
    laya = fake_laya(["STOP"], route="fee_defaulters")
    with pytest.raises(Forbidden):
        engine.ask("Who owes money?", Ctx("professor", "CSE"), "laya", laya=laya, use_laya_router=True)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"question": "hi"}, "at least 3"),
        ({"question": "Which students are below 75% attendance?", "gate": "oracle"}, "gate must be"),
    ],
)
def test_input_validation(engine, kwargs, message) -> None:
    kwargs = {"gate": "baseline"} | kwargs
    with pytest.raises(UseCaseError, match=message):
        engine.ask(kwargs.pop("question"), Ctx("director"), **kwargs)


def test_missing_gate_object_is_an_error(engine) -> None:
    with pytest.raises(UseCaseError, match="not available"):
        engine.ask(QUESTIONS[0].text, Ctx("director"), "jev", jev=None)


def test_every_decision_has_owner_and_priority(engine, jev) -> None:
    for q in QUESTIONS:
        for d in engine.ask(q.text, Ctx(q.role, q.dept, q.user_id), "jev", jev=jev)["decisions"]:
            assert d["owner"] and d["priority"] in {"Critical", "High", "Medium", "Low"} and d["count"] >= 1
