"""
jev_cot.lab.usecases.institution
================================
Use case: a college with 1,000 students, six departments, faculty, admins and directors.

Everything is synthetic and obviously fake ("Sample Student 0042"); no real person is described.
``build_data(42)`` is deterministic, and ``write_csvs`` exports the tables to ``data/institution/``.

Roles and what they may see (enforced in retrieval *and* in the data scope):

========= ==========================================================================
director  everything
admin     fees, scholarships, hostel, faculty workload, department summaries; no grades
professor own department's students (academic fields only, no fees) and courses
student   own two records and the policies
========= ==========================================================================
"""

from __future__ import annotations

import csv
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jev_cot.lab.ask import Passage, toks
from jev_cot.lab.usecases.base import (
    Ctx,
    Decision,
    Intent,
    Question,
    Result,
    UseCase,
    UseCaseError,
    register,
)

ROOT = Path(__file__).resolve().parents[4]
DATA_DIR = ROOT / "data" / "institution"

ROLES = ("director", "admin", "professor", "student")

# code: (name, size, base attendance, base cgpa, course pass base, placement base, faculty offset, faculty n)
DEPTS: dict[str, dict[str, Any]] = {
    "CSE": dict(name="Computer Science & Engineering", n=240, att=79, cgpa=7.3, cpass=86, plc=0.84, load=4, fac=14),
    "ECE": dict(name="Electronics & Communication", n=170, att=77, cgpa=7.0, cpass=82, plc=0.76, load=1, fac=10),
    "EEE": dict(name="Electrical & Electronics", n=130, att=75, cgpa=6.8, cpass=79, plc=0.70, load=0, fac=8),
    "MECH": dict(name="Mechanical Engineering", n=170, att=72, cgpa=6.5, cpass=70, plc=0.58, load=3, fac=10),
    "CIVIL": dict(name="Civil Engineering", n=120, att=74, cgpa=6.6, cpass=74, plc=0.55, load=-1, fac=8),
    "MGMT": dict(name="Management Studies", n=170, att=80, cgpa=7.1, cpass=84, plc=0.72, load=-2, fac=10),
}
N_COURSES = {"CSE": 8, "ECE": 6, "EEE": 5, "MECH": 7, "CIVIL": 6, "MGMT": 8}
DEPT_ALIASES = {
    "cse": "CSE", "computer": "CSE", "ece": "ECE", "electronics": "ECE", "eee": "EEE",
    "electrical": "EEE", "mech": "MECH", "mechanical": "MECH", "civil": "CIVIL",
    "mgmt": "MGMT", "management": "MGMT",
}  # fmt: skip
WORKLOAD_NORM = {"Professor": 14, "Associate Professor": 16, "Assistant Professor": 18}
OVERLOAD_MARGIN = 4
ATTENDANCE_MIN = 75.0
ATTENDANCE_CONDONE_MIN = 65.0
PLACEMENT_TARGET = 0.75
PASS_TARGET = 80.0
LATEST_SEM = "2025-ODD"
PREV_SEM = "2024-EVEN"

POLICIES: dict[str, list[str]] = {
    "Attendance Policy": [
        "Attendance rule: a student needs at least 75 percent attendance in every semester to be "
        "eligible for the end semester examination.",
        "Attendance condonation: students with attendance between 65 and 75 percent may apply for "
        "condonation with a fee and a medical or approved reason. Students below 65 percent attendance "
        "cannot be condoned and are not eligible for the examination.",
        "Attendance warning: the department mentor must issue a written warning and counselling "
        "session to every student below 75 percent attendance before the final month of the semester.",
    ],
    "Scholarship Policy": [
        "Merit scholarship: students with CGPA of 8.5 or above receive a merit scholarship covering "
        "half of the tuition fee. It is reviewed every semester.",
        "Need based scholarship: students whose family income is below 3 lakh rupees per year and "
        "whose CGPA is at least 6.0 qualify for a need based scholarship covering the tuition fee.",
        "Scholarship administration: the accounts office checks eligibility each semester and "
        "awards scholarships to eligible students who are not already receiving one.",
    ],
    "Promotion and Backlog Rules": [
        "Promotion rule: a student with more than 4 backlogs is detained and cannot be promoted to "
        "the next year until the backlogs are cleared.",
        "Backlog support: students with 3 or 4 backlogs are promoted with a backlog clearing plan "
        "and a faculty mentor. Departments must run remedial classes for repeated backlog subjects.",
        "Dropout early warning: students with low attendance, low CGPA, many backlogs and overdue "
        "fees are at high risk of dropping out and need a counselling plan and a faculty mentor.",
    ],
    "Fee Policy": [
        "Fee policy: tuition fee dues unpaid for more than 30 days attract a late fine and a "
        "written reminder from the accounts office.",
        "Hall ticket rule: students with fee dues overdue by more than 90 days are not issued the "
        "examination hall ticket until the dues are cleared or an installment plan is approved.",
        "Installment plan: students from families with income below 3 lakh rupees may apply for an "
        "installment plan for outstanding fees.",
    ],
    "Faculty Workload Norms": [
        "Workload norms: a Professor carries up to 14 hours per week, an Associate Professor 16 "
        "hours and an Assistant Professor 18 hours of teaching and academic duties.",
        "Overload rule: workload more than 4 hours above the norm is overload. The director must "
        "redistribute courses or hire adjunct faculty. Faculty below the norm by more than 4 hours "
        "can take additional courses.",
        "Faculty feedback: faculty with student feedback score below 3.5 out of 5 are enrolled in a "
        "teaching quality workshop and a peer review.",
    ],
    "Placement and Outcomes": [
        "Placement target: every department should place at least 75 percent of its final year "
        "students. Departments below target must run extra placement training for unplaced students.",
        "Pass rate target: every department should have at least 80 percent of students pass the "
        "semester. Departments below target run remedial classes and review the exam performance.",
        "Course intervention: courses with a pass rate below 65 percent need remedial classes and a "
        "review of the teaching plan by the head of department.",
        "Recognition: students with CGPA of 9.0 or above are recognised with a merit certificate and "
        "offered research assistantships.",
    ],
}


