"""Data tables for the use-case tests. No logic here."""

from __future__ import annotations

EXPECTED_COUNTS = {"students": 1000, "faculty": 60, "admins": 15, "directors": 3, "courses": 40}
DEPARTMENTS = ("CSE", "ECE", "EEE", "MECH", "CIVIL", "MGMT")

# role -> columns that must NOT appear in that role's student rows
HIDDEN_STUDENT_COLUMNS = {
    "professor": ("fee_due", "fee_due_days", "scholarship", "family_income_lakh", "hostel"),
    "admin": ("attendance_pct", "backlogs", "mentor_id", "counselling_sessions", "prev_sem_cgpa"),
}

# role -> passage kinds the role may see (policies are visible to everyone)
ALLOWED_KINDS = {
    "director": {"policy", "dept_summary", "dept_fees", "student_academic", "student_admin", "faculty_admin", "course"},
    "admin": {"policy", "dept_summary", "dept_fees", "student_admin", "faculty_admin"},
    "professor": {"policy", "dept_summary", "student_academic", "course"},
    "student": {"policy", "student_academic", "student_admin"},
}

# (role, dept, question, expected_http_status)
PERMISSION_CASES = [
    ("professor", "CSE", "Who are the fee defaulters and what should accounts do?", 403),
    ("professor", "CSE", "Which faculty are overloaded beyond the workload norms?", 403),
    ("professor", "CSE", "Which students qualify for a scholarship but are not receiving one?", 403),
    ("admin", None, "Which students are at risk of dropping out?", 403),
    ("admin", None, "Which students are below 75% attendance?", 403),
    ("student", None, "Which departments are below the placement target?", 403),
    ("student", None, "Who are the fee defaulters this semester?", 403),
    ("director", None, "Who are the fee defaulters and what should accounts do?", 200),
    ("admin", None, "Who are the fee defaulters and what should accounts do?", 200),
    ("professor", "MECH", "Which students in my department are below 75% attendance?", 200),
]

# (body override, expected status) for /ask validation
BAD_REQUESTS = [
    ({"role": "janitor"}, 422),
    ({"role": "professor", "dept": None}, 422),
    ({"role": "professor", "dept": "XYZ"}, 422),
    ({"role": "student", "user_id": None}, 422),
    ({"role": "student", "user_id": "S9999"}, 422),
    ({"question": "hi"}, 422),
    ({"question": "x" * 600}, 422),
    ({"gate": "oracle"}, 422),
    ({"question": "Tell me a joke about penguins please"}, 422),
]

MIN_ROUTER_ACCURACY = 0.95
