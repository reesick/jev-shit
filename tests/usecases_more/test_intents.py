"""Intents compute concrete, correct, deterministic decisions; routing and the note are enforced."""

from __future__ import annotations

import pytest

from jev_cot.lab.usecases import healthcare, marketing
from jev_cot.lab.usecases.base import Ctx

from . import cases
from .conftest import ctx_of

PRIORITIES = {"Critical", "High", "Medium", "Low"}


def _qids(engine):
    return [q.id for q in engine._questions]


def pytest_generate_tests(metafunc):
    if "mq" in metafunc.fixturenames:
        qs = marketing.questions(marketing.build_data(42))
        metafunc.parametrize("mq", qs, ids=[q.id for q in qs])
    if "hq" in metafunc.fixturenames:
        qs = healthcare.questions(healthcare.build_data(42))
        metafunc.parametrize("hq", qs, ids=[q.id for q in qs])


def test_enough_preset_questions(mkt, hc):
    assert len(mkt._questions) >= cases.MIN_PRESET_QUESTIONS
    assert len(hc._questions) >= cases.MIN_PRESET_QUESTIONS


def _check_decisions(res):
    assert res.decisions, res.headline
    for d in res.decisions:
        assert d.action and d.target and d.owner
        assert d.priority in PRIORITIES
        assert isinstance(d.count, int) and d.count >= 0
        assert isinstance(d.evidence_ids, list)


def test_marketing_question_routes_and_decides(mkt, mq):
    ctx = ctx_of(mq)
    assert mkt.route_rules(mq.text, ctx)[0] == mq.intent
    assert ctx.role in mkt.uc.intents[mq.intent].roles
    res, rows = mkt.reference(mq)
    _check_decisions(res)
    if mq.needs_branch:
        assert rows


def test_healthcare_question_routes_and_decides(hc, hq):
    ctx = ctx_of(hq)
    assert hc.route_rules(hq.text, ctx)[0] == hq.intent
    assert ctx.role in hc.uc.intents[hq.intent].roles
    res, rows = hc.reference(hq)
    _check_decisions(res)
    if hq.needs_branch:
        assert rows


def test_reference_is_deterministic(mkt, hc):
    for eng in (mkt, hc):
        for q in eng._questions:
            a, ra = eng.reference(q)
            b, rb = eng.reference(q)
            assert a == b and ra == rb


# ── marketing known answers ──────────────────────────────────────────────────
def test_two_proportion_z_known_value():
    z, p = marketing.two_proportion_z(*(cases.Z_CASE[k] for k in ("c1", "n1", "c2", "n2")))
    assert z == pytest.approx(cases.Z_CASE["z"], abs=1e-3)
    assert p == pytest.approx(cases.Z_CASE["p"], abs=1e-3)
    assert marketing.two_proportion_z(50, 1000, 50, 1000) == (0.0, 1.0)


def test_ols_forecast_extends_a_line():
    assert marketing._ols_forecast(cases.OLS_CASE["ys"], cases.OLS_CASE["next"]) == pytest.approx(cases.OLS_CASE["expected"])


def test_pause_decisions_match_the_policy(mkt):
    q = next(x for x in mkt._questions if x.id == "cmo-pause")
    res, _ = mkt.reference(q)
    by_id = {c["campaign_id"]: c for c in mkt.data.campaigns}
    want = {c["campaign_id"] for c in mkt.data.campaigns if c["status"] == "active" and c["spend"] >= 2000 and c["roas"] < 1.5}
    assert res.stats["below_min_roas"] == len(want)
    assert sum(d.count for d in res.decisions) == len(want)
    for d in res.decisions:
        for cid in d.evidence_ids:
            assert cid in want and by_id[cid]["roas"] < 1.5


def test_ab_test_decisions_follow_the_rules(mkt):
    res = marketing._ab(mkt.uc.scope(mkt.data, Ctx("cmo")), Ctx("cmo"))
    assert sum(res.stats[k] for k in ("roll_out", "keep_control", "extend", "inconclusive")) == 14
    by_id = {t["test_id"]: t for t in mkt.data.ab_tests}
    for d in res.decisions:
        for tid in d.evidence_ids:
            t = by_id[tid]
            z, p = marketing.two_proportion_z(t["control_conv"], t["control_n"], t["variant_conv"], t["variant_n"])
            small = min(t["control_n"], t["variant_n"]) < 1000
            if d.action == "Roll out the variant":
                assert p < 0.05 and not small
            if d.action.startswith("Extend"):
                assert small
            if d.action.startswith("Close"):
                assert not small and not (p < 0.05)