# ── data ─────────────────────────────────────────────────────────────────────
@dataclass
class InstitutionData:
    students: list[dict[str, Any]] = field(default_factory=list)
    faculty: list[dict[str, Any]] = field(default_factory=list)
    admins: list[dict[str, Any]] = field(default_factory=list)
    directors: list[dict[str, Any]] = field(default_factory=list)
    courses: list[dict[str, Any]] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)

    def tables(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "students": self.students,
            "faculty": self.faculty,
            "admins": self.admins,
            "directors": self.directors,
            "courses": self.courses,
            "results": self.results,
        }


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def build_data(seed: int = 42) -> InstitutionData:
    r = random.Random(seed)
    d = InstitutionData()
    designations = ["Professor", "Associate Professor", "Assistant Professor"]
    fac_by_dept: dict[str, list[str]] = defaultdict(list)
    fid = 0
    for code, spec in DEPTS.items():
        for _ in range(spec["fac"]):
            fid += 1
            des = r.choices(designations, weights=[0.2, 0.3, 0.5])[0]
            hours = _clip(r.gauss(WORKLOAD_NORM[des] + spec["load"], 2.2), 6, 30)
            pubs = int(_clip(r.gauss({"Professor": 18, "Associate Professor": 9, "Assistant Professor": 3}[des], 4), 0, 40))
            d.faculty.append(
                {
                    "faculty_id": f"F{fid:03d}",
                    "name": f"Prof. Sample F{fid:03d}",
                    "dept": code,
                    "designation": des,
                    "workload_hours": round(hours, 1),
                    "courses_count": r.randint(1, 4),
                    "publications": pubs,
                    "feedback_score": round(_clip(r.gauss(4.0, 0.55), 2.4, 5.0), 2),
                    "years_experience": r.randint(1, 30),
                }
            )
            fac_by_dept[code].append(f"F{fid:03d}")
    sid = 0
    for code, spec in DEPTS.items():
        for _ in range(spec["n"]):
            sid += 1
            year = r.randint(1, 4)
            att = _clip(r.gauss(spec["att"], 11), 35, 100)
            cgpa = _clip(r.gauss(spec["cgpa"] + 0.025 * (att - 75), 1.0), 3.0, 9.9)
            if cgpa < 5.5:
                backlogs = r.choice([2, 3, 4, 5, 5, 6, 7])
            elif cgpa < 6.5:
                backlogs = r.choice([0, 1, 1, 2, 3])
            else:
                backlogs = r.choices([0, 1], weights=[0.85, 0.15])[0]
            if year == 1:
                backlogs = min(backlogs, 2)
            income = round(_clip(r.lognormvariate(1.2, 0.6), 0.8, 25.0), 1)
            if cgpa >= 8.5 and r.random() < 0.75:
                sch = "merit"
            elif income < 3 and cgpa >= 6.0 and r.random() < 0.6:
                sch = "need"
            elif r.random() < 0.03:
                sch = "sports"
            else:
                sch = "none"
            due, days = 0, 0
            if r.random() < 0.28:
                due = r.choice([8000, 15000, 22500, 45000, 60000])
                days = r.randint(5, 140)
            plc = "NA"
            if year == 4:
                p = spec["plc"] + (0.1 if cgpa >= 7 else -0.3 if cgpa < 6 else 0.0)
                x = r.random()
                plc = "placed" if x < p else "higher_studies" if x < p + 0.08 else "unplaced"
            d.students.append(
                {
                    "student_id": f"S{sid:04d}",
                    "name": f"Sample Student {sid:04d}",
                    "dept": code,
                    "year": year,
                    "attendance_pct": round(att, 1),
                    "cgpa": round(cgpa, 2),
                    "prev_sem_cgpa": round(_clip(cgpa + r.gauss(0, 0.4), 3.0, 9.9), 2),
                    "backlogs": backlogs,
                    "fee_due": due,
                    "fee_due_days": days,
                    "scholarship": sch,
                    "family_income_lakh": income,
                    "hostel": int(r.random() < 0.4),
                    "placement_status": plc,
                    "mentor_id": r.choice(fac_by_dept[code]),
                    "counselling_sessions": r.choice([0, 0, 0, 1, 2]) + (1 if cgpa < 6 else 0),
                }
            )
    stu_by_dept: dict[str, int] = defaultdict(int)
    for s in d.students:
        stu_by_dept[s["dept"]] += 1
    cid = 0
    for code, n in N_COURSES.items():
        for i in range(n):
            cid += 1
            d.courses.append(
                {
                    "course_id": f"C{cid:03d}",
                    "code": f"{code}{101 + i}",
                    "title": f"Sample Course {code} {i + 1}",
                    "dept": code,
                    "credits": r.choice([3, 3, 4]),
                    "faculty_id": r.choice(fac_by_dept[code]),
                    "enrolled": int(stu_by_dept[code] * r.uniform(0.18, 0.4)),
                    "pass_rate": round(_clip(r.gauss(DEPTS[code]["cpass"], 10), 35, 98), 1),
                }
            )
    for s in d.students:
        failed_now = 0
        if s["backlogs"] > 0 and r.random() < 0.6:
            failed_now = r.randint(1, min(s["backlogs"], 4))
        failed_prev = r.choices([0, 1, 2], weights=[0.8, 0.15, 0.05])[0]
        for sem, sgpa, failed in (
            (PREV_SEM, _clip(s["prev_sem_cgpa"] + r.gauss(0, 0.5), 2.0, 10.0), failed_prev),
            (LATEST_SEM, _clip(s["cgpa"] + r.gauss(0, 0.5), 2.0, 10.0), failed_now),
        ):
            d.results.append(
                {
                    "student_id": s["student_id"],
                    "dept": s["dept"],
                    "semester": sem,
                    "sgpa": round(sgpa, 2),
                    "subjects_failed": failed,
                    "result": "pass" if failed == 0 else "fail",
                }
            )
    offices = ["Accounts"] * 4 + ["Exams"] * 3 + ["Hostel"] * 2 + ["Admissions"] * 2 + ["Placement"] * 2 + ["Registrar"] * 2
    for i, office in enumerate(offices, 1):
        d.admins.append({"admin_id": f"A{i:03d}", "name": f"Admin Sample A{i:03d}", "office": office})
    for i, portfolio in enumerate(["Academics", "Administration", "Research"], 1):
        d.directors.append({"director_id": f"D{i:03d}", "name": f"Director Sample D{i:03d}", "portfolio": portfolio})
    return d


