"""Access control: enforced in the data scope AND inside retrieval, for every role."""

from __future__ import annotations

import pytest

from jev_cot.lab.usecases import healthcare, marketing
from jev_cot.lab.usecases.base import Ctx, Forbidden, UseCaseError

from . import cases


def _visible(engine, ctx):
    return engine.corpus.visible_passages(ctx)


# ── marketing ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("channel", cases.MARKETING_CHANNELS)
def test_channel_manager_never_sees_another_channel(mkt, channel):
    ctx = Ctx("channel_manager", channel)
    sc = mkt.uc.scope(mkt.data, ctx)
    assert sc.campaigns and {c["channel"] for c in sc.campaigns} == {channel}
    assert {t["channel"] for t in sc.tests} <= {channel}
    assert {p["channel"] for p in sc.plan} == {channel}
    assert sc.cohorts == []
    vis = _visible(mkt, ctx)
    for p in vis:
        m = mkt.corpus.meta[p.pid]
        assert m["kind"] == "policy" or m["dept"] == channel
        assert m["kind"] in cases.MARKETING_KINDS["channel_manager"]
    vis_ids = {p.pid for p in vis}
    assert not any(f"camp-{c['campaign_id']}" in vis_ids for c in mkt.data.campaigns if c["channel"] != channel)


def test_channel_manager_cannot_retrieve_other_channels(mkt):
    out = mkt.ask("Which email and display campaigns have an outlier CAC?", Ctx("channel_manager", "search"), "baseline")
    for ev in out["evidence"]:
        meta = mkt.corpus.meta[ev["id"]]
        assert meta["kind"] == "policy" or meta["dept"] == "search"


def test_analyst_sees_aggregates_only(mkt):
    ctx = Ctx("analyst")
    sc = mkt.uc.scope(mkt.data, ctx)
    assert sc.owners == []
    assert all("owner" not in c and "agency" not in c for c in sc.campaigns)
    kinds = {mkt.corpus.meta[p.pid]["kind"] for p in _visible(mkt, ctx)}
    assert kinds <= cases.MARKETING_KINDS["analyst"]
    assert "campaign" not in kinds and "owner_perf" not in kinds


def test_agency_sees_only_assigned_campaigns(mkt):
    for ag in marketing.AGENCIES:
        ctx = Ctx("agency", user_id=ag)
        sc = mkt.uc.scope(mkt.data, ctx)
        assert {c["agency"] for c in sc.campaigns} <= {ag}
        assert sc.cohorts == [] and sc.tests == [] and sc.plan == [] and sc.owners == []
        for p in _visible(mkt, ctx):
            m = mkt.corpus.meta[p.pid]
            assert m["kind"] in cases.MARKETING_KINDS["agency"]
            assert m["kind"] == "policy" or m["agency"] == ag


def test_agency_visible_campaigns_equal_assigned(mkt):
    ctx = Ctx("agency", user_id="AG02")
    assigned = {f"camp-{c['campaign_id']}" for c in mkt.data.campaigns if c["agency"] == "AG02"}
    seen = {p.pid for p in _visible(mkt, ctx) if p.pid.startswith("camp-")}
    assert seen == assigned and assigned


def test_cmo_sees_everything(mkt):
    ctx = Ctx("cmo")
    assert len(_visible(mkt, ctx)) == len(mkt.corpus.passages)
    assert len(mkt.uc.scope(mkt.data, ctx).campaigns) == 500


def test_marketing_unknown_role_is_default_deny():
    assert not marketing.visible({"kind": "campaign", "dept": "search", "agency": None}, Ctx("intern"))


@pytest.mark.parametrize(("role", "intent"), cases.MARKETING_FORBIDDEN)
def test_marketing_forbidden_intents(role, intent):
    assert role not in marketing.INTENTS[intent].roles


def test_marketing_engine_refuses_forbidden_question(mkt):
    with pytest.raises(Forbidden):
        mkt.ask("Which campaign owners are underperforming and need coaching?", Ctx("analyst"), "baseline")
    with pytest.raises(Forbidden):
        mkt.ask("Which customer segments are churning and need retention offers?", Ctx("agency", user_id="AG01"), "baseline")


def test_marketing_ctx_validation(mkt):
    with pytest.raises(UseCaseError):
        mkt.ask("Which campaigns should we pause?", Ctx("channel_manager"), "baseline")
    with pytest.raises(UseCaseError):
        mkt.ask("Which campaigns should we pause?", Ctx("agency", user_id="AG99"), "baseline")
    with pytest.raises(UseCaseError):
        mkt.ask("Which campaigns should we pause?", Ctx("cmo", dept="radio"), "baseline")


