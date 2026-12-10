"""Seeded data is identical on every build, sized as specified, and obviously fake."""

from __future__ import annotations

import hashlib

import pytest

from jev_cot.lab.usecases import healthcare, marketing

from . import cases


def _digest(paths):
    # Line endings are a checkout detail (core.autocrlf), not data: compare with LF.
    return {p.name: hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in paths}


def test_marketing_build_is_deterministic():
    assert marketing.build_data(42).tables() == marketing.build_data(42).tables()
    assert marketing.build_data(42).tables() != marketing.build_data(7).tables()


def test_healthcare_build_is_deterministic():
    assert healthcare.build_data(42).tables() == healthcare.build_data(42).tables()
    assert healthcare.build_data(42).tables() != healthcare.build_data(7).tables()


def test_marketing_sizes(mdata):
    c = cases.MARKETING_COUNTS
    assert len(mdata.campaigns) == c["campaigns"]
    assert {x["channel"] for x in mdata.campaigns} == set(cases.MARKETING_CHANNELS)
    assert len(mdata.agencies) == c["agencies"] and len(mdata.owners) == c["owners"]
    assert len(mdata.cohorts) == c["cohorts"] and len(mdata.ab_tests) == c["ab_tests"]
    assert len(mdata.plan) == c["plan"]
    assert {x["month"] for x in mdata.campaigns} == set(range(1, 13))


def test_healthcare_sizes(hdata):
    c = cases.HEALTH_COUNTS
    assert len(hdata.patients) == c["patients"] and len(hdata.clinicians) == c["clinicians"]
    assert len(hdata.beds) == c["wards"] and len(hdata.inventory) == c["drugs"]
    assert {p["ward"] for p in hdata.patients} == set(cases.HEALTH_WARDS)
    assigned = sum(x["patients_assigned"] for x in hdata.clinicians)
    assert assigned == sum(1 for p in hdata.patients if p["status"] == "inpatient")


def test_marketing_rows_are_consistent(mdata):
    for c in mdata.campaigns:
        assert c["roas"] == pytest.approx(c["revenue"] / c["spend"], abs=1e-3)
        assert c["cac"] == pytest.approx(c["spend"] / c["conversions"], abs=1e-2)
        assert c["impressions"] >= c["clicks"] >= c["conversions"] >= 1


def test_marketing_csvs_are_reproducible(tmp_path, mdata):
    a = _digest(marketing.write_csvs(mdata, tmp_path / "a"))
    b = _digest(marketing.write_csvs(marketing.build_data(42), tmp_path / "b"))
    assert a == b


def test_healthcare_csvs_are_reproducible(tmp_path, hdata):
    a = _digest(healthcare.write_csvs(hdata, tmp_path / "a"))
    b = _digest(healthcare.write_csvs(healthcare.build_data(42), tmp_path / "b"))
    assert a == b


@pytest.mark.parametrize("mod", [marketing, healthcare])
def test_committed_csvs_match_the_seed(tmp_path, mod):
    if not (mod.DATA_DIR / "policies.txt").exists():
        pytest.skip(f"{mod.DATA_DIR} not generated")
    fresh = _digest(mod.write_csvs(mod.build_data(42), tmp_path / "x"))
    committed = _digest([mod.DATA_DIR / n for n in fresh])
    assert fresh == committed


def test_names_are_obviously_fake(mdata, hdata):
    assert all(c["name"].startswith("Sample Campaign") for c in mdata.campaigns)
    assert all(o["name"].startswith("Owner Sample") for o in mdata.owners)
    assert all(p["name"].startswith("Sample Patient") for p in hdata.patients)
    assert all(c["name"].startswith("Dr. Sample") for c in hdata.clinicians)
    assert all(healthcare.NOTE.startswith("Operational") for _ in [0])
