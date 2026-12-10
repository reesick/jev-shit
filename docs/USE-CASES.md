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
