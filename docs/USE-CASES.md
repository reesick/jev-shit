# Use cases: the decision layer on organisational data

Source of truth for the institution use case. Tables are generated from the code and from
`artifacts/lab/usecase_institution.json` (`python -m jev_cot.lab.usecases.evaluate institution`).
Marketing and healthcare use the same engine and are documented by their owner.

## 1. Purpose

A question about an organisation's data goes through the same controller as Ask JEV. A gate
(JEV, Laya or a baseline) picks each step from 15 live numbers; the tools are role-filtered BM25 retrieval,
deterministic aggregations and a group comparison. The output is a list of **decisions** (what to do, for whom,
how many records, who acts, priority, evidence ids), not free text. **No LLM or Ollama is needed**; summaries are templated.

| Layer | What it does | Module |
|---|---|---|
| Data | Seeded synthetic college, CSV export | `usecases/institution.py` (`build_data`, `write_csvs`) |
| RAG | Records, summaries and policies become passages, indexed with the existing `BM25` and `Passage` classes | `institution.passages`, `base.Corpus` |
| Access | Role-based filtering in the data scope **and** inside retrieval | `institution.scope`, `institution.visible` |
| Controller | RETRIEVE, COMPUTE, BRANCH, CONTINUE, STOP chosen by the gate; guards at 8 steps or 3 steps without progress | `usecases/base.py` (`Engine.ask`) |
| Decisions | Deterministic computation per intent | `institution.INTENTS` |
| API and UI | Generic routes over every registered use case; the `Use Cases` page | `usecases/api.py`, `web/src/pages/UseCases.tsx` |

> **Roles are simulated.** The caller picks the role; there is no login or authentication. The demo shows data
> filtering by role, not security. All data is synthetic and obviously fake ("Sample Student 0042"). Decisions are advisory.

## 2. Data schema (seed 42, exported to `data/institution/`)

| Table | Rows | Columns |
|---|---|---|
| `students` | 1000 | student_id, name, dept, year, attendance_pct, cgpa, prev_sem_cgpa, backlogs, fee_due, fee_due_days, scholarship, family_income_lakh, hostel, placement_status, mentor_id, counselling_sessions |
| `faculty` | 60 | faculty_id, name, dept, designation, workload_hours, courses_count, publications, feedback_score, years_experience |
| `courses` | 40 | course_id, code, title, dept, credits, faculty_id, enrolled, pass_rate |
| `results` | 2000 | student_id, dept, semester, sgpa, subjects_failed, result (two semesters per student) |
| `admins` | 15 | admin_id, name, office |
| `directors` | 3 | director_id, name, portfolio |
| `policies.txt` | 19 passages | Attendance, Scholarship, Promotion and Backlog Rules, Fee, Faculty Workload Norms, Placement and Outcomes |

Departments: CSE (240 students, 14 faculty), ECE (170 students, 10 faculty), EEE (130 students, 8 faculty), MECH (170 students, 10 faculty), CIVIL (120 students, 8 faculty), MGMT (170 students, 10 faculty).
The corpus holds **2131 passages** (policies, department and fee summaries, two records per student, faculty workload, courses).
Regeneration is deterministic and a test checks that the committed CSVs match the generator.

## 3. Roles and the access matrix

| Role | Passages it can retrieve | Data columns in its scope | Needs |
|---|---|---|---|
| director | everything (optionally narrowed to one department) | all | nothing |
| admin | policies, department and fee summaries, student fee/scholarship records, faculty workload | students: id, name, dept, year, cgpa, fee_due, fee_due_days, scholarship, family_income_lakh, hostel, placement_status. Faculty: id, name, dept, designation, workload, courses_count. **No** attendance, backlogs, mentor, counselling | nothing |
| professor | policies, own department's summary, student academic records, courses | students: id, name, dept, year, attendance_pct, cgpa, prev_sem_cgpa, backlogs, placement_status, mentor_id, counselling_sessions. **No** fees, scholarship, income, hostel | `dept` |
| student | policies and **own** two records only | own row and own results | `user_id` |

Enforcement: a passage the caller may not see is never indexed for that caller, so it is never scored or returned and does not affect idf.
`scope()` raises for an unknown role (fails closed). A role asking for an intent it may not use gets HTTP 403. A question naming another department
narrows a director or admin; for a professor it is ignored and the response says so.

