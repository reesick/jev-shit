"""
jev_cot.lab.usecases.healthcare
===============================
Use case: a synthetic hospital network with 8 wards, 1,200 patients, 40 clinicians, a medication
inventory and an appointment book.

Everything is synthetic and obviously fake ("Sample Patient 0042", "Dr. Sample CL07",
"Samplecillin 250mg"); no real person is described. ``build_data(42)`` is deterministic, and
``write_csvs`` exports the tables to ``data/healthcare/``.

**Every decision this module produces is operational decision support on synthetic data. It is not
medical advice**, and each decision, headline and stats block carries that note (``NOTE``).

Roles and what they may see (enforced in retrieval *and* in the data scope):

================ ===========================================================================
medical_director everything
ward_nurse       only their own ward (``ctx.dept``): patients incl. clinical notes, clinicians,
                 appointments, prescriptions; no pharmacy stock
pharmacist       medication inventory and prescriptions; no patient records, no clinical notes
patient          only their own record (``ctx.user_id`` such as ``P0001``)
================ ===========================================================================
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
DATA_DIR = ROOT / "data" / "healthcare"

ROLES = ("medical_director", "ward_nurse", "pharmacist", "patient")

NOTE = "Operational decision support on synthetic data, not medical advice."

# ward: beds, target occupancy, clinicians, per-clinician patient limit, diagnosis groups
WARDS: dict[str, dict[str, Any]] = {
    "ICU": dict(beds=24, occ=0.96, clin=4, limit=6),
    "Cardiology": dict(beds=40, occ=0.91, clin=5, limit=8),
    "Oncology": dict(beds=36, occ=0.84, clin=5, limit=7),
    "Pediatrics": dict(beds=30, occ=0.72, clin=4, limit=8),
    "Maternity": dict(beds=28, occ=0.88, clin=4, limit=8),
    "Orthopedics": dict(beds=32, occ=0.78, clin=4, limit=8),
    "Emergency": dict(beds=36, occ=1.06, clin=6, limit=8),
    "General Medicine": dict(beds=60, occ=0.93, clin=8, limit=9),
}  # fmt: skip
# diagnosis group: (ward, base readmission risk, expected length of stay in days)
DIAGNOSES: dict[str, tuple[str, float, float]] = {
    "Respiratory failure": ("ICU", 0.45, 7), "Sepsis": ("ICU", 0.50, 8), "Post-arrest recovery": ("ICU", 0.50, 6),
    "Heart failure": ("Cardiology", 0.50, 6), "Arrhythmia": ("Cardiology", 0.25, 3), "Myocardial infarction": ("Cardiology", 0.40, 5),
    "Chemotherapy cycle": ("Oncology", 0.35, 4), "Oncology surgery": ("Oncology", 0.40, 7),
    "Asthma": ("Pediatrics", 0.15, 3), "Childhood infection": ("Pediatrics", 0.15, 3), "Dehydration": ("Pediatrics", 0.10, 2),
    "Delivery": ("Maternity", 0.08, 2), "Postpartum care": ("Maternity", 0.12, 3),
    "Fracture": ("Orthopedics", 0.20, 4), "Joint replacement": ("Orthopedics", 0.18, 4),
    "Trauma": ("Emergency", 0.25, 2), "Chest pain": ("Emergency", 0.20, 1), "Abdominal pain": ("Emergency", 0.20, 2),
    "Pneumonia": ("General Medicine", 0.35, 5), "Diabetes complications": ("General Medicine", 0.35, 5),
    "Kidney disease": ("General Medicine", 0.40, 6), "Stroke": ("General Medicine", 0.45, 7),
}  # fmt: skip
DX_BY_WARD: dict[str, list[str]] = defaultdict(list)
for _dx, (_w, _r, _l) in DIAGNOSES.items():
    DX_BY_WARD[_w].append(_dx)

DEPT_ALIASES = {
    "icu": "ICU", "cardiology": "Cardiology", "oncology": "Oncology", "pediatrics": "Pediatrics",
    "maternity": "Maternity", "orthopedics": "Orthopedics", "emergency": "Emergency", "medicine": "General Medicine",
}  # fmt: skip
OUTPATIENT_CLINICS = ("Cardiology", "Oncology", "Pediatrics", "Maternity", "Orthopedics", "General Medicine")
AGE_BANDS = ("0-17", "18-34", "35-49", "50-64", "65-79", "80+")
AGE_RISK = {"0-17": 0.0, "18-34": 0.0, "35-49": 0.03, "50-64": 0.08, "65-79": 0.15, "80+": 0.22}
INSURANCE = ("Public Plan Sample", "Private Plan Sample", "Self-pay", "Uninsured")
UNINSURED = ("Self-pay", "Uninsured")
TRIAGE_TARGET = {1: 0, 2: 10, 3: 30, 4: 60, 5: 120}  # minutes until a clinician sees the patient
DRUG_CLASSES = ("Analgesic", "Antibiotic", "Cardiac", "Diabetes", "Respiratory", "Neuro")
DRUG_STEMS = (
    "Sampleprofen", "Placebamol", "Faketrin", "Mockazole", "Dummycillin", "Testorol", "Samplevir", "Fauxparin",
    "Mimicitril", "Pretendamine", "Notarealol", "Examplatin", "Demostatin", "Mockoxetine", "Fictosartan",
    "Samplopril", "Placebolide", "Faketazide", "Dummyzepam", "Testocaine", "Samplomycin", "Fauxdipine",
    "Mimicazine", "Pretendavir", "Notrealfen", "Examplanol", "Demozolid", "Mockaprim", "Fictocort", "Samplegesic",
)  # fmt: skip

# policy thresholds
RISK_HIGH = 0.6
RISK_MEDIUM = 0.4
FOLLOWUP_WINDOW_DAYS = 30
OCC_AMBER = 0.85
OCC_RED = 0.92
OCC_FULL = 1.0
MAX_WEEKLY_HOURS = 52
NOSHOW_TARGET = 0.12
LOS_FACTOR = 1.5
LAB_ESCALATE_HOURS = 24
EXPIRY_DAYS = 30
POLYPHARMACY_N = 5
READMIT_TARGET = 0.12

POLICIES: dict[str, list[str]] = {
    "Triage Levels": [
        "Triage levels: level 1 is immediate, level 2 must be seen within 10 minutes, level 3 within "
        "30 minutes, level 4 within 60 minutes and level 5 within 120 minutes of arrival.",
        "Triage escalation: a patient who waits beyond the target for their level is escalated to the "
        "emergency charge nurse, and two breaches in one shift are escalated to the medical director.",
    ],
    "Readmission Risk Follow-up Rule": [
        "Readmission follow-up: a patient discharged within the last 30 days with a readmission risk "
        "score of 0.6 or higher needs a follow-up call within 48 hours of discharge and a clinic visit "
        "within 7 days.",
        "Medium risk: a risk score from 0.4 to 0.6 needs a follow-up call within 7 days of discharge. "
        "Calls are made by the ward nurse and recorded in the patient record.",
        "Social support: an uninsured or self-pay patient with a risk score of 0.4 or higher is referred "
        "to the social worker for coverage and transport support before discharge.",
    ],
    "Bed Occupancy Thresholds": [
        "Occupancy escalation: a ward at 85 percent occupancy or more is amber and prepares a surge "
        "plan. At 92 percent or more it is red: the medical director is told, elective admissions are "
        "paused and discharges due within 24 hours are accelerated.",
        "Full capacity: at 100 percent occupancy or more the ward activates the full-capacity protocol, "
        "opens overflow beds and diverts non-urgent admissions.",
    ],
    "Stock Reorder Rule": [
        "Stock reorder: reorder a medication when stock is at or below its reorder level. If days of "
        "cover are below the supplier lead time the order is critical and placed the same day.",
        "Order quantity: order enough to cover the lead time plus 14 days of average daily usage.",
        "Expiry rule: stock with fewer than 30 days to expiry is pulled and used first-expiry-first-out "
        "or returned to the supplier.",
        "Polypharmacy: a patient with 5 or more active prescriptions gets a pharmacist medication review.",
    ],
    "Clinician Workload Limits": [
        "Workload limits: a clinician may carry at most 6 patients in ICU, 7 in Oncology, 8 in "
        "Cardiology, Pediatrics, Maternity, Orthopedics and Emergency, and 9 in General Medicine.",
        "Hours limit: a clinician working more than 52 hours a week is overloaded. The medical director "
        "rebalances patients and shifts within the same ward first.",
    ],
    "Appointment No-show Targets": [
        "No-show target: every clinic should keep its no-show rate at or below 12 percent. Clinics "
        "above target send a reminder to every upcoming appointment that has none and may overbook "
        "by up to 10 percent.",
        "Repeat no-shows: a patient with two or more missed appointments gets a call to find and remove "
        "barriers.",
    ],
    "Length of Stay and Labs": [
        "Length of stay: an inpatient who stays more than 1.5 times the expected length for their "
        "diagnosis group is reviewed for discharge planning within one day.",
        "Pending labs: a laboratory result pending for more than 24 hours is chased by the ward nurse; "
        "three or more pending results are reviewed on the next ward round.",
        "Readmission quality: a ward whose 30-day readmission rate is above 12 percent reviews its "
        "discharge process.",
    ],
    "Use of This Output": [
        "These outputs are operational decision support on synthetic data. They are not medical advice, "
        "not a diagnosis and not a substitute for clinical judgement. A qualified person reviews every "
        "recommendation before anyone acts on it.",
    ],
}


# ── data ─────────────────────────────────────────────────────────────────────
@dataclass
class HealthData:
    patients: list[dict[str, Any]] = field(default_factory=list)
    clinicians: list[dict[str, Any]] = field(default_factory=list)
    appointments: list[dict[str, Any]] = field(default_factory=list)
    inventory: list[dict[str, Any]] = field(default_factory=list)
    prescriptions: list[dict[str, Any]] = field(default_factory=list)
    beds: list[dict[str, Any]] = field(default_factory=list)

    def tables(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "patients": self.patients,
            "clinicians": self.clinicians,
            "appointments": self.appointments,
            "inventory": self.inventory,
            "prescriptions": self.prescriptions,
            "beds": self.beds,
        }


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


NOTES = (
    "Sample clinical note: {dx}; observations stable; plan reviewed on the ward round.",
    "Sample clinical note: {dx}; responding to treatment; family updated.",
    "Sample clinical note: {dx}; needs monitoring overnight; mobilising with support.",
    "Sample clinical note: {dx}; discharge criteria under review; education given.",
)
N_PATIENTS = 1200


def build_data(seed: int = 42) -> HealthData:
    r = random.Random(seed)
    d = HealthData()
    for w, spec in WARDS.items():
        d.beds.append({"ward": w, "beds": spec["beds"]})
    # clinicians
    clin_by_ward: dict[str, list[str]] = {}
    cid = 0
    for w, spec in WARDS.items():
        clin_by_ward[w] = []
        for _ in range(spec["clin"]):
            cid += 1
            code = f"CL{cid:02d}"
            clin_by_ward[w].append(code)
            d.clinicians.append(
                {
                    "clinician_id": code,
                    "name": f"Dr. Sample {code}",
                    "dept": w,
                    "weekly_hours": round(_clip(r.gauss(46, 6), 30, 64), 1),
                    "shifts_per_week": r.randint(4, 6),
                    "patients_assigned": 0,
                }
            )
    weight = {c["clinician_id"]: r.uniform(0.4, 2.2) for c in d.clinicians}
    # patients: inpatients fill the wards, the rest were discharged in the last 90 days
    plan: list[tuple[str, str]] = []
    for w, spec in WARDS.items():
        plan += [("inpatient", w)] * round(spec["beds"] * spec["occ"])
    n_in = len(plan)
    disch_w = list(WARDS)
    disch_p = [0.06, 0.16, 0.12, 0.09, 0.10, 0.11, 0.12, 0.24]
    plan += [("discharged", r.choices(disch_w, weights=disch_p)[0]) for _ in range(N_PATIENTS - n_in)]
    r.shuffle(plan)
    for i, (status, ward) in enumerate(plan, 1):
        dx = r.choice(DX_BY_WARD[ward])
        _, base_risk, exp_los = DIAGNOSES[dx]
        if ward == "Pediatrics":
            age = "0-17"
        elif ward == "Maternity":
            age = r.choice(["18-34", "18-34", "35-49"])
        else:
            age = r.choices(AGE_BANDS[1:], weights=[0.12, 0.16, 0.24, 0.30, 0.18])[0]
        if status == "inpatient":
            los = round(exp_los * r.lognormvariate(0, 0.45), 1)
            ago = ""
        else:
            los = round(exp_los * r.lognormvariate(0, 0.3), 1)
            ago = r.randint(0, 90)
        risk = _clip(base_risk + AGE_RISK[age] + 0.015 * los + r.gauss(0, 0.09), 0.02, 0.97)
        readmitted = int(status == "discharged" and r.random() < 0.28 * risk)
        pend = r.choices([0, 1, 2, 3, 4], weights=[0.45, 0.25, 0.15, 0.1, 0.05])[0] if status == "inpatient" else int(r.random() < 0.06)
        in_window = status == "discharged" and ago <= FOLLOWUP_WINDOW_DAYS
        triage = r.choices([1, 2, 3, 4, 5], weights=[0.05, 0.2, 0.4, 0.25, 0.1])[0] if status == "inpatient" else 0
        wait = 0
        if triage and ward == "Emergency":
            wait = 5 * r.choice([0, 0, 1]) if triage == 1 else round(TRIAGE_TARGET[triage] * r.uniform(0.3, 1.7))
        clinician = (
            r.choices(clin_by_ward[ward], weights=[weight[c] for c in clin_by_ward[ward]])[0]
            if status == "inpatient"
            else r.choice(clin_by_ward[ward])
        )
        d.patients.append(
            {
                "patient_id": f"P{i:04d}",
                "name": f"Sample Patient {i:04d}",
                "age_band": age,
                "ward": ward,
                "diagnosis_group": dx,
                "status": status,
                "length_of_stay": los,
                "discharge_days_ago": ago,
                "readmitted_30d": readmitted,
                "risk_score": round(risk, 2),
                "pending_labs": pend,
                "oldest_pending_lab_hours": r.randint(2, 72) if pend else 0,
                "insurance": r.choices(INSURANCE, weights=[0.45, 0.35, 0.12, 0.08])[0],
                "clinician_id": clinician,
                "triage_level": triage,
                "wait_minutes": wait,
                "follow_up_call_done": int(r.random() < 0.5) if in_window else int(status == "discharged"),
                "clinical_note": r.choice(NOTES).format(dx=dx),
            }
        )
    count: dict[str, int] = defaultdict(int)
    for p in d.patients:
        if p["status"] == "inpatient":
            count[p["clinician_id"]] += 1
    for c in d.clinicians:
        c["patients_assigned"] = count[c["clinician_id"]]
    # inventory
    for i, stem in enumerate(DRUG_STEMS, 1):
        usage = r.randint(5, 120)
        lead = r.choice([2, 3, 5, 7, 10, 14])
        level = round(usage * (lead + 3) * r.uniform(0.9, 1.1))
        d.inventory.append(
            {
                "drug_id": f"D{i:02d}",
                "name": f"{stem} {r.choice([50, 100, 250, 500])}mg",
                "drug_class": DRUG_CLASSES[(i - 1) % len(DRUG_CLASSES)],
                "primary_ward": r.choices(list(WARDS), weights=[10, 14, 8, 6, 5, 7, 12, 22])[0],
                "stock": round(level * r.uniform(0.35, 2.6)),
                "reorder_level": level,
                "daily_usage": usage,
                "lead_time_days": lead,
                "unit_cost": round(r.uniform(0.2, 30.0), 2),
                "expiry_days": r.choices([12, 20, 45, 90, 180, 365], weights=[1, 1, 3, 5, 6, 6])[0] + r.randint(0, 8),
            }
        )
    # prescriptions: active for inpatients and recent discharges
    rid = 0
    for p in d.patients:
        active = p["status"] == "inpatient" or (p["discharge_days_ago"] != "" and p["discharge_days_ago"] <= FOLLOWUP_WINDOW_DAYS)
        n = r.choice([0, 1, 2, 2, 3, 3, 4, 5, 6]) if active else r.choice([0, 0, 1, 2])
        for drug in r.sample(d.inventory, k=min(n, len(d.inventory))):
            rid += 1
            d.prescriptions.append(
                {
                    "rx_id": f"RX{rid:05d}",
                    "patient_id": p["patient_id"],
                    "ward": p["ward"],
                    "drug_id": drug["drug_id"],
                    "daily_doses": r.choice([1, 2, 2, 3]),
                    "status": "active" if active else "completed",
                }
            )
    # appointments
    aid = 0
    ward_off = {"Orthopedics": 0.03, "Pediatrics": 0.02, "General Medicine": 0.03, "Oncology": -0.03, "Maternity": -0.01, "Cardiology": 0.0}
    for p in d.patients:
        clinic = p["ward"] if p["ward"] in OUTPATIENT_CLINICS else "General Medicine"
        n_past = r.choice([0, 1, 1, 2, 2, 3, 4])
        weeks = [r.randint(1, 12) for _ in range(n_past)] + ([13] if r.random() < 0.3 else [])
        for wk in weeks:
            aid += 1
            lead = r.randint(1, 45)
            rem = int(r.random() < 0.65)
            if wk == 13:
                status = "scheduled"
            else:
                pn = _clip(0.03 + 0.003 * lead + (0.0 if rem else 0.07) + ward_off[clinic] + (0.04 if p["age_band"] == "18-34" else 0.0), 0.01, 0.6)
                x = r.random()
                status = "cancelled" if x < 0.07 else "no_show" if x < 0.07 + pn else "attended"
            d.appointments.append(
                {
                    "appointment_id": f"A{aid:05d}",
                    "patient_id": p["patient_id"],
                    "clinic": clinic,
                    "week": wk,
                    "lead_days": lead,
                    "reminder_sent": rem,
                    "status": status,
                }
            )
    return d


def write_csvs(data: HealthData, out: Path = DATA_DIR) -> list[Path]:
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
@dataclass
class Scope:
    """Role-scoped view of the data. Intents only ever receive this, never the raw tables."""

    patients: list[dict[str, Any]]
    clinicians: list[dict[str, Any]]
    appointments: list[dict[str, Any]]
    inventory: list[dict[str, Any]]
    prescriptions: list[dict[str, Any]]
    beds: dict[str, int]
    wards: list[str]
    ctx: Ctx


def _ward_filter(data: HealthData, ward: str) -> Scope:
    ids = {p["patient_id"] for p in data.patients if p["ward"] == ward}
    return Scope(
        [p for p in data.patients if p["ward"] == ward],
        [c for c in data.clinicians if c["dept"] == ward],
        [a for a in data.appointments if a["clinic"] == ward and a["patient_id"] in ids],
        [i for i in data.inventory if i["primary_ward"] == ward],
        [x for x in data.prescriptions if x["ward"] == ward],
        {b["ward"]: b["beds"] for b in data.beds if b["ward"] == ward},
        [ward],
        Ctx("medical_director", ward),
    )


def scope(data: HealthData, ctx: Ctx) -> Scope:
    allbeds = {b["ward"]: b["beds"] for b in data.beds}
    if ctx.role == "ward_nurse":
        s = _ward_filter(data, ctx.dept or "")
        s.inventory = []  # nurses do not see pharmacy stock
        s.ctx = ctx
        return s
    if ctx.role == "pharmacist":
        wards = sorted({i["primary_ward"] for i in data.inventory})
        return Scope([], [], [], list(data.inventory), list(data.prescriptions), {}, wards, ctx)
    if ctx.role == "patient":
        me = [p for p in data.patients if p["patient_id"] == ctx.user_id]
        ids = {p["patient_id"] for p in me}
        return Scope(
            me,
            [],
            [a for a in data.appointments if a["patient_id"] in ids],
            [],
            [x for x in data.prescriptions if x["patient_id"] in ids],
            {},
            [me[0]["ward"]] if me else [],
            ctx,
        )
    # medical_director, optionally narrowed to one ward
    if ctx.dept:
        s = _ward_filter(data, ctx.dept)
        s.ctx = ctx
        return s
    return Scope(
        list(data.patients), list(data.clinicians), list(data.appointments), list(data.inventory),
        list(data.prescriptions), allbeds, list(WARDS), ctx,
    )  # fmt: skip


def dept_views(sc: Scope) -> dict[str, Scope]:
    out = {}
    ids_by_ward: dict[str, set[str]] = defaultdict(set)
    for p in sc.patients:
        ids_by_ward[p["ward"]].add(p["patient_id"])
    for w in sc.wards:
        out[w] = Scope(
            [p for p in sc.patients if p["ward"] == w],
            [c for c in sc.clinicians if c["dept"] == w],
            [a for a in sc.appointments if a["patient_id"] in ids_by_ward[w]],
            [i for i in sc.inventory if i["primary_ward"] == w],
            [x for x in sc.prescriptions if x["ward"] == w],
            {w: sc.beds[w]} if w in sc.beds else {},
            [w],
            sc.ctx,
        )
    return out


def visible(meta: dict[str, Any], ctx: Ctx) -> bool:
    """May ``ctx`` see a passage with this metadata? Enforced before any scoring happens."""
    kind, ward, owner = meta["kind"], meta.get("dept"), meta.get("owner")
    if kind == "policy":
        return True
    role = ctx.role
    if role == "medical_director":
        return ctx.dept is None or ward in (None, ctx.dept)
    if role == "ward_nurse":
        ok = kind in ("ward_summary", "patient_clinical", "patient_admin", "clinician", "prescription", "appt_summary", "patient_appt")
        return ok and ward == ctx.dept
    if role == "pharmacist":
        return kind in ("inventory", "prescription", "pharmacy_summary")
    if role == "patient":
        return kind in ("patient_clinical", "patient_admin", "prescription", "patient_appt") and owner == ctx.user_id
    return False


# ── passages (the RAG corpus) ────────────────────────────────────────────────
def _occupied(patients: list[dict[str, Any]], ward: str) -> int:
    return sum(1 for p in patients if p["ward"] == ward and p["status"] == "inpatient")


def _noshow(appts: list[dict[str, Any]]) -> tuple[int, int]:
    done = [a for a in appts if a["status"] in ("attended", "no_show")]
    return sum(1 for a in done if a["status"] == "no_show"), len(done)


def passages(data: HealthData) -> tuple[list[Passage], dict[str, dict[str, Any]]]:
    ps: list[Passage] = []
    meta: dict[str, dict[str, Any]] = {}

    def add(pid: str, kind: str, doc: str, text: str, dept: str | None = None, owner: str | None = None) -> None:
        ps.append(Passage(pid, kind, doc, text, toks(f"{doc} {text}")))
        meta[pid] = {"kind": kind, "dept": dept, "owner": owner}

    for doc, texts in POLICIES.items():
        for j, t in enumerate(texts):
            add(f"policy-{doc.split()[0].lower()}-{j}", "policy", doc, t)
    beds = {b["ward"]: b["beds"] for b in data.beds}
    ward_of = {p["patient_id"]: p["ward"] for p in data.patients}
    for w in WARDS:
        occ = _occupied(data.patients, w)
        dis = [p for p in data.patients if p["ward"] == w and p["status"] == "discharged"]
        ns, done = _noshow([a for a in data.appointments if a["clinic"] == w])
        add(
            f"ward-{w.replace(' ', '-')}",
            "ward_summary",
            f"{w} ward summary",
            f"Ward {w} has {occ} inpatients in {beds[w]} beds, bed occupancy {100 * occ / beds[w]:.0f} percent. "
            f"{len(dis)} patients discharged in the last 90 days with 30-day readmission rate "
            f"{100 * sum(p['readmitted_30d'] for p in dis) / max(len(dis), 1):.1f} percent.",
            dept=w,
        )
        add(
            f"appt-{w.replace(' ', '-')}",
            "appt_summary",
            f"{w} appointment summary",
            f"Clinic {w}: {done} completed appointments with {ns} no-shows, no-show rate "
            f"{100 * ns / max(done, 1):.1f} percent against the 12 percent target.",
            dept=w,
        )
    for p in data.patients:
        pid, w = p["patient_id"], p["ward"]
        add(
            f"pat-{pid}-clin",
            "patient_clinical",
            f"Clinical record {pid}",
            f"Patient {pid} {p['name']}, age band {p['age_band']}, ward {w}, diagnosis group {p['diagnosis_group']}, "
            f"status {p['status']}, readmission risk score {p['risk_score']}, pending labs {p['pending_labs']}, "
            f"triage level {p['triage_level']}. {p['clinical_note']}",
            dept=w,
            owner=pid,
        )
        add(
            f"pat-{pid}-admin",
            "patient_admin",
            f"Admission record {pid}",
            f"Patient {pid} of {w}: {p['status']}, length of stay {p['length_of_stay']} days, insurance {p['insurance']}, "
            f"readmitted within 30 days {'yes' if p['readmitted_30d'] else 'no'}, follow-up call "
            f"{'done' if p['follow_up_call_done'] else 'not done'}, clinician {p['clinician_id']}.",
            dept=w,
            owner=pid,
        )
    for c in data.clinicians:
        add(
            f"clin-{c['clinician_id']}",
            "clinician",
            f"Clinician workload {c['clinician_id']}",
            f"Clinician {c['clinician_id']} {c['name']} of {c['dept']}: {c['patients_assigned']} patients assigned "
            f"against a limit of {WARDS[c['dept']]['limit']}, {c['weekly_hours']} hours a week over {c['shifts_per_week']} shifts.",
            dept=c["dept"],
        )
    for i in data.inventory:
        add(
            f"inv-{i['drug_id']}",
            "inventory",
            f"Medication stock {i['drug_id']}",
            f"Medication {i['drug_id']} {i['name']} ({i['drug_class']}): stock {i['stock']} units, reorder level "
            f"{i['reorder_level']}, daily usage {i['daily_usage']}, lead time {i['lead_time_days']} days, "
            f"{i['expiry_days']} days to expiry.",
            dept=i["primary_ward"],
        )
    low = [i for i in data.inventory if i["stock"] <= i["reorder_level"]]
    add(
        "pharmacy-summary",
        "pharmacy_summary",
        "Pharmacy stock summary",
        f"Pharmacy holds {len(data.inventory)} medications; {len(low)} are at or below the reorder level and "
        f"{sum(1 for i in data.inventory if i['expiry_days'] < EXPIRY_DAYS)} have fewer than 30 days to expiry.",
    )
    drug = {i["drug_id"]: i["name"] for i in data.inventory}
    by_pat: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for x in data.prescriptions:
        if x["status"] == "active":
            by_pat[x["patient_id"]].append(x)
    for pid, rows in by_pat.items():
        add(
            f"rx-{pid}",
            "prescription",
            f"Prescriptions {pid}",
            f"Patient {pid} has {len(rows)} active prescriptions: " + ", ".join(f"{drug[x['drug_id']]} {x['daily_doses']} doses a day" for x in rows) + ".",
            dept=ward_of[pid],
            owner=pid,
        )
    by_appt: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in data.appointments:
        by_appt[a["patient_id"]].append(a)
    for pid, rows in by_appt.items():
        add(
            f"appt-pat-{pid}",
            "patient_appt",
            f"Appointments {pid}",
            f"Patient {pid} has {len(rows)} appointments at {rows[0]['clinic']}: "
            + ", ".join(f"{a['status']} week {a['week']}" for a in rows) + ".",
            dept=ward_of[pid],
            owner=pid,
        )
    return ps, meta


# ── intents: deterministic computations ──────────────────────────────────────
def _ids(rows: list[dict[str, Any]], key: str = "patient_id", n: int = 8) -> list[str]:
    return [r[key] for r in rows[:n]]


def _by_ward(rows: list[dict[str, Any]], key: str = "ward") -> str:
    c: dict[str, int] = defaultdict(int)
    for r in rows:
        c[r[key]] += 1
    return ", ".join(f"{k} {v}" for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:3])


def _recent_discharges(sc: Scope) -> list[dict[str, Any]]:
    return [p for p in sc.patients if p["status"] == "discharged" and p["discharge_days_ago"] != "" and p["discharge_days_ago"] <= FOLLOWUP_WINDOW_DAYS]


def _followup(sc: Scope, ctx: Ctx) -> Result:
    todo = [p for p in _recent_discharges(sc) if not p["follow_up_call_done"]]
    hi = sorted((p for p in todo if p["risk_score"] >= RISK_HIGH), key=lambda p: (-p["risk_score"], p["patient_id"]))
    mid = sorted((p for p in todo if RISK_MEDIUM <= p["risk_score"] < RISK_HIGH), key=lambda p: (-p["risk_score"], p["patient_id"]))
    ds = []
    if hi:
        ds.append(Decision("Call within 48 hours of discharge and book a clinic visit within 7 days", f"{len(hi)} recently discharged patients with readmission risk of 0.6 or higher and no call yet", len(hi), "Ward nurses", "Critical", f"Most affected: {_by_ward(hi)}.", _ids(hi)))
    if mid:
        ds.append(Decision("Call within 7 days of discharge", f"{len(mid)} recently discharged patients with risk 0.4 to 0.6 and no call yet", len(mid), "Ward nurses", "Medium", f"Most affected: {_by_ward(mid)}.", _ids(mid)))
    return Result(f"{len(hi)} high-risk and {len(mid)} medium-risk recently discharged patients are waiting for a follow-up call.", ds, float(len(hi)), "high-risk patients without a call", {"high": len(hi), "medium": len(mid)})


def _occupancy(sc: Scope, ctx: Ctx) -> Result:
    rows = []
    for w in sc.wards:
        b = sc.beds.get(w)
        if b:
            rows.append((w, _occupied(sc.patients, w), b))
    rows.sort(key=lambda x: -x[1] / x[2])
    full = [x for x in rows if x[1] / x[2] >= OCC_FULL]
    red = [x for x in rows if OCC_RED <= x[1] / x[2] < OCC_FULL]
    amber = [x for x in rows if OCC_AMBER <= x[1] / x[2] < OCC_RED]
    fmt = lambda xs: ", ".join(f"{w} {100 * o / b:.0f}% ({o}/{b})" for w, o, b in xs)  # noqa: E731
    ds = []
    if full:
        ds.append(Decision("Activate the full-capacity protocol: open overflow beds and divert non-urgent admissions", f"{len(full)} ward(s) at 100% or more", len(full), "Medical director", "Critical", fmt(full), [w for w, *_ in full]))
    if red:
        ds.append(Decision("Escalate: pause elective admissions and speed up discharges due within 24 hours", f"{len(red)} ward(s) at 92% to 100%", len(red), "Medical director and ward nurses", "High", fmt(red), [w for w, *_ in red]))
    if amber:
        ds.append(Decision("Prepare a surge plan", f"{len(amber)} ward(s) at 85% to 92%", len(amber), "Ward nurses", "Medium", fmt(amber), [w for w, *_ in amber]))
    top = 100 * rows[0][1] / rows[0][2] if rows else 0.0
    over = len(full) + len(red) + len(amber)
    return Result(f"{over} ward(s) are at or above the 85% occupancy threshold; highest is {rows[0][0]} at {top:.0f}%." if rows else "No ward data in scope.", ds, round(top, 2), "highest ward occupancy %", {"full": len(full), "red": len(red), "amber": len(amber)})


def _reorder(sc: Scope, ctx: Ctx) -> Result:
    low = [i for i in sc.inventory if i["stock"] <= i["reorder_level"]]
    crit = sorted((i for i in low if i["stock"] / i["daily_usage"] < i["lead_time_days"]), key=lambda i: i["stock"] / i["daily_usage"])
    rest = [i for i in low if i not in crit]

    def qty(i: dict[str, Any]) -> int:
        return max(0, i["daily_usage"] * (i["lead_time_days"] + 14) - i["stock"])

    ds = []
    if crit:
        ds.append(Decision("Order today: days of cover are below the supplier lead time", f"{len(crit)} medications", len(crit), "Pharmacist", "Critical", f"Order {sum(qty(i) for i in crit):,} units (about ${sum(qty(i) * i['unit_cost'] for i in crit):,.0f}). Lowest cover: {crit[0]['name']} {crit[0]['stock'] / crit[0]['daily_usage']:.1f} days.", _ids(crit, "drug_id")))
    if rest:
        ds.append(Decision("Reorder this week", f"{len(rest)} medications at or below the reorder level", len(rest), "Pharmacist", "High", f"Order {sum(qty(i) for i in rest):,} units (about ${sum(qty(i) * i['unit_cost'] for i in rest):,.0f}).", _ids(rest, "drug_id")))
    return Result(f"{len(low)} medications are at or below their reorder level; {len(crit)} are critical.", ds, float(len(low)), "medications to reorder", {"reorder": len(low), "critical": len(crit)})


def _expiry(sc: Scope, ctx: Ctx) -> Result:
    soon = sorted((i for i in sc.inventory if i["expiry_days"] < EXPIRY_DAYS), key=lambda i: i["expiry_days"])
    ds = []
    if soon:
        ds.append(Decision("Pull from the shelf: use first-expiry-first-out or return to the supplier", f"{len(soon)} medications with fewer than 30 days to expiry", len(soon), "Pharmacist", "High", f"Soonest: {soon[0]['name']} in {soon[0]['expiry_days']} days. Value at risk about ${sum(i['stock'] * i['unit_cost'] for i in soon):,.0f}.", _ids(soon, "drug_id")))
    return Result(f"{len(soon)} medications expire within 30 days.", ds, float(len(soon)), "medications near expiry", {"expiring": len(soon)})


def _overload(sc: Scope, ctx: Ctx) -> Result:
    over = []
    for c in sc.clinicians:
        lim = WARDS[c["dept"]]["limit"]
        if c["patients_assigned"] > lim or c["weekly_hours"] > MAX_WEEKLY_HOURS:
            over.append(c)
    over.sort(key=lambda c: (-(c["patients_assigned"] - WARDS[c["dept"]]["limit"]), -c["weekly_hours"], c["clinician_id"]))
    ds = []
    pat = [c for c in over if c["patients_assigned"] > WARDS[c["dept"]]["limit"]]
    hrs = [c for c in over if c["weekly_hours"] > MAX_WEEKLY_HOURS and c not in pat]
    if pat:
        excess = sum(c["patients_assigned"] - WARDS[c["dept"]]["limit"] for c in pat)
        spare = sum(max(0, WARDS[o["dept"]]["limit"] - o["patients_assigned"]) for o in sc.clinicians if o not in pat)
        ds.append(Decision("Rebalance patients within the same ward first", f"{len(pat)} clinicians above their patient limit", len(pat), "Medical director", "High", f"{excess} patients above limits; spare capacity with other clinicians: {spare}. Most affected: {_by_ward(pat, 'dept')}.", _ids(pat, "clinician_id")))
    if hrs:
        ds.append(Decision("Reduce shifts: weekly hours above 52", f"{len(hrs)} clinicians working more than 52 hours", len(hrs), "Medical director", "Medium", f"Most affected: {_by_ward(hrs, 'dept')}.", _ids(hrs, "clinician_id")))
    return Result(f"{len(over)} of {len(sc.clinicians)} clinicians are overloaded.", ds, float(len(over)), "overloaded clinicians", {"overloaded": len(over), "over_patient_limit": len(pat), "over_hours": len(hrs)})


def _noshow_targets(sc: Scope, ctx: Ctx) -> Result:
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for a in sc.appointments:
        by[a["clinic"]].append(a)
    ds = []
    over = []
    for clinic, rows in sorted(by.items()):
        ns, done = _noshow(rows)
        rate = ns / done if done else 0.0
        if rate > NOSHOW_TARGET:
            over.append((clinic, rate, ns, done))
    for clinic, rate, ns, done in sorted(over, key=lambda x: -x[1]):
        up = [a for a in by[clinic] if a["status"] == "scheduled" and not a["reminder_sent"]]
        cut = ns - int(NOSHOW_TARGET * done)
        ds.append(Decision(f"Send reminders to upcoming {clinic} appointments and overbook up to 10%", f"{clinic}: no-show rate {100 * rate:.1f}% against the 12% target; reduce by about {cut} no-shows", len(up), "Clinic managers", "High" if rate > 0.16 else "Medium", f"{ns} of {done} completed appointments missed.", _ids(up, "appointment_id")))
    rep = {}
    for a in sc.appointments:
        if a["status"] == "no_show":
            rep[a["patient_id"]] = rep.get(a["patient_id"], 0) + 1
    repeat = sorted(k for k, v in rep.items() if v >= 2)
    if repeat:
        ds.append(Decision("Call to find and remove barriers to attending", f"{len(repeat)} patients with two or more missed appointments", len(repeat), "Clinic managers", "Medium", "Repeat no-shows.", repeat[:8]))
    ns, done = _noshow(sc.appointments)
    rate = 100 * ns / done if done else 0.0
    return Result(f"Overall no-show rate is {rate:.1f}% against the 12% target; {len(over)} clinic(s) are above target.", ds, round(rate, 2), "no-show rate %", {"rate": round(rate, 2), "clinics_over": [c for c, *_ in over], "repeat_no_shows": len(repeat)})


def _labs(sc: Scope, ctx: Ctx) -> Result:
    old = [p for p in sc.patients if p["status"] == "inpatient" and p["pending_labs"] > 0 and p["oldest_pending_lab_hours"] > LAB_ESCALATE_HOURS]
    many = sorted((p for p in old if p["pending_labs"] >= 3), key=lambda p: -p["oldest_pending_lab_hours"])
    few = sorted((p for p in old if p["pending_labs"] < 3), key=lambda p: -p["oldest_pending_lab_hours"])
    ds = []
    if many:
        ds.append(Decision("Review the results on the next ward round", f"{len(many)} inpatients with 3 or more pending labs older than 24 hours", len(many), "Ward nurses and clinicians", "High", f"Most affected: {_by_ward(many)}.", _ids(many)))
    if few:
        ds.append(Decision("Chase the laboratory for the results", f"{len(few)} inpatients with a lab pending more than 24 hours", len(few), "Ward nurses", "Medium", f"Most affected: {_by_ward(few)}.", _ids(few)))
    return Result(f"{len(old)} inpatients have labs pending more than 24 hours.", ds, float(len(old)), "inpatients with overdue labs", {"overdue_labs": len(old)})


def _triage(sc: Scope, ctx: Ctx) -> Result:
    er = [p for p in sc.patients if p["status"] == "inpatient" and p["ward"] == "Emergency" and p["triage_level"]]
    br = [p for p in er if p["wait_minutes"] > TRIAGE_TARGET[p["triage_level"]]]
    ds = []
    for lvl in sorted({p["triage_level"] for p in br}):
        rows = sorted((p for p in br if p["triage_level"] == lvl), key=lambda p: TRIAGE_TARGET[lvl] - p["wait_minutes"])
        ds.append(Decision("Escalate to the emergency charge nurse", f"{len(rows)} level-{lvl} patients waited beyond {TRIAGE_TARGET[lvl]} minutes", len(rows), "Emergency charge nurse", "Critical" if lvl <= 2 else "High" if lvl == 3 else "Medium", f"Longest wait {max(p['wait_minutes'] for p in rows)} minutes.", _ids(rows)))
    if len(br) >= 2:
        ds.append(Decision("Report the shift breaches to the medical director", f"{len(br)} triage breaches in the Emergency ward", len(br), "Emergency charge nurse", "High", "Two or more breaches in one shift.", _ids(br)))
    return Result(f"{len(br)} of {len(er)} emergency patients waited beyond their triage target.", ds, float(len(br)), "triage breaches", {"breaches": len(br), "emergency_patients": len(er)})


def _los(sc: Scope, ctx: Ctx) -> Result:
    out = sorted((p for p in sc.patients if p["status"] == "inpatient" and p["length_of_stay"] > LOS_FACTOR * DIAGNOSES[p["diagnosis_group"]][2]), key=lambda p: -p["length_of_stay"] / DIAGNOSES[p["diagnosis_group"]][2])
    ds = []
    if out:
        extra = sum(p["length_of_stay"] - DIAGNOSES[p["diagnosis_group"]][2] for p in out)
        ds.append(Decision("Start a discharge-planning review within one day", f"{len(out)} inpatients beyond 1.5 times the expected stay", len(out), "Ward nurses and case managers", "High", f"About {extra:.0f} extra bed-days. Most affected: {_by_ward(out)}.", _ids(out)))
    return Result(f"{len(out)} inpatients have a length of stay beyond 1.5 times the expected.", ds, float(len(out)), "long-stay inpatients", {"long_stay": len(out)})


def _insurance(sc: Scope, ctx: Ctx) -> Result:
    cand = sorted((p for p in sc.patients if p["insurance"] in UNINSURED and p["risk_score"] >= RISK_MEDIUM and (p["status"] == "inpatient" or p in _recent_discharges(sc))), key=lambda p: -p["risk_score"])
    ds = []
    if cand:
        ds.append(Decision("Refer to the social worker for coverage and transport support", f"{len(cand)} uninsured or self-pay patients with readmission risk of 0.4 or higher", len(cand), "Social worker and ward nurses", "High", f"Most affected: {_by_ward(cand)}.", _ids(cand)))
    return Result(f"{len(cand)} uninsured or self-pay patients are at elevated readmission risk.", ds, float(len(cand)), "uninsured at-risk patients", {"candidates": len(cand)})


def _readmit_rate(sc: Scope, ctx: Ctx) -> Result:
    per = {}
    for w in sc.wards:
        dis = [p for p in sc.patients if p["ward"] == w and p["status"] == "discharged"]
        if dis:
            per[w] = (sum(p["readmitted_30d"] for p in dis) / len(dis), len(dis), sum(p["readmitted_30d"] for p in dis))
    bad = sorted(((w, v) for w, v in per.items() if v[0] > READMIT_TARGET), key=lambda kv: -kv[1][0])
    ds = [Decision(f"Review the {w} discharge process", f"{w}: 30-day readmission rate {100 * v[0]:.1f}% against the 12% target", v[2], f"Ward nurses and medical director", "High" if v[0] > 0.16 else "Medium", f"{v[2]} of {v[1]} discharged patients were readmitted.", []) for w, v in bad]
    tot = sum(v[1] for v in per.values())
    rate = 100 * sum(v[2] for v in per.values()) / tot if tot else 0.0
    worst = max(per, key=lambda k: per[k][0]) if per else "none"
    return Result(f"Overall 30-day readmission rate is {rate:.1f}%; highest is {worst}; {len(bad)} ward(s) are above the 12% target.", ds, round(rate, 2), "30-day readmission rate %", {"rate": round(rate, 2), "wards_over": [w for w, _ in bad]})


def _polypharmacy(sc: Scope, ctx: Ctx) -> Result:
    n: dict[str, int] = defaultdict(int)
    for x in sc.prescriptions:
        if x["status"] == "active":
            n[x["patient_id"]] += 1
    many = sorted(((k, v) for k, v in n.items() if v >= POLYPHARMACY_N), key=lambda kv: (-kv[1], kv[0]))
    ds = []
    if many:
        ds.append(Decision("Pharmacist medication review", f"{len(many)} patients with 5 or more active prescriptions", len(many), "Pharmacist", "Medium", f"Highest: {many[0][0]} with {many[0][1]} prescriptions.", [k for k, _ in many[:8]]))
    return Result(f"{len(many)} patients have {POLYPHARMACY_N} or more active prescriptions.", ds, float(len(many)), "patients with 5+ prescriptions", {"patients": len(many)})


def _my_care(sc: Scope, ctx: Ctx) -> Result:
    if not sc.patients:
        raise UseCaseError("No patient record for this user id.")
    p = sc.patients[0]
    pid = p["patient_id"]
    ds: list[Decision] = []
    if p["pending_labs"] > 0:
        ds.append(Decision("Ask your care team about your pending lab results", f"{p['pending_labs']} result(s) pending", 1, "You and your ward nurse", "Medium", "", [pid]))
    if p["status"] == "discharged" and p["discharge_days_ago"] != "" and p["discharge_days_ago"] <= FOLLOWUP_WINDOW_DAYS and not p["follow_up_call_done"] and p["risk_score"] >= RISK_MEDIUM:
        ds.append(Decision("Expect a follow-up call from your ward; contact the ward if you have not heard", f"Discharged {p['discharge_days_ago']} days ago", 1, "You and your ward nurse", "High", "", [pid]))
    missed = [a for a in sc.appointments if a["status"] == "no_show"]
    if missed:
        ds.append(Decision("Reschedule your missed appointment", f"{len(missed)} missed appointment(s)", len(missed), "You and the clinic", "Medium", "", _ids(missed, "appointment_id")))
    up = [a for a in sc.appointments if a["status"] == "scheduled"]
    if up:
        ds.append(Decision("Attend your upcoming appointment", f"{len(up)} appointment(s) scheduled", len(up), "You", "Low", "Reminders reduce missed visits.", _ids(up, "appointment_id")))
    rx = [x for x in sc.prescriptions if x["status"] == "active"]
    if rx:
        ds.append(Decision("Review your active prescriptions with your pharmacist or clinician", f"{len(rx)} active prescription(s)", len(rx), "You and your pharmacist", "Low", "", [x["rx_id"] for x in rx][:8]))
    if not ds:
        ds.append(Decision("No action needed right now", "No pending labs, calls or appointments", 1, "You", "Low", "", [pid]))
    return Result(f"{pid}: {p['status']} on {p['ward']}, pending labs {p['pending_labs']}, {len(sc.appointments)} appointments.", ds, float(len(ds)), "action items", {"patient": pid})


def _with_note(fn: Any) -> Any:
    """Every healthcare result carries the not-medical-advice note: headline, stats and each decision."""

    def run(sc: Scope, ctx: Ctx) -> Result:
        res = fn(sc, ctx)
        for d in res.decisions:
            d.detail = f"{d.detail} {NOTE}".strip()
        res.headline = f"{res.headline} {NOTE}"
        res.stats = {**res.stats, "notice": NOTE}
        return res

    run.__name__ = fn.__name__
    return run


def _kw(*xs: str) -> tuple[str, ...]:
    return xs


_CLIN = ("medical_director", "ward_nurse")
INTENTS: dict[str, Intent] = {
    i.id: i
    for i in [
        Intent("readmission_followup", "Follow-up calls for readmission risk", "Recently discharged patients who need a call", _CLIN, _kw("follow call", "follow up call", "readmission risk", "high readmission risk", "call patients", "discharge follow", "need calls"), 2.2, 3, _with_note(_followup)),
        Intent("bed_occupancy", "Bed occupancy escalation", "Wards over the occupancy thresholds", _CLIN, _kw("occupancy", "bed occupancy", "over capacity", "wards occupancy", "surge", "beds full", "occupancy threshold"), 2.0, 2, _with_note(_occupancy)),
        Intent("drug_reorder", "Medication reorder", "Medications at or below the reorder level", ("pharmacist", "medical_director"), _kw("reorder", "drugs reorder", "low stock", "stock level", "running out", "restock", "medications reorder"), 1.8, 2, _with_note(_reorder)),
        Intent("expiry_stock", "Stock near expiry", "Medications about to expire", ("pharmacist", "medical_director"), _kw("expiry", "expire", "expiring", "near expiry", "expired", "pulled shelf"), 1.4, 2, _with_note(_expiry)),
        Intent("clinician_overload", "Clinician overload", "Clinicians above workload limits", _CLIN, _kw("overloaded", "overload", "clinician workload", "workload", "shift load", "too many patients", "clinicians overloaded"), 2.0, 2, _with_note(_overload)),
        Intent("noshow_targets", "Appointment no-show targets", "Clinics above the no-show target and how to reduce it", _CLIN, _kw("no show rate", "no show target", "no show reduction", "no show clinics", "missed appointments", "appointment reminders", "overbook", "did not attend", "no show appointments"), 2.2, 2, _with_note(_noshow_targets)),
        Intent("pending_labs", "Overdue pending labs", "Inpatients waiting on lab results", _CLIN, _kw("pending labs", "pending lab", "lab results", "labs overdue", "chase labs", "outstanding labs"), 1.6, 2, _with_note(_labs)),
        Intent("triage_breaches", "Triage wait breaches", "Emergency patients who waited beyond target", _CLIN, _kw("triage", "waiting time", "wait time", "triage breach", "triage breaches", "waited triage", "waiting too long"), 1.8, 2, _with_note(_triage)),
        Intent("los_outliers", "Length-of-stay outliers", "Inpatients staying much longer than expected", _CLIN, _kw("length stay", "long stay", "stay longer", "discharge planning", "los outliers", "longer expected"), 1.8, 2, _with_note(_los)),
        Intent("insurance_gap", "Coverage gaps at risk", "Uninsured patients with readmission risk", _CLIN, _kw("uninsured", "insurance", "self pay", "social worker", "coverage gap"), 1.6, 2, _with_note(_insurance)),
        Intent("readmission_rate", "Readmission rate by ward", "Wards above the readmission target", _CLIN, _kw("readmission rate", "readmission rates", "highest readmission", "readmitted", "wards readmission"), 2.0, 2, _with_note(_readmit_rate)),
        Intent("polypharmacy", "Polypharmacy review", "Patients on many active prescriptions", ("pharmacist", "medical_director"), _kw("polypharmacy", "many medications", "many prescriptions", "prescription review", "five medications", "multiple prescriptions", "medication review"), 1.8, 2, _with_note(_polypharmacy)),
        Intent("my_care", "My care", "A patient's own labs, calls, appointments and prescriptions", ("patient",), _kw("my care", "my record", "my labs"), 1.6, 2, _with_note(_my_care)),
    ]
}


# ── questions, overview, validation ──────────────────────────────────────────
def questions(data: HealthData) -> list[Question]:
    def pick(pred: Any) -> str:
        for p in data.patients:
            if pred(p):
                return p["patient_id"]
        return data.patients[0]["patient_id"]

    appt_up = {a["patient_id"] for a in data.appointments if a["status"] == "scheduled"}
    labs = pick(lambda p: p["pending_labs"] > 0 and p["status"] == "inpatient")
    call = pick(lambda p: p["status"] == "discharged" and p["discharge_days_ago"] != "" and p["discharge_days_ago"] <= 30 and not p["follow_up_call_done"] and p["risk_score"] >= 0.6)
    appt = pick(lambda p: p["patient_id"] in appt_up)
    return [
        Question("md-followup", "medical_director", "Which patients need follow-up calls because of high readmission risk?", "readmission_followup", needs_branch=True, variants=("Who should we call after discharge given their readmission risk?", "List high readmission risk patients who need a call")),
        Question("md-occupancy", "medical_director", "Which wards are over the bed occupancy threshold?", "bed_occupancy", needs_branch=True, variants=("Which wards are over capacity and need surge plans?", "Show the occupancy of every ward against the thresholds")),
        Question("md-reorder", "medical_director", "Which drugs do we need to reorder this week?", "drug_reorder", needs_branch=True, variants=("Which medications are running out of stock?", "List the low stock drugs to restock")),
        Question("md-overload", "medical_director", "Which clinicians are overloaded beyond the workload limits?", "clinician_overload", needs_branch=True, variants=("Who has too many patients this week?", "Show clinician workload against the limits")),
        Question("md-noshow", "medical_director", "Which clinics are above the no-show target and how do we reduce no-show rates?", "noshow_targets", needs_branch=True, variants=("Where are missed appointments highest and what should we do?", "Which clinics need appointment reminders?")),
        Question("md-readmit-rate", "medical_director", "Which wards have the highest 30-day readmission rate?", "readmission_rate", needs_branch=True, variants=("Compare readmission rates across wards", "Which ward has the highest readmitted share?")),
        Question("md-triage", "medical_director", "Which emergency patients waited beyond their triage target?", "triage_breaches", variants=("Show the triage breaches in the emergency ward", "Where was the waiting time too long?")),
        Question("md-los", "medical_director", "Which inpatients have a longer than expected length of stay?", "los_outliers", needs_branch=True, variants=("Who needs discharge planning for a long stay?",)),
        Question("md-insurance", "medical_director", "Which uninsured patients are at risk and need a social worker?", "insurance_gap", variants=("Who has an insurance coverage gap and elevated risk?",)),
        Question("md-labs", "medical_director", "Which inpatients have pending labs that are overdue?", "pending_labs", needs_branch=True, variants=("Which lab results should we chase?",)),
        Question("wn-followup", "ward_nurse", "Which patients on my ward need follow-up calls because of high readmission risk?", "readmission_followup", dept="General Medicine", variants=("Who should I call after discharge on my ward given the readmission risk?",)),
        Question("wn-occupancy", "ward_nurse", "Is my ward over the bed occupancy threshold?", "bed_occupancy", dept="ICU", variants=("Is my ward over capacity and do we need a surge plan?",)),
        Question("wn-labs", "ward_nurse", "Which patients on my ward have pending labs that are overdue?", "pending_labs", dept="Cardiology", variants=("Which lab results should I chase on my ward?",)),
        Question("wn-overload", "ward_nurse", "Are any clinicians on my ward overloaded?", "clinician_overload", dept="ICU", variants=("Do we have too many patients per clinician on my ward?",)),
        Question("wn-triage", "ward_nurse", "Which emergency patients waited beyond their triage target?", "triage_breaches", dept="Emergency", variants=("Where was the waiting time too long on my ward?",)),
        Question("ph-reorder", "pharmacist", "Which drugs do we need to reorder this week?", "drug_reorder", variants=("Which medications are running out of stock?", "List the low stock drugs to restock")),
        Question("ph-expiry", "pharmacist", "Which drug stock expires within 30 days and must be pulled?", "expiry_stock", variants=("Which medications are expiring soon?",)),
        Question("ph-poly", "pharmacist", "Which patients are on five or more active prescriptions and need a medication review?", "polypharmacy", variants=("Who has many prescriptions that need a polypharmacy review?",)),
        Question("pt-care", "patient", "Do I have pending lab results or an appointment I should know about?", "my_care", user_id=labs),
        Question("pt-call", "patient", "Should I expect a follow-up call after my discharge?", "my_care", user_id=call),
        Question("pt-appt", "patient", "What appointments and prescriptions do I need to keep track of?", "my_care", user_id=appt),
    ]


def validate_ctx(data: HealthData, ctx: Ctx) -> None:
    if ctx.dept is not None and ctx.dept not in WARDS:
        raise UseCaseError(f"unknown ward {ctx.dept}; use one of {', '.join(WARDS)}")
    if ctx.role == "ward_nurse" and ctx.dept is None:
        raise UseCaseError("The ward_nurse role needs a ward (dept).")
    if ctx.role == "patient":
        if not ctx.user_id:
            raise UseCaseError("The patient role needs a user_id such as P0001.")
        if not any(p["patient_id"] == ctx.user_id for p in data.patients):
            raise UseCaseError(f"unknown patient {ctx.user_id}")


def overview(data: HealthData, ctx: Ctx) -> dict[str, Any]:
    rows = []
    for w, spec in WARDS.items():
        occ = _occupied(data.patients, w)
        dis = [p for p in data.patients if p["ward"] == w and p["status"] == "discharged"]
        rows.append(
            {
                "ward": w,
                "beds": spec["beds"],
                "occupied": occ,
                "occupancy_pct": round(100 * occ / spec["beds"], 1),
                "clinicians": sum(1 for c in data.clinicians if c["dept"] == w),
                "readmission_rate": round(100 * sum(p["readmitted_30d"] for p in dis) / max(len(dis), 1), 1),
            }
        )
    return {
        "totals": {
            "patients": len(data.patients),
            "clinicians": len(data.clinicians),
            "wards": len(WARDS),
            "beds": sum(b["beds"] for b in data.beds),
            "medications": len(data.inventory),
            "appointments": len(data.appointments),
        },
        "wards": rows,
        "policies": list(POLICIES),
        "targets": {"occupancy_amber": OCC_AMBER * 100, "occupancy_red": OCC_RED * 100, "no_show": NOSHOW_TARGET * 100, "readmission": READMIT_TARGET * 100},
        "notice": NOTE,
    }


HEALTHCARE = register(
    UseCase(
        id="healthcare",
        title="Hospital operations",
        blurb="A synthetic hospital network: readmission follow-up, bed occupancy, stock, workload, no-shows. "
        "Operational decision support on synthetic data, not medical advice.",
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
        role_default={"patient": "my_care"},
        broad_words=frozenset(toks("wards ward occupancy clinicians drugs stock inventory every all")),
        dept_aliases=DEPT_ALIASES,
    )
)


def main() -> None:
    paths = write_csvs(build_data(42))
    print("wrote", *[str(p) for p in paths], sep="\n  ")


if __name__ == "__main__":
    main()
