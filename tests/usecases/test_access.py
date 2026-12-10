"""Role-based access control: enforced in the data scope and inside retrieval."""

from __future__ import annotations

import pytest

from jev_cot.lab.usecases import institution as inst
from jev_cot.lab.usecases.base import Ctx, Forbidden, UseCaseError

from .cases import ALLOWED_KINDS, HIDDEN_STUDENT_COLUMNS


def test_scope_fails_closed_on_unknown_role(data) -> None:
    for role in ("janitor", "", "Director", "root"):
        with pytest.raises(UseCaseError):
            inst.scope(data, Ctx(role))


def test_scope_director_is_everything(data) -> None:
    sc = inst.scope(data, Ctx("director"))
    assert len(sc.students) == 1000 and len(sc.faculty) == 60 and len(sc.courses) == 40


def test_scope_director_can_narrow_by_department(data) -> None:
    sc = inst.scope(data, Ctx("director", "MECH"))
    assert sc.students and {s["dept"] for s in sc.students} == {"MECH"}


@pytest.mark.parametrize("role", list(HIDDEN_STUDENT_COLUMNS))
def test_scope_hides_columns(data, role: str) -> None:
    sc = inst.scope(data, Ctx(role, "CSE"))
    for col in HIDDEN_STUDENT_COLUMNS[role]:
        assert all(col not in s for s in sc.students), (role, col)


def test_professor_sees_only_own_department(data) -> None:
    sc = inst.scope(data, Ctx("professor", "ECE"))
    assert {s["dept"] for s in sc.students} == {"ECE"}
    assert {c["dept"] for c in sc.courses} == {"ECE"}
    assert sc.faculty == []


def test_student_sees_only_self(data) -> None:
    sid = data.students[10]["student_id"]
    sc = inst.scope(data, Ctx("student", user_id=sid))
    assert [s["student_id"] for s in sc.students] == [sid]
    assert {r["student_id"] for r in sc.results} == {sid}


@pytest.mark.parametrize("role", list(ALLOWED_KINDS))
def test_index_contains_only_allowed_kinds(engine, ctx_for, role: str) -> None:
    ctx = ctx_for(role)
    kinds = {p.domain for p in engine.corpus.index(ctx).passages}
    assert kinds <= ALLOWED_KINDS[role]
    assert "policy" in kinds


def test_professor_index_is_limited_to_their_department(engine) -> None:
    for p in engine.corpus.index(Ctx("professor", "CIVIL")).passages:
        meta = engine.corpus.meta[p.pid]
        assert meta["kind"] == "policy" or meta["dept"] == "CIVIL", p.pid


def test_student_index_is_only_their_own_records(engine, data) -> None:
    sid = data.students[3]["student_id"]
    for p in engine.corpus.index(Ctx("student", user_id=sid)).passages:
        meta = engine.corpus.meta[p.pid]
        assert meta["kind"] == "policy" or meta["owner"] == sid, p.pid


def test_visible_is_false_for_unknown_role() -> None:
    assert inst.visible({"kind": "student_academic", "dept": "CSE", "owner": "S0001"}, Ctx("janitor")) is False


def test_retrieval_never_returns_hidden_evidence(engine, jev, ctx_for) -> None:
    out = engine.ask("Which students are below 75% attendance and barred, attendance shortage, and what is their hostel income and scholarship", ctx_for("professor", "MECH"), "jev", jev=jev)
    for e in out["evidence"]:
        meta = engine.corpus.meta[e["id"]]
        assert meta["kind"] in ALLOWED_KINDS["professor"]
        assert meta["kind"] == "policy" or meta["dept"] == "MECH"


def test_student_cannot_retrieve_another_students_record(engine, jev, data) -> None:
    me, other = data.students[5]["student_id"], data.students[6]["student_id"]
    out = engine.ask(f"What is the attendance of {other}? Am I eligible", Ctx("student", user_id=me), "jev", jev=jev)
    assert all(other not in e["text"] and other not in e["id"] for e in out["evidence"])
    assert all(me in e["id"] or e["domain"] == "policy" for e in out["evidence"])


def test_admin_evidence_has_no_grades_or_attendance(engine, jev) -> None:
    out = engine.ask("Who are the fee defaulters and what action should the accounts office take?", Ctx("admin"), "jev", jev=jev)
    assert out["evidence"]
    assert all(e["domain"] in ALLOWED_KINDS["admin"] | {"policy"} for e in out["evidence"])
    assert not any("backlogs" in e["text"] for e in out["evidence"] if e["domain"] == "student_admin")


def test_other_department_mentions_are_ignored_for_professors(engine, jev) -> None:
    out = engine.ask("Which students in mechanical are below 75% attendance?", Ctx("professor", "CSE"), "jev", jev=jev)
    assert out["dept"] == "CSE"
    assert "limited to CSE" in out["scope_note"]


def test_director_dept_mention_narrows_scope(engine, jev) -> None:
    out = engine.ask("Which students in mechanical are below 75% attendance?", Ctx("director"), "jev", jev=jev)
    assert out["dept"] == "MECH"
    assert out["stats"]["students"] == 170


def test_forbidden_is_a_distinct_error(engine, jev) -> None:
    with pytest.raises(Forbidden):
        engine.ask("Who are the fee defaulters?", Ctx("professor", "CSE"), "jev", jev=jev)