## 4. Intents (decision types)

| Intent id | Title | Roles | What it computes |
|---|---|---|---|
| `attendance_risk` | Attendance shortage | director, professor | students with attendance below 75%; splits 65-75% (condonable) from below 65% |
| `dropout_risk` | Dropout risk | director, professor | risk score from attendance <70, CGPA <5.5, backlogs >=3, fee overdue >60 days, CGPA drop >0.5; high >=0.6, medium 0.4-0.6 |
| `fee_defaulters` | Fee defaulters | admin, director | fees overdue >30 days; >90 days blocks the hall ticket; sums the amount |
| `fee_collection` | Outstanding fees by department | admin, director | outstanding fees per department, top 3 for a collection drive, income <3 lakh for installment plans |
| `scholarship` | Scholarship eligibility | admin, director | merit (CGPA >=8.5) and need (income <3 lakh, CGPA >=6.0) students not receiving it |
| `pass_rate` | Department pass rates | director, professor | pass rate per department in the latest semester against the 80% target |
| `faculty_workload` | Faculty workload | director, admin | hours above or below the norm by designation (14/16/18) with a 4 hour margin |
| `faculty_feedback` | Faculty feedback | director | faculty with feedback score below 3.5 |
| `placement` | Placement gap | director, admin, professor | final-year placement rate (placed / not higher studies) against the 75% target |
| `backlogs` | Backlogs and detention | director, professor | more than 4 backlogs = detained; 3-4 = promote with a clearing plan |
| `course_intervention` | Courses needing intervention | director, professor | courses with pass rate below 65% |
| `top_performers` | Top performers | director, professor | students with CGPA 9.0 or above |
| `own_standing` | My standing | student | one student's attendance, backlogs, fees, scholarship: action items |

Routing: keyword phrases (stemmed token match; longer phrases score more). Students are routed to `own_standing` unless the question uses a broad word
(department, defaulters, faculty, placement, workload, feedback, all students); then the normal route applies and the role check returns 403.
Optionally Laya routes (`laya_router: true`); a Laya failure or an unknown label falls back to the keywords.

## 5. Preset questions (17)

| Id | Role | Question | Intent | Needs comparison |
|---|---|---|---|---|
| `dir-dropout` | director | Which students are at risk of dropping out, and what should we do about them? | `dropout_risk` | no |
| `dir-passrate` | director | Which department has the lowest pass rate and where should we run remedial classes? | `pass_rate` | yes |
| `dir-workload` | director | Are any faculty overloaded beyond the workload norms, and how should we rebalance? | `faculty_workload` | no |
| `dir-placement` | director | Which departments are below the placement target? | `placement` | yes |
| `dir-courses` | director | Which courses need an intervention because of low pass rates? | `course_intervention` | no |
| `dir-feedback` | director | Which faculty have low student feedback and need support? | `faculty_feedback` | no |
| `adm-defaulters` | admin | Who are the fee defaulters and what action should the accounts office take? | `fee_defaulters` | no |
| `adm-collection` | admin | How much fee is outstanding in each department? | `fee_collection` | yes |
| `adm-scholarship` | admin | Which students qualify for a scholarship but are not receiving one? | `scholarship` | no |
| `adm-workload` | admin | Which faculty are overloaded so we can plan the timetable and payroll? | `faculty_workload` | no |
| `prof-attendance` | professor (CSE) | Which of my department's students are below 75% attendance? | `attendance_risk` | no |
| `prof-backlogs` | professor (MECH) | Which students in my department will be detained because of backlogs? | `backlogs` | no |
| `prof-top` | professor (ECE) | Who are the top performers in my department that we should recognise? | `top_performers` | no |
| `prof-dropout` | professor (CIVIL) | Which students in my department are at risk of dropping out? | `dropout_risk` | no |
| `stu-attendance` | student | Am I at risk of being barred from the exams? | `own_standing` | no |
| `stu-fees` | student | Do I have a fee due or a scholarship I can apply for? | `own_standing` | no |
| `stu-promotion` | student | What do I need to do to stay eligible for promotion this year? | `own_standing` | no |

## 6. API

