"""Pure data tables for the marketing and healthcare use-case tests (no logic)."""

from __future__ import annotations

MARKETING_COUNTS = {"campaigns": 500, "channels": 8, "agencies": 5, "owners": 16, "cohorts": 72, "ab_tests": 14, "plan": 8 * 13}
HEALTH_COUNTS = {"patients": 1200, "clinicians": 40, "wards": 8, "drugs": 30}

MARKETING_CHANNELS = ("search", "social", "email", "influencer", "display", "video", "affiliate", "offline")
HEALTH_WARDS = ("ICU", "Cardiology", "Oncology", "Pediatrics", "Maternity", "Orthopedics", "Emergency", "General Medicine")

# (role, intent id) pairs that must be refused, per use case
MARKETING_FORBIDDEN = (
    ("analyst", "owner_performance"),
    ("analyst", "pause_campaigns"),
    ("channel_manager", "churn_retention"),
    ("channel_manager", "owner_performance"),
    ("agency", "budget_realloc"),
    ("agency", "churn_retention"),
)
HEALTH_FORBIDDEN = (
    ("pharmacist", "readmission_followup"),
    ("pharmacist", "clinician_overload"),
    ("ward_nurse", "drug_reorder"),
    ("patient", "bed_occupancy"),
    ("patient", "drug_reorder"),
    ("patient", "readmission_followup"),
)

# passage kinds each role may ever see (a ceiling, not a promise that all exist)
MARKETING_KINDS = {
    "channel_manager": {"policy", "channel_summary", "budget", "campaign", "ab_test"},
    "analyst": {"policy", "channel_summary", "budget", "segment", "ab_test", "region_summary"},
    "agency": {"policy", "campaign"},
}
HEALTH_KINDS = {
    "ward_nurse": {"policy", "ward_summary", "patient_clinical", "patient_admin", "clinician", "prescription", "appt_summary", "patient_appt"},
    "pharmacist": {"policy", "inventory", "prescription", "pharmacy_summary"},
    "patient": {"policy", "patient_clinical", "patient_admin", "prescription", "patient_appt"},
}

# known-answer values
Z_CASE = dict(c1=100, n1=1000, c2=130, n2=1000, z=2.103, p=0.0355)
OLS_CASE = dict(ys=[10.0, 20.0, 30.0], next=4.0, expected=40.0)
MIN_PRESET_QUESTIONS = 14
NOTE_FRAGMENT = "not medical advice"