def test_forecast_flags_only_channels_over_ten_percent(mkt):
    res = marketing._forecast(mkt.uc.scope(mkt.data, Ctx("cmo")), Ctx("cmo"))
    plan = {(p["channel"], p["month"]): p for p in mkt.data.plan}
    for ch in res.stats["overrun_channels"]:
        hist = [float(plan[(ch, m)]["actual_spend"]) for m in range(7, 13)]
        f = marketing._ols_forecast(hist, 7)
        assert f > plan[(ch, 13)]["planned_budget"] * 1.10


def test_churn_flags_only_segments_above_threshold(mkt):
    res = marketing._churn(mkt.uc.scope(mkt.data, Ctx("cmo")), Ctx("cmo"))
    for seg in res.stats["segments"]:
        rows = [k for k in mkt.data.cohorts if k["segment"] == seg]
        assert sum(k["churned_90d"] for k in rows) / sum(k["customers"] for k in rows) >= 0.25


def test_realloc_moves_from_weak_to_strong(mkt):
    res = marketing._realloc(mkt.uc.scope(mkt.data, Ctx("cmo")), Ctx("cmo"))
    tab = marketing._channel_table(mkt.uc.scope(mkt.data, Ctx("cmo")))
    assert all(tab[c]["roas"] < 1.5 for c in res.stats["donors"])
    assert all(tab[c]["roas"] >= 3.0 for c in res.stats["receivers"])


# ── healthcare known answers ─────────────────────────────────────────────────
def test_reorder_only_lists_low_stock(hc):
    res = healthcare._reorder(hc.uc.scope(hc.data, Ctx("pharmacist")), Ctx("pharmacist"))
    inv = {i["drug_id"]: i for i in hc.data.inventory}
    assert res.stats["reorder"] == sum(1 for i in inv.values() if i["stock"] <= i["reorder_level"])
    for d in res.decisions:
        for did in d.evidence_ids:
            assert inv[did]["stock"] <= inv[did]["reorder_level"]


def test_occupancy_levels(hc):
    res = healthcare._occupancy(hc.uc.scope(hc.data, Ctx("medical_director")), Ctx("medical_director"))
    beds = {b["ward"]: b["beds"] for b in hc.data.beds}
    occ = {w: sum(1 for p in hc.data.patients if p["ward"] == w and p["status"] == "inpatient") / beds[w] for w in beds}
    assert res.stats["full"] == sum(1 for v in occ.values() if v >= 1.0)
    assert res.stats["red"] == sum(1 for v in occ.values() if 0.92 <= v < 1.0)
    assert res.stats["amber"] == sum(1 for v in occ.values() if 0.85 <= v < 0.92)


def test_followup_only_unreached_recent_discharges(hc):
    res = healthcare._followup(hc.uc.scope(hc.data, Ctx("medical_director")), Ctx("medical_director"))
    by = {p["patient_id"]: p for p in hc.data.patients}
    for d in res.decisions:
        for pid in d.evidence_ids:
            p = by[pid]
            assert p["status"] == "discharged" and p["discharge_days_ago"] <= 30 and not p["follow_up_call_done"]
            assert p["risk_score"] >= 0.4


def test_ward_view_equals_filtered_director_view(hc):
    for ward in cases.HEALTH_WARDS:
        nurse = healthcare._occupancy(hc.uc.scope(hc.data, Ctx("ward_nurse", ward)), Ctx("ward_nurse", ward))
        views = hc.uc.dept_views(hc.uc.scope(hc.data, Ctx("medical_director")))
        direct = healthcare._occupancy(views[ward], Ctx("medical_director"))
        assert nurse.metric == direct.metric


def test_every_healthcare_output_carries_the_note(hc):
    for q in hc._questions:
        res, _ = hc.reference(q)
        assert cases.NOTE_FRAGMENT in res.headline
        assert res.stats["notice"] == healthcare.NOTE
        assert res.decisions and all(d.detail.endswith(healthcare.NOTE) for d in res.decisions)
    assert healthcare.NOTE in healthcare.overview(hc.data, Ctx("medical_director"))["notice"]


def test_policy_document_states_it_is_not_medical_advice():
    text = " ".join(t for texts in healthcare.POLICIES.values() for t in texts).lower()
    assert "not medical advice" in text


def test_patient_my_care_is_self_only(hc):
    q = next(x for x in hc._questions if x.id == "pt-call")
    res, _ = hc.reference(q)
    assert res.stats["patient"] == q.user_id
    assert all(set(d.evidence_ids) <= {q.user_id} or all(e.startswith(("A", "RX")) for e in d.evidence_ids) for d in res.decisions)