| Method and path | Purpose |
|---|---|
| `GET /api/usecases` | Every registered use case: id, title, blurb, roles, `meta` (labels, role requirements, `roles_are_simulated`), `groups`, `sample_users`, preset count |
| `GET /api/usecases/{id}/overview` | Headline stats by group (`chart.rows`, `chart.series`), totals, targets, `laya_installed` |
| `GET /api/usecases/{id}/questions` | Preset questions (`roles`, `questions[]` with role, text, dept, user_id, intent, needs_branch) |
| `GET /api/usecases/{id}/evaluation` | The measured results below, or 404 if not yet run |
| `POST /api/usecases/{id}/ask` | Run a question. Body: `question`, `role`, `dept?`, `user_id?`, `gate` (`jev`, `laya`, `baseline`), `laya_router?`, `phrase?` |

Status codes: 200 ok; 403 the role may not ask this; 404 unknown use case or no evaluation yet; 409 JEV model not trained; 422 bad input (unknown role,
missing `dept` or `user_id`, unknown student, short question, unroutable question, bad gate); 503 Laya requested but not installed.

Request:

```json
{"question": "Who are the fee defaulters and what action should the accounts office take?", "role": "admin", "gate": "jev"}
```

Response (trimmed; from a real run):

```json
{
  "intent": {"id": "fee_defaulters", "title": "Fee defaulters", "router": "rules"},
  "complete": true,
  "summary": "228 students have fees overdue by more than 30 days, 6,962,000 rupees in total. ...",
  "decisions": [{
    "action": "Withhold the hall ticket until dues are cleared or an installment plan is approved",
    "target": "104 students overdue more than 90 days", "count": 104,
    "owner": "Accounts office and Exams office", "priority": "Critical",
    "evidence_ids": ["S0453", "..."]
  }],
  "steps": ["BRANCH", "RETRIEVE", "COMPUTE", "STOP"],
  "metrics": {"decision_ms": 18.2, "coverage": 1.0, "computed": true},
  "advisory": "Advisory output from synthetic data. A person must review before acting."
}
```

## 7. Measured results

Script: `python -m jev_cot.lab.usecases.evaluate institution` writes `artifacts/lab/usecase_institution.json` (generated 2026-12-10T20:56:29+00:00, Laya 0.6.0).
Reference: each intent's computation run directly. **Correct decisions** means the gate's decisions equal the reference and, for comparison questions, so does its group breakdown.
**Expected path** means exactly RETRIEVE, COMPUTE, (BRANCH), STOP. 17 preset questions.

| Who decides | Correct decisions | Expected path | Mean steps | Median deciding | Mean min confidence |
|---|---|---|---|---|---|
| JEV | 88% | 65% | 3.24 | 2.361 ms | 83% |
| Laya (zero-shot gate) | 0% | 0% | 1 | 979.085 ms | 26% |
| Retrieve then stop | 0% | 0% | 2 | 0.0 ms | 100% |

JEV per intent (its action sequence on the preset question):

| Intent | JEV actions | Correct | Expected path |
|---|---|---|---|
| `attendance_risk` | RETRIEVE > COMPUTE > STOP | 100% | 100% |
| `backlogs` | RETRIEVE > COMPUTE > STOP | 100% | 100% |
| `course_intervention` | RETRIEVE > COMPUTE > STOP | 100% | 100% |
| `dropout_risk` | BRANCH > RETRIEVE > COMPUTE > STOP | 100% | 50% |
| `faculty_feedback` | RETRIEVE > COMPUTE > STOP | 100% | 100% |
| `faculty_workload` | BRANCH > RETRIEVE > COMPUTE > STOP | 100% | 50% |
| `fee_collection` | RETRIEVE > COMPUTE > STOP | 0% | 0% |
| `fee_defaulters` | BRANCH > RETRIEVE > COMPUTE > STOP | 100% | 0% |
| `own_standing` | RETRIEVE > COMPUTE > STOP | 100% | 100% |
| `pass_rate` | BRANCH > RETRIEVE > COMPUTE > STOP | 100% | 0% |
| `placement` | RETRIEVE > COMPUTE > STOP | 0% | 0% |
| `scholarship` | RETRIEVE > COMPUTE > STOP | 100% | 100% |
| `top_performers` | RETRIEVE > COMPUTE > STOP | 100% | 100% |

Question routing over 41 phrasings (presets plus paraphrases): keywords **98%**, Laya **88%**
(3 fell back to keywords; median 701.2 ms per call). Keyword miss: "Which subjects need remedial support?" routed to pass_rate (wanted course_intervention).