def write_csvs(data: InstitutionData, out: Path = DATA_DIR) -> list[Path]:
    """Export every table to ``out`` (deterministic: same seed, same bytes)."""
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, rows in data.tables().items():
        p = out / f"{name}.csv"
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        paths.append(p)
    pol = out / "policies.txt"
    pol.write_text(
        "\n\n".join(f"# {doc}\n" + "\n".join(f"- {t}" for t in texts) for doc, texts in POLICIES.items()) + "\n",
        encoding="utf-8",
    )
    paths.append(pol)
    return paths


# ── access control: scopes and visibility ────────────────────────────────────
ADMIN_STUDENT_COLS = (
    "student_id", "name", "dept", "year", "cgpa", "fee_due", "fee_due_days",
    "scholarship", "family_income_lakh", "hostel", "placement_status",
)  # fmt: skip
PROFESSOR_STUDENT_COLS = (
    "student_id", "name", "dept", "year", "attendance_pct", "cgpa", "prev_sem_cgpa",
    "backlogs", "placement_status", "mentor_id", "counselling_sessions",
)  # fmt: skip
ADMIN_FACULTY_COLS = ("faculty_id", "name", "dept", "designation", "workload_hours", "courses_count")


@dataclass
class Scope:
    """Role-scoped view of the data. Intents only ever receive this, never the raw tables."""

    students: list[dict[str, Any]]
    faculty: list[dict[str, Any]]
    courses: list[dict[str, Any]]
    results: list[dict[str, Any]]
    depts: list[str]
    ctx: Ctx


def _project(rows: list[dict[str, Any]], cols: tuple[str, ...]) -> list[dict[str, Any]]:
    return [{c: r[c] for c in cols} for r in rows]


def scope(data: InstitutionData, ctx: Ctx) -> Scope:
    """Role-scoped view. Fails closed: an unknown role raises instead of falling through."""
    if ctx.role not in ROLES:
        raise UseCaseError(f"unknown role {ctx.role!r}; use one of {', '.join(ROLES)}")
    dept = ctx.dept
    st, fa, co, re = data.students, data.faculty, data.courses, data.results
    if ctx.role == "student":
        st = [s for s in st if s["student_id"] == ctx.user_id]
        co, fa = [], []
        re = [x for x in re if x["student_id"] == ctx.user_id]
    elif ctx.role == "professor":
        st = _project([s for s in st if s["dept"] == dept], PROFESSOR_STUDENT_COLS)
        co = [c for c in co if c["dept"] == dept]
        fa = []
        re = [x for x in re if x["dept"] == dept]
    elif ctx.role == "admin":
        if dept:
            st, fa = [s for s in st if s["dept"] == dept], [f for f in fa if f["dept"] == dept]
        st = _project(st, ADMIN_STUDENT_COLS)
        fa = _project(fa, ADMIN_FACULTY_COLS)
        co, re = [], []
    elif ctx.role == "director":  # sees everything, optionally narrowed to one department
        if dept:
            st, fa = [s for s in st if s["dept"] == dept], [f for f in fa if f["dept"] == dept]
            co, re = [c for c in co if c["dept"] == dept], [x for x in re if x["dept"] == dept]
    depts = sorted({s["dept"] for s in st} | {f["dept"] for f in fa} | {c["dept"] for c in co})
    return Scope(st, fa, co, re, depts, ctx)


def dept_views(sc: Scope) -> dict[str, Scope]:
    out = {}
    for code in sc.depts:
        out[code] = Scope(
            [s for s in sc.students if s["dept"] == code],
            [f for f in sc.faculty if f["dept"] == code],
            [c for c in sc.courses if c["dept"] == code],
            [x for x in sc.results if x["dept"] == code],
            [code],
            sc.ctx,
        )
    return out


def visible(meta: dict[str, Any], ctx: Ctx) -> bool:
    """May ``ctx`` see a passage with this metadata? Enforced before any scoring happens."""
    kind, dept, owner = meta["kind"], meta.get("dept"), meta.get("owner")
    if kind == "policy":
        return True
    role = ctx.role
    if role == "director":
        return ctx.dept is None or dept in (None, ctx.dept)
    if role == "admin":
        ok = kind in ("student_admin", "faculty_admin", "dept_summary", "dept_fees")
        return ok and (ctx.dept is None or dept == ctx.dept)
    if role == "professor":
        ok = kind in ("student_academic", "course", "dept_summary")
        return ok and dept == ctx.dept
    if role == "student":
        return kind in ("student_academic", "student_admin") and owner == ctx.user_id
    return False


# ── passages (the RAG corpus) ────────────────────────────────────────────────
def _pass_rate(results: list[dict[str, Any]], dept: str) -> float:
    rows = [x for x in results if x["dept"] == dept and x["semester"] == LATEST_SEM]
    return 100.0 * sum(1 for x in rows if x["result"] == "pass") / max(len(rows), 1)


def _placement_rate(students: list[dict[str, Any]]) -> float | None:
    fy = [s for s in students if s["year"] == 4 and s["placement_status"] != "higher_studies"]
    if not fy:
        return None
    return 100.0 * sum(1 for s in fy if s["placement_status"] == "placed") / len(fy)