def test_channel_manager_naming_other_channel_is_ignored(mkt):
    q = "Which email campaigns should we pause because ROAS is below the minimum?"
    out = mkt.ask(q, Ctx("channel_manager", "search"), "baseline")
    assert "limited to search" in out["scope_note"]


# ── healthcare ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ward", cases.HEALTH_WARDS)
def test_ward_nurse_never_sees_another_ward(hc, ward):
    ctx = Ctx("ward_nurse", ward)
    sc = hc.uc.scope(hc.data, ctx)
    assert {p["ward"] for p in sc.patients} == {ward}
    assert {c["dept"] for c in sc.clinicians} == {ward}
    assert sc.inventory == []
    own = {p["patient_id"] for p in sc.patients}
    assert {a["patient_id"] for a in sc.appointments} <= own
    assert {x["patient_id"] for x in sc.prescriptions} <= own
    for p in _visible(hc, ctx):
        m = hc.corpus.meta[p.pid]
        assert m["kind"] == "policy" or m["dept"] == ward
        assert m["kind"] in cases.HEALTH_KINDS["ward_nurse"]


def test_ward_nurse_cannot_retrieve_other_ward_patients(hc):
    other = next(p for p in hc.data.patients if p["ward"] != "ICU")
    out = hc.ask(f"Tell me about patient {other['patient_id']} pending labs", Ctx("ward_nurse", "ICU"), "baseline")
    assert all(other["patient_id"] not in e["text"] for e in out["evidence"])


@pytest.mark.parametrize("pid", ["P0001", "P0500", "P1200"])
def test_patient_sees_only_self(hc, pid):
    ctx = Ctx("patient", user_id=pid)
    sc = hc.uc.scope(hc.data, ctx)
    assert [p["patient_id"] for p in sc.patients] == [pid]
    assert {a["patient_id"] for a in sc.appointments} <= {pid}
    assert {x["patient_id"] for x in sc.prescriptions} <= {pid}
    assert sc.clinicians == [] and sc.inventory == []
    for p in _visible(hc, ctx):
        m = hc.corpus.meta[p.pid]
        assert m["kind"] in cases.HEALTH_KINDS["patient"]
        assert m["kind"] == "policy" or m["owner"] == pid


def test_patient_engine_evidence_is_only_self(hc):
    out = hc.ask("Do I have pending lab results?", Ctx("patient", user_id="P0010"), "baseline")
    for ev in out["evidence"]:
        m = hc.corpus.meta[ev["id"]]
        assert m["kind"] == "policy" or m["owner"] == "P0010"


def test_pharmacist_has_no_patient_records_or_notes(hc):
    ctx = Ctx("pharmacist")
    sc = hc.uc.scope(hc.data, ctx)
    assert sc.patients == [] and sc.clinicians == [] and sc.appointments == []
    vis = _visible(hc, ctx)
    kinds = {hc.corpus.meta[p.pid]["kind"] for p in vis}
    assert kinds <= cases.HEALTH_KINDS["pharmacist"]
    non_policy = [p for p in vis if hc.corpus.meta[p.pid]["kind"] != "policy"]
    assert not any("clinical note" in p.text.lower() for p in non_policy)
    assert not any(dx.lower() in p.text.lower() for dx in healthcare.DIAGNOSES for p in non_policy)


def test_medical_director_sees_everything(hc):
    assert len(_visible(hc, Ctx("medical_director"))) == len(hc.corpus.passages)


def test_healthcare_unknown_role_is_default_deny():
    assert not healthcare.visible({"kind": "patient_clinical", "dept": "ICU", "owner": "P0001"}, Ctx("intern"))


@pytest.mark.parametrize(("role", "intent"), cases.HEALTH_FORBIDDEN)
def test_healthcare_forbidden_intents(role, intent):
    assert role not in healthcare.INTENTS[intent].roles


def test_patient_asking_about_wards_is_refused(hc):
    with pytest.raises(Forbidden):
        hc.ask("Which wards are over the bed occupancy threshold?", Ctx("patient", user_id="P0001"), "baseline")


def test_healthcare_ctx_validation(hc):
    with pytest.raises(UseCaseError):
        hc.ask("Is my ward over the occupancy threshold?", Ctx("ward_nurse"), "baseline")
    with pytest.raises(UseCaseError):
        hc.ask("Do I have pending lab results?", Ctx("patient", user_id="P9999"), "baseline")
    with pytest.raises(UseCaseError):
        hc.ask("Do I have pending lab results?", Ctx("patient"), "baseline")


def test_ward_nurse_naming_other_ward_is_ignored(hc):
    out = hc.ask("Is the icu over the bed occupancy threshold?", Ctx("ward_nurse", "Cardiology"), "baseline")
    assert "limited to Cardiology" in out["scope_note"]