## 8. Limitations

| Limitation | Detail |
|---|---|
| JEV transfer is imperfect | Trained on five other domains. It missed the comparison step on `fee_collection`, `placement`, and sometimes starts with BRANCH before retrieving (expected path only 65%). It always ran the analysis (100% computed). |
| Laya is not a usable gate here | Zero-shot it stops at step one on every question, so it computes nothing (0% correct) and takes about 1 s per step. It routes questions reasonably, but worse than plain keywords. |
| The baseline is deliberately weak | "Retrieve then stop" is what a plain RAG pipeline does: it finds records but never aggregates, so it makes no decisions. It shows what the controller adds, not a tuned competitor. |
| Synthetic data, rule-based reference | The numbers describe agreement with our own rules on fake data, not real institutions. |
| Small evaluation | 17 questions, one run, deterministic data; no confidence intervals. |
| Retrieval is lexical | BM25 over short generated passages. Evidence is cited, but the decisions come from the aggregation, not from the retrieved text. |
| Roles are simulated | No authentication; the filtering is a demonstration. |
| Answer phrasing | Summaries are templated. `phrase: true` rewords them with a local LLM only if Ollama is running; Ollama is not installed here, so that path is covered only by a mocked test. |

## 9. Adding a use case

Create `usecases/<name>.py` that builds a `UseCase` (see `usecases/base.py`) and calls `register()`; add the name to the list in
`usecases/__init__.py`. Return `meta`, `groups`, `sample_users` and `chart` from the overview function and the generic API and UI pick it up.
Tests live in `tests/usecases/` (data tables in `cases.py`, fixtures in `conftest.py`, one module per concern).


---

# Marketing use case

Module `src/jev_cot/lab/usecases/marketing.py` (use case id `marketing`), data in `data/marketing/`, eval in `artifacts/lab/usecase_marketing.json`. All data is synthetic (seed 42, `random.Random(42)`). Money is in synthetic dollars. Active campaigns are those of months 10 to 12.

## M1. Data schema

| Table | Rows | Key columns |
|---|---|---|
| `campaigns` | 500 | campaign_id, channel (8), month 1-12, region (4), product_line (4), owner, agency (AG01-AG05 or none), status, budget, spend, impressions, clicks, conversions, revenue, cac, roas, brand_safety |
| `cohorts` | 72 | cohort_id, segment (6), month, channel, customers, churned_90d, churn_rate, avg_ltv |
| `ab_tests` | 14 | test_id, name, channel, control_n, control_conv, variant_n, variant_conv |
| `plan` | 104 | channel, month 1-13 (13 = next month), planned_budget, actual_spend |
| `owners` | 16 | owner_id, name, channel, skill (hidden driver of owner ROAS) |
| `agencies` | 5 | agency_id, name |
| `policies.txt` | 6 documents | budget reallocation, minimum ROAS, brand safety, test-and-learn, approval limits, retention |

## M2. Roles and access matrix

| Role | Scope parameter | Campaigns | Cohorts and segments | A/B tests, budget plan | Owner names and performance |
|---|---|---|---|---|---|
| `cmo` | optional channel | all | yes | yes | yes |
| `channel_manager` | `dept` = channel | own channel only | no | own channel | own channel |
| `analyst` | optional channel | aggregates only (owner and agency columns removed; no campaign passages) | yes | yes | no |
| `agency` | `user_id` = AG01..AG05 | only campaigns assigned to the agency | no | no | no |

Access is enforced twice: `scope()` filters the data and `visible()` filters passages before BM25 indexing. Policies are public. Unknown roles see nothing else (default deny).

## M3. Intents