def passages(data: InstitutionData) -> tuple[list[Passage], dict[str, dict[str, Any]]]:
    ps: list[Passage] = []
    meta: dict[str, dict[str, Any]] = {}

    def add(pid: str, kind: str, doc: str, text: str, dept: str | None = None, owner: str | None = None) -> None:
        ps.append(Passage(pid, kind, doc, text, toks(f"{doc} {text}")))
        meta[pid] = {"kind": kind, "dept": dept, "owner": owner}

    for doc, texts in POLICIES.items():
        for j, t in enumerate(texts):
            add(f"policy-{doc.split()[0].lower()}-{j}", "policy", doc, t)
    for code, spec in DEPTS.items():
        studs = [s for s in data.students if s["dept"] == code]
        n = len(studs)
        low = sum(1 for s in studs if s["attendance_pct"] < ATTENDANCE_MIN)
        plc = _placement_rate(studs)
        add(
            f"dept-{code}",
            "dept_summary",
            f"{code} department summary",
            f"{spec['name']} ({code}) has {n} students. Average attendance "
            f"{sum(s['attendance_pct'] for s in studs) / n:.1f} percent, average CGPA "
            f"{sum(s['cgpa'] for s in studs) / n:.2f}, pass rate {_pass_rate(data.results, code):.1f} percent, "
            f"{low} students below 75 percent attendance"
            + (f", final year placement rate {plc:.1f} percent." if plc is not None else "."),
            dept=code,
        )
        due = sum(s["fee_due"] for s in studs)
        add(
            f"fees-{code}",
            "dept_fees",
            f"{code} fee summary",
            f"{code} outstanding fee dues total {due:,} rupees across "
            f"{sum(1 for s in studs if s['fee_due'] > 0)} students, scholarship holders "
            f"{sum(1 for s in studs if s['scholarship'] != 'none')}.",
            dept=code,
        )
    for s in data.students:
        sid, code = s["student_id"], s["dept"]
        add(
            f"stu-{sid}-acad",
            "student_academic",
            f"Academic record {sid}",
            f"Student {sid} {s['name']} of {code} year {s['year']}: attendance {s['attendance_pct']} percent, "
            f"CGPA {s['cgpa']}, backlogs {s['backlogs']}, counselling sessions {s['counselling_sessions']}, "
            f"mentor {s['mentor_id']}, placement {s['placement_status']}.",
            dept=code,
            owner=sid,
        )
        add(
            f"stu-{sid}-admin",
            "student_admin",
            f"Fee and scholarship record {sid}",
            f"Student {sid} of {code}: fee due {s['fee_due']} rupees overdue {s['fee_due_days']} days, "
            f"scholarship {s['scholarship']}, family income {s['family_income_lakh']} lakh, "
            f"hostel {'yes' if s['hostel'] else 'no'}, CGPA {s['cgpa']}, placement {s['placement_status']}.",
            dept=code,
            owner=sid,
        )
    for f in data.faculty:
        add(
            f"fac-{f['faculty_id']}",
            "faculty_admin",
            f"Faculty workload {f['faculty_id']}",
            f"{f['designation']} {f['faculty_id']} of {f['dept']}: workload {f['workload_hours']} hours per week "
            f"across {f['courses_count']} courses.",
            dept=f["dept"],
        )
    for c in data.courses:
        add(
            f"course-{c['course_id']}",
            "course",
            f"Course {c['code']}",
            f"Course {c['code']} of {c['dept']} taught by {c['faculty_id']}: {c['enrolled']} students enrolled, "
            f"pass rate {c['pass_rate']} percent.",
            dept=c["dept"],
        )
    return ps, meta


# ── intents: deterministic computations ──────────────────────────────────────
def _ids(rows: list[dict[str, Any]], key: str = "student_id", n: int = 8) -> list[str]:
    return [r[key] for r in rows[:n]]


def _by_dept(rows: list[dict[str, Any]]) -> str:
    c: dict[str, int] = defaultdict(int)
    for r in rows:
        c[r["dept"]] += 1
    top = sorted(c.items(), key=lambda kv: -kv[1])[:3]
    return ", ".join(f"{k} {v}" for k, v in top)


def _attendance(sc: Scope, ctx: Ctx) -> Result:
    low = sorted((s for s in sc.students if s["attendance_pct"] < ATTENDANCE_MIN), key=lambda s: s["attendance_pct"])
    cond = [s for s in low if s["attendance_pct"] >= ATTENDANCE_CONDONE_MIN]
    barred = [s for s in low if s["attendance_pct"] < ATTENDANCE_CONDONE_MIN]
    ds = []
    if cond:
        ds.append(Decision("Issue a written attendance warning and schedule counselling", f"{len(cond)} students with 65-75% attendance", len(cond), "Class mentors and HoD", "High", f"Condonation is possible. Most affected: {_by_dept(cond)}.", _ids(cond)))
    if barred:
        ds.append(Decision("Escalate: not eligible for the exam even with condonation", f"{len(barred)} students below 65% attendance", len(barred), "HoD and Exams office", "Critical", f"Most affected: {_by_dept(barred)}.", _ids(barred)))
    return Result(f"{len(low)} of {len(sc.students)} students are below 75% attendance.", ds, float(len(low)), "students below 75% attendance", {"below_75": len(low), "below_65": len(barred), "students": len(sc.students)})


def _risk_score(s: dict[str, Any]) -> float:
    score = 0.0
    score += 0.35 if s["attendance_pct"] < 70 else 0.0
    score += 0.25 if s["cgpa"] < 5.5 else 0.0
    score += 0.20 if s["backlogs"] >= 3 else 0.0
    score += 0.10 if s.get("fee_due_days", 0) > 60 else 0.0
    score += 0.10 if s["cgpa"] < s["prev_sem_cgpa"] - 0.5 else 0.0
    return round(score, 2)


def _dropout(sc: Scope, ctx: Ctx) -> Result:
    scored = sorted(((s, _risk_score(s)) for s in sc.students), key=lambda x: -x[1])
    high = [s for s, v in scored if v >= 0.6]
    med = [s for s, v in scored if 0.4 <= v < 0.6]
    ds = []
    if high:
        ds.append(Decision("Assign a faculty mentor and start weekly counselling", f"{len(high)} high-risk students", len(high), "HoD and class mentors", "Critical", f"Risk score 0.6 or more. Most affected: {_by_dept(high)}.", _ids(high)))
    if med:
        ds.append(Decision("Schedule an early-warning check-in", f"{len(med)} medium-risk students", len(med), "Class mentors", "Medium", "Risk score 0.4 to 0.6.", _ids(med)))
    return Result(f"{len(high)} students are at high risk of dropping out and {len(med)} at medium risk.", ds, float(len(high)), "high-risk students", {"high": len(high), "medium": len(med)})


