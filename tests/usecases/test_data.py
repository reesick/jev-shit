"""The synthetic institution data: size, determinism, realism and obviously-fake identity."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from jev_cot.lab.usecases import institution as inst

from .cases import DEPARTMENTS, EXPECTED_COUNTS


def test_table_sizes(data) -> None:
    for table, n in EXPECTED_COUNTS.items():
        assert len(getattr(data, table)) == n, table


def test_six_departments(data) -> None:
    assert tuple(inst.DEPTS) == DEPARTMENTS
    assert {s["dept"] for s in data.students} == set(DEPARTMENTS)


def test_generation_is_deterministic() -> None:
    a, b = inst.build_data(42), inst.build_data(42)
    assert a.students == b.students and a.faculty == b.faculty and a.results == b.results
    assert inst.build_data(7).students != a.students


def test_names_are_obviously_fake(data) -> None:
    assert all("Sample" in s["name"] for s in data.students)
    assert all("Sample" in f["name"] for f in data.faculty)


def test_ids_unique(data) -> None:
    ids = [s["student_id"] for s in data.students]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize(
    ("field", "lo", "hi"),
    [("attendance_pct", 35, 100), ("cgpa", 3.0, 9.9), ("backlogs", 0, 7), ("fee_due", 0, 60000)],
)
def test_value_ranges(data, field: str, lo: float, hi: float) -> None:
    vals = [s[field] for s in data.students]
    assert lo <= min(vals) and max(vals) <= hi


def test_mentor_is_in_same_department(data) -> None:
    fac = {f["faculty_id"]: f["dept"] for f in data.faculty}
    assert all(fac[s["mentor_id"]] == s["dept"] for s in data.students)


def test_placement_only_for_final_year(data) -> None:
    assert all((s["year"] == 4) == (s["placement_status"] != "NA") for s in data.students)


def test_results_two_semesters_per_student(data) -> None:
    assert len(data.results) == 2 * len(data.students)


def _digest(path: Path) -> str:
    # Line endings are a checkout detail (core.autocrlf), not data: compare with LF.
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def test_csv_export_is_deterministic(data, tmp_path: Path) -> None:
    a = inst.write_csvs(data, tmp_path / "a")
    b = inst.write_csvs(inst.build_data(42), tmp_path / "b")
    assert [_digest(p) for p in a] == [_digest(p) for p in b]
    assert {p.name for p in a} >= {"students.csv", "faculty.csv", "courses.csv", "results.csv", "policies.txt"}


def test_committed_csvs_match_generator(data, tmp_path: Path) -> None:
    committed = inst.DATA_DIR
    if not committed.exists():
        pytest.skip("data/institution has not been exported")
    fresh = {p.name: _digest(p) for p in inst.write_csvs(data, tmp_path)}
    assert {p.name: _digest(p) for p in committed.iterdir() if p.name in fresh} == fresh