| Intent | Computes | Roles |
|---|---|---|
| `pause_campaigns` | Active campaigns with spend of 2,000 or more and ROAS below 1.5 (Critical below 1.0) | cmo, channel_manager, agency |
| `brand_safety` | Active campaigns with score below 70; escalation when 3 or more in a channel | cmo, channel_manager, agency |
| `budget_realloc` | Channels below ROAS 1.5 give 15% of monthly budget to channels of ROAS 3.0 or more; approver by size | cmo, analyst |
| `scale_channel` | Channels with ROAS 3.0 or more, CAC at or below the median, spend within budget: +20% | cmo, analyst |
| `churn_retention` | Segments with 90-day churn of 25% or more; still-active customers in cohorts above 25% | cmo, analyst |
| `ab_test` | Pooled two-proportion z-test (SciPy-free): roll out, keep control, extend (under 1,000 per arm) or close | cmo, analyst, channel_manager |
| `spend_forecast` | Six-month least-squares trend for next month vs plan; flags channels more than 10% over | cmo, analyst, channel_manager |
| `owner_performance` | Owners below ROAS 1.5 (coach) and at 3.0 or more (share playbook) | cmo |
| `cac_outliers` | Active campaigns with CAC above twice the channel median | cmo, channel_manager, agency |
| `overspend_approval` | Active campaigns more than 10% over budget; CMO if overage above 10,000 dollars | cmo, channel_manager, agency |
| `region_mix` | Region and product-line combinations with blended ROAS below 2.0 | cmo, analyst |

## M4. Preset questions (22)

| Role | Questions |
|---|---|
| cmo (11) | pause below minimum ROAS; move budget from underperforming channels; channel to scale; segments churning; A/B significance; spend overrun forecast; owners needing coaching; brand-safety violations; overspend approvals; weakest region and product line; CAC outliers |
| channel_manager (4) | pause (search); CAC outliers (social); overrun forecast (video); A/B significance (email) |
| analyst (4) | reallocate budget; churn and retention; overrun forecast; weakest region and product |
| agency (3) | pause assigned campaigns; brand-safety; overspend approvals |

## M5. Measured results

Source: `scripts/eval_usecases_more.py` (run once; numbers from `artifacts/lab/usecase_marketing.json`). The reference is `Engine.reference`.

| Gate | Questions | Reached COMPUTE | Decisions equal reference | BRANCH done (of 10 needing it) | Full match | Mean steps | Mean decision ms |
|---|---|---|---|---|---|---|---|
| JEV | 22 | 22 | 22 | 3 | 15 (68.2%) | 3.32 | 1.79 |
| Baseline | 22 | 0 | 0 | 0 | 0 | 2.00 | 0.00 |
| Laya | 22 | 0 | 0 | 0 | 0 | 1.00 | 1518.8 |

Rule router: 22 of 22 preset questions and 29 of 29 paraphrases routed to the reference intent.

## M6. Limitations

| Limit | Detail |
|---|---|
| Synthetic | ROAS, churn and tests are generated from simple distributions; results show the mechanism, not market truth |
| Decisions are rules | Thresholds come from the policy documents; JEV only decides when to run the analysis and when to compare groups |
| JEV rarely branches | It compared groups in 3 of 10 questions that need it, so those answers are incomplete against the reference |
| Keyword router | Phrases outside the keyword lists are unroutable (the paraphrases tested are the ones written with the lists) |
| Roles simulated | The caller picks the role; there is no authentication |

---

# Healthcare use case

Module `src/jev_cot/lab/usecases/healthcare.py` (use case id `healthcare`), data in `data/healthcare/`, eval in `artifacts/lab/usecase_healthcare.json`.

> **Every output of this use case is operational decision support on synthetic data. It is not medical advice, not a diagnosis and not a substitute for clinical judgement.** The note is attached to every decision (`detail`), every headline and every stats block, and is a policy document in the corpus. No real person is described; names are fake ("Sample Patient 0042", "Dr. Sample CL07", "Samplecillin 250mg").

## H1. Data schema

| Table | Rows | Key columns |
|---|---|---|
| `patients` | 1,200 | patient_id, age_band, ward (8), diagnosis_group (22), status (inpatient or discharged), length_of_stay, discharge_days_ago, readmitted_30d, risk_score, pending_labs, oldest_pending_lab_hours, insurance, clinician_id, triage_level, wait_minutes, follow_up_call_done, clinical_note |
| `clinicians` | 40 | clinician_id, dept (ward), weekly_hours, shifts_per_week, patients_assigned |
| `beds` | 8 | ward, beds (286 in total) |
| `inventory` | 30 | drug_id, name, drug_class, primary_ward, stock, reorder_level, daily_usage, lead_time_days, unit_cost, expiry_days |
| `prescriptions` | 2,107 | rx_id, patient_id, ward, drug_id, daily_doses, status |
| `appointments` | 2,628 | appointment_id, patient_id, clinic, week (13 = upcoming), lead_days, reminder_sent, status |
| `policies.txt` | 8 documents | triage levels, readmission follow-up, bed occupancy, stock reorder, workload limits, no-show targets, length of stay and labs, use of this output |