def _fee_defaulters(sc: Scope, ctx: Ctx) -> Result:
    over = [s for s in sc.students if s["fee_due"] > 0 and s["fee_due_days"] > 30]
    blocked = sorted((s for s in over if s["fee_due_days"] > 90), key=lambda s: -s["fee_due_days"])
    remind = [s for s in over if s["fee_due_days"] <= 90]
    amount = sum(s["fee_due"] for s in over)
    ds = []
    if blocked:
        ds.append(Decision("Withhold the hall ticket until dues are cleared or an installment plan is approved", f"{len(blocked)} students overdue more than 90 days", len(blocked), "Accounts office and Exams office", "Critical", f"Outstanding {sum(s['fee_due'] for s in blocked):,} rupees.", _ids(blocked)))
    if remind:
        ds.append(Decision("Send a written reminder and apply the late fine", f"{len(remind)} students overdue 31-90 days", len(remind), "Accounts office", "High", f"Outstanding {sum(s['fee_due'] for s in remind):,} rupees.", _ids(remind)))
    return Result(f"{len(over)} students have fees overdue by more than 30 days, {amount:,} rupees in total.", ds, float(len(over)), "students overdue more than 30 days", {"overdue": len(over), "amount": amount, "blocked": len(blocked)})


def _fee_collection(sc: Scope, ctx: Ctx) -> Result:
    due = defaultdict(int)
    for s in sc.students:
        due[s["dept"]] += s["fee_due"]
    total = sum(due.values())
    top = sorted(due.items(), key=lambda kv: -kv[1])[:3]
    poor = [s for s in sc.students if s["fee_due"] > 0 and s["family_income_lakh"] < 3]
    ds = []
    if top and total:
        ds.append(Decision("Run a targeted fee collection drive", ", ".join(f"{k} ({v:,} rupees)" for k, v in top), sum(1 for s in sc.students if s["fee_due"] > 0 and s["dept"] in {k for k, _ in top}), "Accounts office", "High", f"Departments with the largest outstanding dues. Total {total:,} rupees.", []))
    if poor:
        ds.append(Decision("Offer an installment plan", f"{len(poor)} students with income below 3 lakh and fees due", len(poor), "Accounts office", "Medium", "Per the installment plan rule.", _ids(poor)))
    return Result(f"{total:,} rupees of fees are outstanding.", ds, round(total / 100000, 2), "outstanding fees (lakh rupees)", {"outstanding": total})


def _scholarship(sc: Scope, ctx: Ctx) -> Result:
    merit = [s for s in sc.students if s["cgpa"] >= 8.5 and s["scholarship"] != "merit"]
    need = [s for s in sc.students if s["family_income_lakh"] < 3 and s["cgpa"] >= 6.0 and s["scholarship"] == "none"]
    need = [s for s in need if s not in merit]
    ds = []
    if merit:
        ds.append(Decision("Award the merit scholarship", f"{len(merit)} students with CGPA 8.5 or above", len(merit), "Accounts office", "High", f"Not yet receiving a merit scholarship. Most affected: {_by_dept(merit)}.", _ids(merit)))
    if need:
        ds.append(Decision("Award the need based scholarship", f"{len(need)} students with income below 3 lakh and CGPA 6.0+", len(need), "Accounts office", "High", f"Currently receiving no scholarship. Most affected: {_by_dept(need)}.", _ids(need)))
    return Result(f"{len(merit) + len(need)} students qualify for a scholarship they do not receive.", ds, float(len(merit) + len(need)), "eligible students not receiving", {"merit": len(merit), "need": len(need)})


def _pass_rates(sc: Scope, ctx: Ctx) -> Result:
    rates = {d: _pass_rate(sc.results, d) for d in sc.depts}
    below = sorted(((d, v) for d, v in rates.items() if v < PASS_TARGET), key=lambda kv: kv[1])
    ds = [
        Decision(f"Launch remedial classes in {d}", f"{d} pass rate {v:.1f}% against the 80% target", sum(1 for x in sc.results if x["dept"] == d and x["semester"] == LATEST_SEM and x["result"] == "fail"), f"HoD {d}", "High" if v >= 70 else "Critical", "Students who failed in the latest semester.", [x["student_id"] for x in sc.results if x["dept"] == d and x["semester"] == LATEST_SEM and x["result"] == "fail"][:8])
        for d, v in below
    ]
    low = min(rates.values()) if rates else 0.0
    worst = min(rates, key=lambda k: rates[k]) if rates else "none"
    return Result(f"Lowest pass rate: {worst} at {low:.1f}% ({len(below)} department(s) below the 80% target).", ds, round(low, 2), "pass rate %", {"rates": {k: round(v, 1) for k, v in rates.items()}})


def _faculty_workload(sc: Scope, ctx: Ctx) -> Result:
    over = sorted((f for f in sc.faculty if f["workload_hours"] > WORKLOAD_NORM[f["designation"]] + OVERLOAD_MARGIN), key=lambda f: -f["workload_hours"])
    under = [f for f in sc.faculty if f["workload_hours"] < WORKLOAD_NORM[f["designation"]] - OVERLOAD_MARGIN]
    ds = []
    if over:
        ds.append(Decision("Redistribute courses or hire adjunct faculty", f"{len(over)} faculty more than 4 hours above their norm", len(over), "Director (Academics) and HoDs", "High", f"Most affected: {_by_dept(over)}.", _ids(over, "faculty_id")))
    if under:
        ds.append(Decision("Assign additional courses", f"{len(under)} faculty more than 4 hours below their norm", len(under), "HoDs", "Low", f"Could absorb load. {_by_dept(under)}.", _ids(under, "faculty_id")))
    return Result(f"{len(over)} faculty are overloaded and {len(under)} are underloaded.", ds, float(len(over)), "overloaded faculty", {"overloaded": len(over), "underloaded": len(under)})


