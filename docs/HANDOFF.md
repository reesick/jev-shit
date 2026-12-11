# JEV + Laya: handoff and decision log

> **Read this first if you are picking up this work.** It is the single source of truth for status,
> decisions, how to run and verify everything, and what is still open. Every agent that changes the
> system updates the relevant section **before** it finishes (see [Agent protocol](#9-agent-protocol)).

Last updated: 2026-12-11 · agent C (marketing, healthcare) after main session (Claude) · last pushed commit `f9539ba`

---

## 1. Goal

JEV is a **decision layer for LLMs**: a small calibrated XGBoost model that decides, step by step,
whether an assistant should `RETRIEVE`, `COMPUTE`, `BRANCH`, `CONTINUE` or `STOP`, in about 1 ms and
with an explanation. The current work adds:

| # | Deliverable | Source of the request |
|---|---|---|
| 1 | Laya (github.com/NandhaKishorM/laya) integrated as an opt-in gate and domain router | user |
| 2 | Edge-case tests that are modular, plus a JEV vs Laya benchmark | user |
| 3 | A working local dashboard, not a static report | user |
| 4 | Institution use case: a college with 1,000 students, RAG, role-based filtering, data-driven decisions | user spec (pasted) |
| 5 | Chrome extension (MV3) that turns a ChatGPT prompt into JEV decisions plus context, clearly marked as JEV, with a disclaimer | user spec |
| 6 | More data-driven use cases: marketing and healthcare (edtech exists already in Ask JEV) | user spec |
| 7 | This log, kept current so work can move to another agent | user |

## 2. Status at a glance

| Area | State | Owner | Where |
|---|---|---|---|
| Laya gate and domain router | ✅ done, pushed | main | `src/jev_cot/lab/laya_gate.py` |
| Laya edge-case tests (modular) | ✅ done, pushed | main | `tests/laya/` |
| JEV vs Laya benchmark | ✅ done, pushed | main | `scripts/laya_vs_jev.py`, `artifacts/lab/laya_vs_jev.json` |
| `trace_only` mode (controller runs without an LLM) | ✅ done, pushed | main | `src/jev_cot/lab/ask.py` |
| Laya Lab page (live JEV vs Laya on any question) | ✅ done, verified, pushed | main | `web/src/pages/LayaLab.tsx`, `POST /api/laya/compare` |
| Prompt Layer page (the extension flow, in the UI) | ✅ done, verified, pushed | main | `web/src/pages/PromptLayer.tsx` |
| Security fixes in the dashboard route | ✅ done, tested, pushed | main | `server.py`, `tests/server/` |
| Whole-system check | ✅ done | main | `scripts/verify_system.py` |
| Prompt API and Chrome extension | ✅ done by agent B, **independently verified by main**, pushed | agent B | `src/jev_cot/lab/prompt_api.py`, `extension/`, `tests/prompt/` |
| Institution use case | ✅ done, **independently verified by main**, pushed | agent A | `usecases/{base,institution,gates,evaluate,api,__init__}.py`, `web/src/pages/UseCases.tsx` (generic over every registered use case), `tests/usecases/` (116 tests), `data/institution/*.csv`, `artifacts/lab/usecase_institution.json`, `docs/USE-CASES.md` |
| Marketing and healthcare use cases | ✅ done by agent C, **independently verified by main**, pushed (registered by the existing `__init__.py` loop) | agent C (Sonnet) | `src/jev_cot/lab/usecases/{marketing,healthcare}.py`, `tests/usecases_more/` |
| Static Stronger-style report page | ⚠️ superseded by the real dashboard | main | `artifacts/lab/laya-dashboard/index.html` |
| Dashboard restyle (Stronger look), top loading bar, timing chip, System page, Research nav group | done, built, screenshot-verified (agent D, web only) | agent D | `web/src/{App.tsx,index.css,lib/lib.ts,components/ui.tsx,components/chrome.tsx,pages/System.tsx}`, all pages recoloured |

## 3. Repository and remotes

| Item | Value |
|---|---|
| Project root | `D:\jev-shit\Jev` |
| Push target | `origin` = `https://github.com/reesick/jev-shit.git`, branch `main` |
| Original repo | `upstream` = `Pragati-1-7/Jev`, **push disabled on purpose (never push there)** |
| History | All 46 original commits kept; new work goes on top as normal commits |
| Commit trailer | `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` |
| UI reference | `D:\jev-shit\stronger` (Stronger APK docs and screenshots); read only |
| Zip from user | `D:\jev-shit\JEV-Lab.zip` is a packaged copy of this project; it holds no extra use-case data |

## 4. Environment (this machine)

**The C: drive is full (about 0.2 GB free). Keep every cache on D:.**

```bash
export UV_CACHE_DIR=/d/tmp/uv-cache UV_PROJECT_ENVIRONMENT=/d/tmp/jev-venv UV_LINK_MODE=copy \
       TMP=/d/tmp TEMP=/d/tmp HF_HUB_CACHE=/d/tmp/hf
export npm_config_cache=D:/tmp/npm-cache          # for web builds
```

| Tool | Version or path |
|---|---|
| Python | 3.11 (uv-managed venv at `D:\tmp\jev-venv`) |
| Laya | 0.6.0, English checkpoint, about 808 MB in `D:\tmp\hf` |
| Node | 24 (`C:\nvm4w\nodejs`) |
| Edge (headless screenshots, extension end-to-end test) | `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` |
| LLM | Groq via `GROQ_API_KEY` in `.env` (default `openai/gpt-oss-120b`); Ollama **not installed** |

## 5. Run, test, verify

| Task | Command (from `D:\jev-shit\Jev`, with the env above) |
|---|---|
| Start the dashboard and API | `uv run --extra laya jev-lab --no-browser --host 127.0.0.1 --port 8000` → http://127.0.0.1:8000 |
| All tests | `uv run --extra dev python -m pytest -q` |
| Real-Laya tests (opt-in) | `JEV_TEST_REAL_LAYA=1 uv run --extra dev --extra laya python -m pytest -q tests/laya` |
| Extension browser tests (opt-in) | `JEV_TEST_E2E=1 uv run --extra dev python -m pytest -q tests/prompt` |
| Extension JS tests | `node --test extension/test/*.test.js` (a bare directory fails on Node 24) |
| Build the web UI | `cd web && npm ci && npm run build` (output in `web/dist`, served by the API) |
| Whole-system API check | `python scripts/verify_system.py --laya` (exit code = number of failed checks) |
| Switches | `.env`: `JEV_ENABLE_JEV`, `JEV_ENABLE_LAYA` (yes/no), `JEV_LLM_MODE` (live/template); restart the server after changing |
| Regression loop (everything, N rounds) | `uv run --extra dev python scripts/regression_loop.py --rounds 3` (server must be running) |
| Benchmark | `uv run --extra laya python scripts/laya_vs_jev.py` |
| Install the extension | `chrome://extensions` → Developer mode → Load unpacked → `extension/`; the server must be on port 8000 |

Restart the server after any backend change (`Stop-Process` on the port 8000 owner, then start again).

## 6. Architecture of the new parts

```
Browser (dashboard, React)            Chrome extension (MV3)
  Laya Lab · Prompt Layer · Use Cases   content script on chatgpt.com -> background worker
            │                                        │ (fetch to localhost only)
            ▼                                        ▼
FastAPI server (jev_cot.lab.server)  ───────────────────────────────────────────
  /api/laya/status, /api/laya/compare      -> ask(trace_only) with gate jev | laya
  /api/prompt/health, /api/prompt/decisions -> prompt_api.analyse -> ask(trace_only) per sub-question
  /api/usecases/...                        -> usecases.base.Engine over a registered UseCase
            │
            ├── JEV gate: LabJEV (XGBoost + calibration + TreeSHAP), about 1 ms per decision
            ├── Laya gate: LayaGate (optional, lazy import), about 0.6 to 1 s per decision on CPU
            └── Tools: BM25 retrieval, safe calculator, branch; no LLM needed in trace_only
```

| Module | Responsibility |
|---|---|
| `lab/laya_gate.py` | `LayaGate.decide(feats)` (same shape as JEV) and `detect_domain(q)`; clamps confidence, degrades to STOP or no domain on errors |
| `lab/ask.py` | Ask JEV engine; `trace_only=True` skips the LLM answer writer, and the calculator reads expressions from the question |
| `lab/prompt_api.py` | Splits a prompt into sub-questions, runs JEV on each, attaches relevant context, renders the exact block, redacts secrets, never logs prompt text |
| `lab/usecases/base.py` | Reusable engine: a `UseCase` spec (data, passages, access control, scope, intents, preset questions) and a controller loop with gate `jev`, `laya` or `baseline` |
| `lab/usecases/institution.py` | Seeded college: 6 departments, 1,000 students, faculty, admins, directors, policies; roles are director, admin, professor and student |
| `extension/` | `background.js` (all network calls), `content/` (button, preview, insertion), `popup/`, `options/`, `tools/pack.py` (zip) |

## 7. Decision log

Newest first. Each entry gives what was decided and why.

| Date | Decision | Why |
|---|---|---|
| 2026-12-11 | `.env` switches: `JEV_ENABLE_JEV=yes|no`, `JEV_ENABLE_LAYA=yes|no`, `JEV_LLM_MODE=live|template` (read in `lab/features.py`); a disabled part answers "switched off" (409/503), never a crash; the use-case `baseline` gate keeps working with JEV off | User asked for modular on/off control of each part |
| 2026-12-11 | Template mode answers every LLM prompt locally (gate rules, expression from the question, answer from cited passages + calculator, reword = pass-through); answers carry "(Template answer: the LLM is paused.)" | User asked to pause the LLM to save credits and test only our system |
| 2026-12-11 | `live` mode never falls back to templates: an LLM failure is a 502/503 error (tested) | User's explicit rule |
| 2026-12-11 | `/api/predict` rejects non-finite or abs(x) > 1e30 feature values with 422 | Found by the robustness suite: 1e300 overflowed XGBoost's float32 and returned 500 |
| 2026-12-11 | Laya's first predict is recorded as its load time (load + first inference), kept out of the call average | `Router()` is lazy; the old 0.7 ms load figure hid an ~11 s cold start |
| 2026-12-11 | UI shows round trip as max(client, server) | Throttled or virtual-time clocks under-report the client side |
| 2026-12-11 | Decision Lab offers only local (Ollama) models and explains why when none exist | Groq/template models cannot return token log-probabilities; it used to offer a model the API always refused |
| 2026-12-11 | Dashboard restyled in the user's Stronger style (agent D, Sonnet): black canvas, #1C1C1E cards, white accent, research pages collapsed, glass capsule nav on mobile, global loading bar, timing chip, System page | User request |
| 2026-12-11 | Restyle is token-driven: `@theme` remaps `jev` to white and the old emerald/rose/amber/sky/violet scales to green/red/orange/greys; page hex colours were mapped to white/greys (orange only for ESCALATE) | Restyled 14 pages without rewriting each one; semantic colours now mean state only. Downside: some chart series are distinguished by grey shade plus labels |
| 2026-12-11 | Navigation: product pages first, 7 research pages under one collapsible "Research" group, System at the bottom; default page is Use Cases (was Overview); mobile uses a floating glass capsule (4 product tabs + More sheet) with a sliding lens | User request. More sheet keeps every page reachable without a 13-tab bar |
| 2026-12-11 | `api()` keeps an in-flight store and the last 20 calls (client time + `X-Response-Time-Ms`, `Server-Timing`, received/responded headers); `api(path, body, {quiet:true})` skips tracking | Drives the top bar, the timing chip and the System page. Model-status polling is quiet so it does not flash the bar or fill the call list. Missing headers degrade to "server timing unavailable" |
| 2026-12-11 | Loading label is shown only after 150 ms; the bar completes to 100% then fades; `prefers-reduced-motion` removes shimmer and width easing (framer `MotionConfig reducedMotion="user"`) | Avoids flicker on fast calls; accessibility |
| 2026-12-11 | LLM selector order comes from `llmInfo(health)`: Groq 70B, other Groq, local 70B, rest; falls back to `health.ollama`. Race defaults to the first real model, Simulated stays as the last option | Spec item 6. The backend currently offers only `groq/openai/gpt-oss-120b`, so that is what shows (see backend decision above) |
| 2026-12-11 | Server timestamps without a timezone are interpreted as UTC or local, whichever is closer to the client clock | Chip shows local time; avoids a wrong offset if the backend sends naive times |
| 2026-12-11 | All LLM calls go through `lab/llm.py`: `auto` = Groq when `GROQ_API_KEY` is set, else Ollama; the key lives only in the git-ignored `.env` | One place to switch providers; Ollama is not installed here. The user pasted the key in chat, so it should be rotated |
| 2026-12-11 | Default Groq model is `openai/gpt-oss-120b` (`JEV_GROQ_MODEL`), **not Llama 70B** | The user asked for Llama 70B, but Groq's `/openai/v1/models` for this key lists no Llama chat model (only prompt-guard); `llama-3.3-70b-versatile` returned 404. gpt-oss-120b is the largest general model offered |
| 2026-12-11 | Reasoning models (gpt-oss) get `reasoning_effort: low`, `include_reasoning: false` and +256 tokens | Hidden reasoning counts against `max_tokens`: the 6-token gate call came back empty. With low effort a gate call is about 35 tokens and 0.4 s |
| 2026-12-11 | gpt-oss citations `【1†L1】` are rewritten to `[1]` | Matches the app's citation convention and the reference scorer |
| 2026-12-11 | Decision Lab refuses Groq models (422) | It scores options with Ollama token log-probabilities, which Groq does not return |
| 2026-12-11 | Every `/api` response carries `X-Response-Time-Ms`, `X-Request-Received-At`, `X-Responded-At` and `Server-Timing` (app, model_load, gate, router, llm); `GET /api/models/status` reports load time, calls and average latency | User asked for timing in/out and model loading; headers are generic, so no endpoint changes were needed. Per-request timings use a context variable |
| 2026-12-11 | The console errors the user pasted are **not ours and not CORS**: `chrome-extension://kbfnbcaeplbcioakkpcpgfkobkghlhen` is Grammarly failing to load its own stylesheet | Nothing to fix in JEV; the regression loop checks our own origin for console errors |
| 2026-12-11 | `scripts/regression_loop.py` runs pytest, extension JS, build, API, all pages (console errors from our origin) and a live LLM call for N rounds | User asked for a regression loop; reports stable/flaky/fail. Its console detector was validated with planted errors before trusting it |
| 2026-12-11 | `.gitattributes` forces LF for `data/**/*.csv` and `data/**/*.txt`, and the CSV determinism tests compare with line endings normalised | A clean checkout on Windows (`core.autocrlf=true`) rewrote the CSVs with CRLF and failed `test_committed_csvs_match_generator`; caught by main's clean-worktree check |
| 2026-12-11 | A refused department (`scope_note` starting "Ignored") is shown as an amber banner in the Use Cases result, not a subtitle | A CSE professor asking about ECE got CSE numbers with only a small note: no data leaked, but the answer read as if it were about ECE |
| 2026-12-11 | Use-case routes are generic: `/api/usecases/{id}/overview|questions|evaluation|ask`; the UI reads roles, groups and sample users from `GET /api/usecases`. Per-use-case metadata lives in the overview payload (`meta`, `groups`, `sample_users`, `chart`), not in `base.py` | Marketing and healthcare plug in without touching `base.py`, `api.py` or `web/`; the public interface of `base.py` stayed unchanged |
| 2026-12-11 | `usecases/__init__.py` imports `institution`, `marketing`, `healthcare` (skips a module that does not exist yet, raises if one is broken) | Registration happens at server start, and a broken module fails loudly instead of silently disappearing |
| 2026-12-11 | `institution.scope()` fails closed: unknown role raises `UseCaseError`; the director view is an explicit `elif` | Coordinator hardening request; before this an unknown role with no dept fell through to the full dataset |
| 2026-12-11 | Roles are simulated and stated as such in the docs and in a banner in the UI | No authentication exists; the demo shows filtering by role, not security |
| 2026-12-11 | Evaluation reference is rule-based: each intent's computation run directly. A gate run is "correct" when its decisions (and, for comparison questions, its group breakdown) equal that reference | Decisions come from deterministic aggregation, so the only thing a gate can get wrong is whether it ran the analysis and the comparison. This isolates the gate's contribution |
| 2026-12-11 | Baseline is "retrieve once, then stop" and scores 0% by construction | It stands for plain RAG (finds records, never aggregates). Reported as such, not as a tuned competitor |
| 2026-12-11 | Routing is keyword rules first; Laya routing is opt-in (`laya_router`) with fallback to the rules on any error or unknown label; students default to `own_standing` unless the question has a broad word | Measured: rules 97.6% vs Laya 87.8% on 41 phrasings. A Laya failure must never fail a request; a Laya label still goes through the role check (tested) |
| 2026-12-11 | Access control is applied before indexing: one BM25 index per (role, dept, user) built only from visible passages; the data scope also projects columns (admin has no attendance or backlogs, professor has no fees) | A hidden passage is never scored, returned or counted in idf; two independent layers (columns and passages) |
| 2026-12-11 | Passage kinds: `policy`, `dept_summary`, `dept_fees`, `student_academic`, `student_admin`, `faculty_admin`, `course`; each student has two passages | Lets admin see fees and scholarships but not grades, and professors see grades but not fees |
| 2026-12-11 | Intents (13): attendance_risk, dropout_risk, fee_defaulters, fee_collection, scholarship, pass_rate, faculty_workload, faculty_feedback, placement, backlogs, course_intervention, top_performers, own_standing | Each maps to a policy in the corpus and a deterministic computation that returns decisions with owner, priority, count and evidence ids |
| 2026-12-11 | Data schema: 6 departments, 1,000 students, 60 faculty, 15 admins, 3 directors, 40 courses, 2 semesters of results, 6 policy documents; seed 42; names are "Sample ..."; some students deliberately eligible-but-not-receiving a scholarship | Obviously fake data (no PII), deterministic CSV export checked by a test, and enough signal for every intent to return something |
| 2026-12-11 | Confidence shown per run is the minimum gate confidence over its steps, not a per-decision probability | Decisions are rule outputs; only the controller's choices have a calibrated probability |
| 2026-12-11 | Optional LLM phrasing (`phrase: true`) is a no-op unless Ollama is up | Spec asked for it; everything else works without an LLM |
| 2026-12-11 | Marketing and healthcare: roles map onto `Ctx` as `dept` = channel or ward and `user_id` = agency or patient id | `Ctx` has only role, dept, user_id; no change to `base.py` needed (agent C) |
| 2026-12-11 | Analyst scope drops `owner` and `agency` columns and sees no campaign passages | Spec: aggregates only, no individual owner performance (agent C) |
| 2026-12-11 | Pharmacist scope has no patients, clinicians or appointments; prescription passages carry patient id and drug only | Spec: no clinical notes; diagnoses never reach the pharmacist (agent C) |
| 2026-12-11 | Healthcare note is added by one wrapper (`_with_note`) to every decision detail, headline and stats | Guarantees the "not medical advice" note cannot be forgotten by a new intent (agent C) |
| 2026-12-11 | Healthcare thresholds live in the policy text and constants (occupancy 85/92/100%, no-show 12%, readmission 12%, risk 0.4/0.6) | Decisions must be traceable to a policy passage (agent C) |
| 2026-12-11 | Per-ward `dept_views` for BRANCH; pharmacist groups drugs by `primary_ward` | One view type for every role (agent C) |
| 2026-12-11 | A/B test uses a pooled two-proportion z-test with `math.erfc`, 1,000 per arm minimum, lift 5% | Deterministic, no SciPy, matches the test-and-learn policy (agent C) |
| 2026-12-11 | Forecast is a six-month least-squares trend vs next-month plan (+10% tolerance) | Simple, auditable, deterministic (agent C) |
| 2026-12-11 | `eval_usecases_more.py` counts a question as full match only if decisions equal the reference and, when needed, BRANCH rows equal the reference rows | Honest: JEV that skips BRANCH is incomplete (agent C) |
| 2026-12-11 | Subagents are **Sonnet only**: non-fork Agent calls with `model: "sonnet"` | User instruction. Forks inherit the parent model and ignore overrides |
| 2026-12-11 | Prompt context keeps passages at 0.4 × the top score per sub-question, and tied domain routing follows the whole prompt's domain | A cut-off across the whole prompt drops good context; a routing tie (education vs finance at 3.704) caused the irrelevant passage (agent B) |
| 2026-12-11 | Extension shortcut is Alt+Shift+J | Chrome reserves Ctrl+Shift+J for DevTools |
| 2026-12-11 | The extension calls the server only from its background worker | Content scripts on chatgpt.com cannot reach localhost because of CORS and Private Network Access |
| 2026-12-11 | Roles in the use cases are **simulated** (the caller picks one, with no authentication) | The demo shows data filtering by role, not security; access control is still enforced inside retrieval, and `scope()` must fail closed |
| 2026-12-11 | Demo questions only use topics the knowledge base covers | It has no dengue passages; JEV correctly reports "no evidence", so dengue was a misleading demo |
| 2026-12-11 | SPA route serves files only inside `web/dist`, and unknown `/api/*` paths return a JSON 404 | **Security:** `%2e%2e/` paths read any file on disk (verified by reading `pyproject.toml`); the Docker setup exposes the port |
| 2026-12-11 | `trace_only` mode added to `ask()` | Ollama is not installed; the decision path (gate plus tools) does not need an LLM, so the use cases can run live |
| 2026-12-11 | The real React dashboard is the product UI; the claude.ai artifact and the static Stronger page are not | User wants a working local dashboard, not a report |
| 2026-12-11 | Laya is **a router, not the gate** | Measured: domain routing 61.9% vs BM25 47.6% on 21 cases; action agreement with JEV 0/15 (it only answers STOP or CONTINUE, at 0.23 to 0.29 confidence); about 1,000× slower (0.9 ms vs 920 ms) |
| 2026-12-11 | Laya confidence uses `answer_confidence` (max p), not `confidence` | Laya's `confidence` is a normalised entropy; its docs gate on max p |
| 2026-12-11 | Laya is an optional extra (`uv sync --extra laya`) with a lazy import | It pulls torch and transformers 5.x plus about 1 GB of weights; default installs stay unchanged |
| 2026-12-11 | Push to `reesick/jev-shit` and keep the original history; disable pushes to `Pragati-1-7/Jev` | User instruction |
| 2026-12-11 | All caches and venvs on D: | C: is full; the first install failed with "not enough space" |

## 8. Verification log

| Date | Check | Result |
|---|---|---|
| 2026-12-11 | Robustness suite `tests/server/test_api_robustness.py` (hostile text, malformed JSON, bad params, path-like ids, huge numbers, wrong methods on every endpoint; LLM in template mode) | 139 passed after fixing the one real 500 it found (predict overflow) |
| 2026-12-11 | Full pytest, final | 842 passed, 15 skipped, 0 failed |
| 2026-12-11 | `regression_loop.py --rounds 2 --quick`, template mode (zero LLM credits) | pytest, node, build, api 22/22, 14 pages with no console errors from our code, LLM path: stable pass every round |
| 2026-12-11 | Screenshots: Use Cases desktop + 500 px, Decision Lab, System, Ask JEV | Stronger style renders; switches and paused LLM shown; Decision Lab explains the local-model requirement |
| 2026-12-11 | Agent D: `npm run build` (Vite, no type-check; no tsconfig) | OK, repeated after each change |
| 2026-12-11 | Agent D: headless Edge over CDP (`D:	mp\shot.mjs`), width 1400 and 430, pages usecases, prompt, ask, laya, decide, race, overview, results, frontier, calibration, explain, ablations, method, system | All render; no console errors from our code (extension errors filtered); no horizontal overflow at 430 after fixes (found and fixed: Overview and Ablations grids, Results Segmented, wide tables now scroll inside their card). 1400 shots reviewed for most pages; calibration, explain, ablations, method were reviewed at 1400 only in the first pass |
| 2026-12-11 | Agent D: real Ask JEV run (Groq) with a click, screenshots at 0.8 s and 9 s | Top bar animated, chip "GPT-OSS 120B writing 0.5s"; after: "in 03:05:15.290 -> out 03:05:16.752 · 1465 ms (server 1462, LLM 1455)". Headers read correctly from the live backend |
| 2026-12-11 | Agent D: System page against the live backend | LLM Ready/Groq; JEV, Groq LLM and Laya rows with load, calls, avg, last used; recent calls listed with in/out times. The 404 "unavailable" path was not exercised (endpoint exists) |
| 2026-12-11 | Agent D: mobile More sheet opened by script | Lists Decision Lab, Live Race, Research pages, System |
| 2026-12-11 | Live Groq (gpt-oss-120b), Ask JEV on the urea question | JEV gate: RETRIEVE, RETRIEVE, COMPUTE, STOP; 2 LLM calls; deciding 7 ms; total 1.8 s; calculator 120 / 0.46 = 260.87; answer correct, reference score 1.0. LLM gate: 5 LLM calls, deciding 1,402 ms, total 2.7 s |
| 2026-12-11 | `tests/llm/` (provider routing, Groq request shape, error mapping, key never leaked, reasoning params, citation cleanup, timing headers, models status) | 22 passed (network mocked; no real key used) |
| 2026-12-11 | Key scan of staged content before commit | Only the fake test key `gsk_test_not_a_real_key`; `.env` is git-ignored |
| 2026-12-11 | `regression_loop.py --rounds 1 --skip-build` | pytest 680 passed; node pass; api 22/22; 14 pages render with no console errors from our code; live LLM call with `llm;dur=` in Server-Timing |
| 2026-12-11 | Console-error detector validation | Planted `console.error` and an uncaught exception were both caught; a clean page with a warning passed. (A first version silently missed errors; it was fixed before the page check was trusted) |
| 2026-12-11 | **Main, independent cross-check of decisions against the raw CSVs** (live API on port 8000) | Institution attendance: API 309 warn + 150 escalate, CSV 309 + 150 ✅. Marketing pause (active, spend ≥ 2,000, ROAS < 1.5): API 21 + 21, CSV 42 ✅. Healthcare occupancy: API 1 / 2 / 2 wards, computed from inpatients ÷ beds 1 / 2 / 2 ✅ (Emergency 106%) |
| 2026-12-11 | Main, access control probed through the live API | Professor CSE asking about ECE: only CSE rows (63 / 22 = CSE counts, not ECE 61 / 20), scope note returned ✅; student asking fee defaulters: refused ✅; unknown role: 422 ✅; student without id: 422 ✅ |
| 2026-12-11 | Main, clean checkout of pushed commit `d359da7` in a separate worktree | 451 passed, **1 failed** (CRLF checkout broke the CSV byte comparison) → fixed with `.gitattributes` and normalised digests |
| 2026-12-11 | Main, full suite after all three agents and the fixes | 658 passed, 15 skipped, 0 failed |
| 2026-12-11 | Data realism note (main) | 459 of 1,000 synthetic students (46%) are under 75% attendance: fine for a demo of the mechanism, high for a real college |
| 2026-12-11 | Agent C: `tests/usecases_more` (data determinism, access control, intents, engine with baseline and jev) | 206 passed; full suite 658 passed, 15 skipped, 0 failed |
| 2026-12-11 | Agent C: `scripts/eval_usecases_more.py`, marketing (22 questions, `artifacts/lab/usecase_marketing.json`) | JEV: 22/22 reached COMPUTE and equal the reference, BRANCH 3 of 10 needed, full match 15/22 (68.2%), 3.32 steps, 1.79 ms per run of decisions. Baseline: 0/22. Laya: 0/22, 1,519 ms. Router 22/22 preset, 29/29 paraphrases |
| 2026-12-11 | Agent C: same script, healthcare (21 questions, `artifacts/lab/usecase_healthcare.json`) | JEV: 21/21 reached COMPUTE and equal the reference, BRANCH 0 of 8 needed, full match 13/21 (61.9%), 3.10 steps, 2.62 ms. Baseline: 0/21. Laya: 0/21, 1,166 ms. Router 21/21 preset, 26/26 paraphrases |
| 2026-12-11 | Main re-verified agent B independently, with the server restarted on the latest code | `tests/prompt` + `tests/server`: 56 passed, 3 skipped; extension end-to-end in headless Edge: 3/3; JS: 12/12; `verify_system.py`: **21/21** (prompt routes now live) |
| 2026-12-11 | Full pytest, after agent B finished | 452 passed, 15 skipped, 0 failed (agent B's report; one earlier failure did not repeat, probably in-progress work from another agent) |
| 2026-12-11 | `verify_system.py --laya` against the live server | 18/22 before the prompt and use-case routes existed; the 4 failures were those routes. **Re-run after all agents finish.** |
| 2026-12-11 | Path traversal `/%2e%2e/%2e%2e/pyproject.toml` | Before: file contents served. After: dashboard HTML. Regression tests in `tests/server/` |
| 2026-12-11 | Live `POST /api/laya/compare` (EMI question) | Both routers chose finance; JEV took RETRIEVE, RETRIEVE, COMPUTE, STOP to 89% coverage in 7 ms; Laya stopped at once with 0% coverage in 906 ms |
| 2026-12-11 | Live `POST /api/prompt/decisions` | Split into sub-questions, secrets redacted (`api_key=[redacted]`), disclaimer present, block rendered |
| 2026-12-11 | Headless Edge screenshots | Laya Lab and Prompt Layer render with live data |
| 2026-12-11 | Extension end-to-end (agent B) | 3/3 pass in headless Edge with the real extension, against a **mock** composer. Real chatgpt.com is **not tested** (needs a login) |
| 2026-12-11 | Review of institution access control (main) | `visible()` is default-deny and `Engine.ask` rejects unknown roles. `scope()` falls through to the director view for unknown roles, so a fail-closed fix was requested from agent A |
| 2026-12-11 | Full pytest after the institution work (agent A) | 452 passed, 15 skipped, 0 failed (53 s) |
| 2026-12-11 | `tests/usecases/` alone | 116 passed: data (14), access control (20), decision engine (53), API (29); includes the fail-closed `scope()` test |
| 2026-12-11 | `python -m jev_cot.lab.usecases.evaluate institution` (Laya 0.6.0, 17 preset questions, 41 phrasings) | JEV 88% correct decisions (15/17), 65% expected path, 3.24 steps, 2.36 ms median; Laya as gate 0% (stops at step 1), 979 ms median; baseline 0%. Routing: keywords 97.6%, Laya 87.8%. JEV missed the comparison on `fee_collection` and `placement`. File: `artifacts/lab/usecase_institution.json` |
| 2026-12-11 | Live server on port 8011 (not 8000) | `GET /api/usecases` listed institution (17 presets) and marketing (22); admin fee question returned 2 decisions (104 hall-ticket blocks, 124 reminders); professor asking about fees got 403; Laya gate with Laya router ran (stopped at step 1, `complete: false`) |
| 2026-12-11 | Headless Edge driven over CDP on the built page | Use Cases page rendered the department chart, role switcher, decisions, step trace, comparison chart and the measured table, with no console errors. Not tested: the Laya radio, Student role flow and mobile width in the browser |
| 2026-12-11 | Web build | `npm run build` OK (Vite does not type-check; the project has no tsconfig) |

## 9. Agent protocol

1. Read this file and §5 before starting. Use the env vars in §4 every time.
2. Stay inside your assigned files (see §2 and §10). Never edit another owner's files; message the main session instead.
3. Never stop the server on port 8000; use your own port (8011 to 8019) and stop only that one.
4. Never commit, push or change remotes. The main session commits after verifying.
5. Never invent numbers. Every metric in docs or the UI comes from a script that was run, and names that script.
6. **Before you finish, update this file:** your row in §2, new rows in §7 (decisions and why) and §8 (what you verified and the real result), and your open items in §10. Keep it concise and in tables.
7. Your final report states test counts, what was not tested, and any limitations.

## 10. Open work

| # | Item | Owner | Notes |
|---|---|---|---|
| 1 | ~~Institution use case, generic routes, use-case switcher, fail-closed `scope()`~~ | agent A | **Done.** `base.py` public interface unchanged |
| 2 | ~~Marketing and healthcare registration~~ **Done**: `usecases/__init__.py` already imports all three modules in a loop; verified live (`GET /api/usecases` lists all three) | main | `data/marketing/`, `data/healthcare/` are generated by `python -m jev_cot.lab.usecases.marketing` (and `.healthcare`) |
| 2a | JEV did not BRANCH in 7 of 10 marketing and 8 of 8 healthcare questions that need a group comparison; consider retraining or adding a feature | open | Real numbers in the two `usecase_*.json` files |
| 2b | `base.py` gaps worked around: `Ctx` has no channel or agency field (used `dept`/`user_id`); `Engine.ask` narrows only for roles named `director`/`admin`, so `cmo` and `medical_director` are not narrowed by a named channel or ward; BRANCH for a use case with one group per role returns nothing to compare | agent A | Optional: make the narrowing role list a `UseCase` field |
| 3 | ~~Verify agents A, B, C; full suite; commit and push~~ **Done** (see §8) | main | |
| 4 | Try the extension on real chatgpt.com (needs the user's login) | user | Selectors live in `extension/content/selectors.js` |
| 5 | Optional: install Ollama (`ollama pull llama3.2:3b`) to enable answer writing in Ask JEV and the Decision Lab | user | Everything else works without it |
| 6 | Known JEV limit: `LabJEV.decide({})` raises `KeyError` on missing feature keys | open | Recorded by a test; not changed |
| 8 | JEV transfers imperfectly to the institution tasks (88% correct decisions, 65% expected path): it skips the comparison on `fee_collection` and `placement` and sometimes opens with BRANCH | open | Options: retrain with institution-style tasks, or add a rule that forces BRANCH when `needs_branch`. Not changed on purpose, so the measurement stays honest |
| 9 | Laya is unusable as the step gate zero-shot (stops at step 1 on every question); would need `agent.fit` on labelled trajectories | open | It is a reasonable but worse router than keywords (87.8% vs 97.6%) |
| 10 | `phrase: true` (LLM rewording) is only tested with a mock; needs Ollama to verify | user | |
| 11 | UI is verified with a headless browser for the main flow only; no frontend unit tests exist in the project | open | Student role, Laya radio and phone width were not exercised in a browser |
| 12 | Evaluation is small (17 questions, one run, no intervals) on synthetic data against our own rule-based reference | open | State this whenever the numbers are quoted |
| 7 | The claude.ai artifacts (`Kj6co3cTxTo3viugQiUspg` and the empty `6Zn9aEiUYaxH8A6QJMFpgJ`) are superseded | user | Delete only if the user asks |
| 13 | UI: not verified: reduced-motion behaviour (coded, not toggled in a browser); the 404 path of `/api/models/status`; Race and Decision Lab runs (only their idle state was screenshotted); Decision Lab 422 for Groq models is shown as a raw error; no type-check exists | open | Decision Lab should preferably hide Groq models since the backend refuses them |
| 14 | `/api/health` took about 4 s on first load (backend, while models load); the UI shows "Checking system" meanwhile | open | Backend owner |