## H2. Roles and access matrix

| Role | Scope parameter | Patient records and clinical notes | Clinicians | Appointments | Prescriptions | Pharmacy stock |
|---|---|---|---|---|---|---|
| `medical_director` | optional ward | all | all | all | all | all |
| `ward_nurse` | `dept` = ward | own ward only | own ward | own ward | own ward patients | no |
| `pharmacist` | none | no (no patients, no notes, no diagnoses) | no | no | all (patient id and drug only) | all |
| `patient` | `user_id` = P0001..P1200 | own record only | no | own | own | no |

## H3. Intents

| Intent | Computes | Roles |
|---|---|---|
| `readmission_followup` | Discharged within 30 days, no call yet: risk 0.6 or more (call in 48 h, visit in 7 d), 0.4 to 0.6 (call in 7 d) | director, nurse |
| `bed_occupancy` | Wards at 85% (amber), 92% (red), 100% (full capacity) | director, nurse |
| `drug_reorder` | Stock at or below reorder level; critical if days of cover are under lead time; quantity to lead time plus 14 days | pharmacist, director |
| `expiry_stock` | Stock with fewer than 30 days to expiry | pharmacist, director |
| `clinician_overload` | Patients above the ward limit (6 ICU, 7 Oncology, 9 General Medicine, 8 others) or over 52 hours | director, nurse |
| `noshow_targets` | Clinics above the 12% no-show target, reminders for upcoming visits without one, repeat no-shows | director, nurse |
| `pending_labs` | Inpatients with labs pending more than 24 hours | director, nurse |
| `triage_breaches` | Emergency patients who waited beyond the target of their triage level | director, nurse |
| `los_outliers` | Inpatients beyond 1.5 times the expected stay for the diagnosis group | director, nurse |
| `insurance_gap` | Uninsured or self-pay patients with risk 0.4 or more | director, nurse |
| `readmission_rate` | Wards whose 30-day readmission rate exceeds 12% | director, nurse |
| `polypharmacy` | Patients with 5 or more active prescriptions | pharmacist, director |
| `my_care` | A patient's own labs, follow-up call, appointments and prescriptions (role default) | patient |

## H4. Preset questions (21)

| Role | Questions |
|---|---|
| medical_director (10) | follow-up calls; wards over occupancy; drugs to reorder; clinician overload; no-show targets; readmission rate by ward; triage breaches; long stays; uninsured at risk; overdue labs |
| ward_nurse (5) | follow-up calls; own ward occupancy; overdue labs; clinician overload; triage breaches (Emergency) |
| pharmacist (3) | reorder; expiring stock; polypharmacy review |
| patient (3) | pending labs and appointments; expected follow-up call; appointments and prescriptions |

## H5. Measured results

Source: `scripts/eval_usecases_more.py` (numbers from `artifacts/lab/usecase_healthcare.json`).

| Gate | Questions | Reached COMPUTE | Decisions equal reference | BRANCH done (of 8 needing it) | Full match | Mean steps | Mean decision ms |
|---|---|---|---|---|---|---|---|
| JEV | 21 | 21 | 21 | 0 | 13 (61.9%) | 3.10 | 2.62 |
| Baseline | 21 | 0 | 0 | 0 | 0 | 2.00 | 0.00 |
| Laya | 21 | 0 | 0 | 0 | 0 | 1.00 | 1166.0 |

Rule router: 21 of 21 preset questions and 26 of 26 paraphrases routed to the reference intent.

## H6. Limitations

| Limit | Detail |
|---|---|
| Not medical advice | Operational scheduling, staffing, stock and follow-up support only; no diagnosis or treatment output |
| Synthetic | Risk scores come from a simple formula with noise; readmission flags are drawn from it, so the numbers are plausible, not clinical |
| JEV never branched here | 0 of 8 questions that need a ward comparison; those answers lack the comparison table |
| Pharmacist ward grouping | Drugs are grouped by `primary_ward` for BRANCH, a modelling choice |
| Roles simulated | The caller picks the role; there is no authentication |