def _faculty_feedback(sc: Scope, ctx: Ctx) -> Result:
    low = sorted((f for f in sc.faculty if f["feedback_score"] < 3.5), key=lambda f: f["feedback_score"])
    ds = []
    if low:
        ds.append(Decision("Enrol in the teaching quality workshop and a peer review", f"{len(low)} faculty with feedback below 3.5", len(low), "Director (Academics) and HoDs", "Medium", f"Most affected: {_by_dept(low)}.", _ids(low, "faculty_id")))
    return Result(f"{len(low)} faculty have student feedback below 3.5 out of 5.", ds, float(len(low)), "faculty below 3.5 feedback", {"low_feedback": len(low)})


def _placement(sc: Scope, ctx: Ctx) -> Result:
    rate = _placement_rate(sc.students)
    unplaced = [s for s in sc.students if s["year"] == 4 and s["placement_status"] == "unplaced"]
    per = {d: _placement_rate([s for s in sc.students if s["dept"] == d]) for d in sc.depts}
    below = sorted(((d, v) for d, v in per.items() if v is not None and v < PLACEMENT_TARGET * 100), key=lambda kv: kv[1])
    ds = []
    for d, v in below:
        u = [s for s in unplaced if s["dept"] == d]
        ds.append(Decision(f"Run extra placement training in {d}", f"{d} placement rate {v:.1f}% against the 75% target", len(u), f"Placement office and HoD {d}", "High", "Unplaced final year students.", _ids(u)))
    r = rate if rate is not None else 0.0
    return Result(f"Final year placement rate is {r:.1f}%; {len(below)} department(s) are below the 75% target.", ds, round(r, 2), "placement rate %", {"rate": round(r, 1), "unplaced": len(unplaced)})


def _backlogs(sc: Scope, ctx: Ctx) -> Result:
    det = sorted((s for s in sc.students if s["backlogs"] > 4), key=lambda s: -s["backlogs"])
    plan = [s for s in sc.students if 3 <= s["backlogs"] <= 4]
    ds = []
    if det:
        ds.append(Decision("Detain until backlogs are cleared", f"{len(det)} students with more than 4 backlogs", len(det), "HoD and Exams office", "Critical", f"Most affected: {_by_dept(det)}.", _ids(det)))
    if plan:
        ds.append(Decision("Promote with a backlog clearing plan and a mentor", f"{len(plan)} students with 3-4 backlogs", len(plan), "Class mentors", "High", f"Most affected: {_by_dept(plan)}.", _ids(plan)))
    return Result(f"{len(det)} students would be detained and {len(plan)} need a clearing plan.", ds, float(len(det)), "students with more than 4 backlogs", {"detained": len(det), "plan": len(plan)})


def _courses(sc: Scope, ctx: Ctx) -> Result:
    low = sorted((c for c in sc.courses if c["pass_rate"] < 65), key=lambda c: c["pass_rate"])
    ds = []
    if low:
        ds.append(Decision("Run remedial classes and review the teaching plan", f"{len(low)} courses with pass rate below 65%", len(low), "HoD and course faculty", "High", f"Lowest: {low[0]['code']} at {low[0]['pass_rate']}%. Most affected: {_by_dept(low)}.", _ids(low, "code")))
    return Result(f"{len(low)} courses have a pass rate below 65%.", ds, float(len(low)), "courses below 65% pass rate", {"courses": len(low)})


def _top(sc: Scope, ctx: Ctx) -> Result:
    top = sorted((s for s in sc.students if s["cgpa"] >= 9.0), key=lambda s: -s["cgpa"])
    ds = []
    if top:
        ds.append(Decision("Issue a merit certificate and offer research assistantships", f"{len(top)} students with CGPA 9.0 or above", len(top), "HoD and Director (Research)", "Low", f"Most affected: {_by_dept(top)}.", _ids(top)))
    return Result(f"{len(top)} students have a CGPA of 9.0 or above.", ds, float(len(top)), "students with CGPA 9.0+", {"top": len(top)})


def _own(sc: Scope, ctx: Ctx) -> Result:
    if not sc.students:
        raise UseCaseError("No student record for this user id.")
    s = sc.students[0]
    sid = s["student_id"]
    ds: list[Decision] = []
    a = s["attendance_pct"]
    if a < ATTENDANCE_CONDONE_MIN:
        ds.append(Decision("You are not eligible for the exam; meet your HoD now", f"Attendance {a}% (below 65%)", 1, "You and your HoD", "Critical", "Below 65% cannot be condoned.", [sid]))
    elif a < ATTENDANCE_MIN:
        ds.append(Decision("Apply for attendance condonation and attend every class", f"Attendance {a}% (needs 75%)", 1, "You and your mentor", "High", f"You are {ATTENDANCE_MIN - a:.1f} points short.", [sid]))
    if s["backlogs"] > 4:
        ds.append(Decision("You will be detained until backlogs are cleared", f"{s['backlogs']} backlogs", 1, "You and your HoD", "Critical", "More than 4 backlogs.", [sid]))
    elif s["backlogs"] >= 3:
        ds.append(Decision("Agree a backlog clearing plan with your mentor", f"{s['backlogs']} backlogs", 1, "You and your mentor", "High", "", [sid]))
    if s["fee_due"] > 0:
        ds.append(Decision("Clear the fee due or ask for an installment plan", f"{s['fee_due']:,} rupees overdue {s['fee_due_days']} days", 1, "You and the accounts office", "High" if s["fee_due_days"] > 30 else "Medium", "Dues over 90 days block the hall ticket." if s["fee_due_days"] > 90 else "", [sid]))
    if s["cgpa"] >= 8.5 and s["scholarship"] != "merit":
        ds.append(Decision("Apply for the merit scholarship", f"CGPA {s['cgpa']}", 1, "You and the accounts office", "Medium", "", [sid]))
    elif s["family_income_lakh"] < 3 and s["cgpa"] >= 6.0 and s["scholarship"] == "none":
        ds.append(Decision("Apply for the need based scholarship", f"Income {s['family_income_lakh']} lakh, CGPA {s['cgpa']}", 1, "You and the accounts office", "Medium", "", [sid]))
    if not ds:
        ds.append(Decision("No action needed right now", "Attendance, backlogs and fees are in good standing", 1, "You", "Low", "", [sid]))
    return Result(f"{sid}: attendance {a}%, CGPA {s['cgpa']}, backlogs {s['backlogs']}, fee due {s['fee_due']:,} rupees.", ds, float(len(ds)), "action items", {"student": sid})


INTENTS: dict[str, Intent] = {
    i.id: i
    for i in [
        Intent("attendance_risk", "Attendance shortage", "Students below the 75% attendance rule", ("director", "professor"), ("attendance", "below 75", "barred", "shortage", "attendance shortage", "attendance warning", "75 attendance", "short attendance"), 1.4, 2, _attendance),
        Intent("dropout_risk", "Dropout risk", "Students likely to drop out and who should mentor them", ("director", "professor"), ("dropping out", "drop out", "dropout", "dropout risk", "at risk students", "risk of dropping", "early warning"), 2.4, 3, _dropout),
        Intent("fee_defaulters", "Fee defaulters", "Students with overdue fees and what accounts should do", ("admin", "director"), ("fee defaulters", "defaulters", "overdue fees", "fee overdue", "unpaid fees", "fees overdue", "hall ticket", "fee due"), 1.5, 2, _fee_defaulters),
        Intent("fee_collection", "Outstanding fees by department", "How much fee is outstanding, where", ("admin", "director"), ("outstanding fee", "fee collection", "how much fee", "fees outstanding", "fee dues department", "collection drive", "fee outstanding"), 1.8, 2, _fee_collection),
        Intent("scholarship", "Scholarship eligibility", "Students who qualify for a scholarship but do not get one", ("admin", "director"), ("scholarship", "qualify scholarship", "scholarship eligibility", "eligible scholarship", "merit scholarship", "need scholarship"), 1.8, 2, _scholarship),
        Intent("pass_rate", "Department pass rates", "Which departments miss the pass rate target", ("director", "professor"), ("pass rate", "lowest pass rate", "remedial", "failing", "results", "department pass"), 2.2, 2, _pass_rates),
        Intent("faculty_workload", "Faculty workload", "Overloaded or underloaded faculty against the norms", ("director", "admin"), ("overloaded faculty", "faculty overloaded", "workload", "faculty workload", "overload", "rebalance workload", "teaching load"), 2.0, 2, _faculty_workload),
        Intent("faculty_feedback", "Faculty feedback", "Faculty with low student feedback who need support", ("director",), ("faculty feedback", "low feedback", "student feedback", "feedback score", "teaching quality", "faculty support"), 1.5, 2, _faculty_feedback),
        Intent("placement", "Placement gap", "Departments below the placement target", ("director", "admin", "professor"), ("placement", "placement target", "placed", "unplaced", "placement rate", "placement training"), 2.0, 2, _placement),
        Intent("backlogs", "Backlogs and detention", "Students who will be detained or need a clearing plan", ("director", "professor"), ("backlogs", "backlog", "detained", "detention", "promoted", "not promoted", "promotion"), 1.6, 2, _backlogs),
        Intent("course_intervention", "Courses needing intervention", "Courses with low pass rates", ("director", "professor"), ("courses", "course intervention", "course pass rate", "low pass courses", "intervention", "courses need"), 1.6, 2, _courses),
        Intent("top_performers", "Top performers", "Students to recognise for outstanding CGPA", ("director", "professor"), ("top performers", "top students", "recognise", "recognize", "best students", "highest cgpa", "merit certificate", "toppers"), 1.2, 1, _top),
        Intent("own_standing", "My standing", "A student's own attendance, backlogs, fees and scholarship status", ("student",), ("my standing", "my record", "am eligible"), 1.8, 2, _own),
    ]
}


# ── questions, overview, validation ──────────────────────────────────────────
def questions(data: InstitutionData) -> list[Question]:
    def pick(pred: Any, dept: str | None = None) -> str:
        for s in data.students:
            if (dept is None or s["dept"] == dept) and pred(s):
                return s["student_id"]
        return data.students[0]["student_id"]

    low_att = pick(lambda s: s["attendance_pct"] < 70 and s["backlogs"] < 3)
    fee = pick(lambda s: s["fee_due"] > 0 and s["fee_due_days"] > 60 and s["cgpa"] >= 8.0)
    back = pick(lambda s: s["backlogs"] >= 3 and s["fee_due"] == 0)
    return [
        Question("dir-dropout", "director", "Which students are at risk of dropping out, and what should we do about them?", "dropout_risk", variants=("Who might drop out this year and who should mentor them?", "Show me the dropout risk students")),
        Question("dir-passrate", "director", "Which department has the lowest pass rate and where should we run remedial classes?", "pass_rate", needs_branch=True, variants=("Compare department pass rates and tell me where remedial classes are needed", "Which departments are failing the pass rate target?")),
        Question("dir-workload", "director", "Are any faculty overloaded beyond the workload norms, and how should we rebalance?", "faculty_workload", variants=("Which faculty have too much teaching load?", "Who is overloaded this semester?")),
        Question("dir-placement", "director", "Which departments are below the placement target?", "placement", needs_branch=True, variants=("Compare placement rates across departments", "Where do we need extra placement training?")),
        Question("dir-courses", "director", "Which courses need an intervention because of low pass rates?", "course_intervention", variants=("List the courses where too many students fail", "Which subjects need remedial support?")),
        Question("dir-feedback", "director", "Which faculty have low student feedback and need support?", "faculty_feedback", variants=("Who has poor teaching feedback scores?", "Which faculty need a teaching quality workshop?")),
        Question("adm-defaulters", "admin", "Who are the fee defaulters and what action should the accounts office take?", "fee_defaulters", variants=("Which students have overdue fees?", "Who should be blocked from the hall ticket for unpaid fees?")),
        Question("adm-collection", "admin", "How much fee is outstanding in each department?", "fee_collection", needs_branch=True, variants=("Where should we run a fee collection drive?", "Show outstanding fees by department")),
        Question("adm-scholarship", "admin", "Which students qualify for a scholarship but are not receiving one?", "scholarship", variants=("Who is eligible for a merit or need scholarship?", "List scholarship eligible students")),
        Question("adm-workload", "admin", "Which faculty are overloaded so we can plan the timetable and payroll?", "faculty_workload", variants=("Show faculty workload against the norms",)),
        Question("prof-attendance", "professor", "Which of my department's students are below 75% attendance?", "attendance_risk", dept="CSE", variants=("Who in my department has an attendance shortage?", "Which students might be barred from the exam?")),
        Question("prof-backlogs", "professor", "Which students in my department will be detained because of backlogs?", "backlogs", dept="MECH", variants=("Who is not promoted because of backlogs in my department?",)),
        Question("prof-top", "professor", "Who are the top performers in my department that we should recognise?", "top_performers", dept="ECE", variants=("Show me the best students in my department",)),
        Question("prof-dropout", "professor", "Which students in my department are at risk of dropping out?", "dropout_risk", dept="CIVIL", variants=("Who in my department needs early warning counselling?",)),
        Question("stu-attendance", "student", "Am I at risk of being barred from the exams?", "own_standing", user_id=low_att),
        Question("stu-fees", "student", "Do I have a fee due or a scholarship I can apply for?", "own_standing", user_id=fee),
        Question("stu-promotion", "student", "What do I need to do to stay eligible for promotion this year?", "own_standing", user_id=back),
    ]


def validate_ctx(data: InstitutionData, ctx: Ctx) -> None:
    if ctx.dept is not None and ctx.dept not in DEPTS:
        raise UseCaseError(f"unknown department {ctx.dept}; use one of {', '.join(DEPTS)}")
    if ctx.role == "professor" and ctx.dept is None:
        raise UseCaseError("The professor role needs a department.")
    if ctx.role == "student":
        if not ctx.user_id:
            raise UseCaseError("The student role needs a user_id such as S0001.")
        if not any(s["student_id"] == ctx.user_id for s in data.students):
            raise UseCaseError(f"unknown student {ctx.user_id}")


def overview(data: InstitutionData, ctx: Ctx) -> dict[str, Any]:
    rows = []
    for code, spec in DEPTS.items():
        studs = [s for s in data.students if s["dept"] == code]
        fac = [f for f in data.faculty if f["dept"] == code]
        plc = _placement_rate(studs)
        rows.append(
            {
                "dept": code,
                "name": spec["name"],
                "students": len(studs),
                "faculty": len(fac),
                "avg_attendance": round(sum(s["attendance_pct"] for s in studs) / len(studs), 1),
                "avg_cgpa": round(sum(s["cgpa"] for s in studs) / len(studs), 2),
                "below_75": sum(1 for s in studs if s["attendance_pct"] < ATTENDANCE_MIN),
                "pass_rate": round(_pass_rate(data.results, code), 1),
                "placement_rate": None if plc is None else round(plc, 1),
                "fee_due_lakh": round(sum(s["fee_due"] for s in studs) / 100000, 2),
                "avg_workload": round(sum(f["workload_hours"] for f in fac) / len(fac), 1),
            }
        )
    return {
        # Convention every use case follows so the UI can stay generic:
        "meta": {
            "group_label": "Department",
            "user_label": "Student",
            "roles": {
                "director": {"label": "Director", "sees": "everything"},
                "admin": {"label": "Admin", "sees": "fees, scholarships, workload; no grades"},
                "professor": {"label": "Professor", "needs_group": True, "sees": "own department's students and courses"},
                "student": {"label": "Student", "needs_user": True, "sees": "only their own records"},
            },
            "roles_are_simulated": True,
        },
        "groups": [{"id": c, "name": v["name"]} for c, v in DEPTS.items()],
        "sample_users": [
            {"user_id": s["student_id"], "group": s["dept"]}
            for s in data.students[:: max(1, len(data.students) // 24)][:24]
        ],
        "chart": {
            "rows": rows,
            "series": [
                {"key": "students", "label": "Students"},
                {"key": "below_75", "label": "Below 75% attendance"},
                {"key": "pass_rate", "label": "Pass rate %"},
                {"key": "placement_rate", "label": "Placement rate %"},
                {"key": "fee_due_lakh", "label": "Fee due (lakh)"},
            ],
            "group_key": "dept",
        },
        "totals": {
            "students": len(data.students),
            "faculty": len(data.faculty),
            "admins": len(data.admins),
            "directors": len(data.directors),
            "courses": len(data.courses),
            "departments": len(DEPTS),
        },
        "departments": rows,
        "policies": list(POLICIES),
        "targets": {"attendance": ATTENDANCE_MIN, "pass_rate": PASS_TARGET, "placement": PLACEMENT_TARGET * 100},
    }


INSTITUTION = register(
    UseCase(
        id="institution",
        title="College decisions",
        blurb="A 1,000-student college: attendance, fees, scholarships, workload, placement. "
        "Ask a question as a director, admin, professor or student and get concrete decisions.",
        roles=ROLES,
        intents=INTENTS,
        build_data=build_data,
        passages=passages,
        visible=visible,
        scope=scope,
        dept_views=dept_views,
        questions=questions,
        overview=overview,
        validate_ctx=validate_ctx,
        role_default={"student": "own_standing"},
        broad_words=frozenset(
            toks("department defaulters faculty placement workload feedback all students every")
        ),
        dept_aliases=DEPT_ALIASES,
    )
)


def main() -> None:
    paths = write_csvs(build_data(42))
    print("wrote", *[str(p) for p in paths], sep="\n  ")


if __name__ == "__main__":
    main()
