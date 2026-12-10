# JEV + Laya: handoff and decision log

> **Read this first if you are picking up this work.** It is the single source of truth for status,
> decisions, how to run and verify everything, and what is still open. Every agent that changes the
> system updates the relevant section **before** it finishes (see [Agent protocol](#9-agent-protocol)).

Last updated: 2026-12-11 · main session (Claude) · last pushed commit `f9539ba`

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
| `trace_only` mode (controller runs without an LLM) | ✅ done, not pushed | main | `src/jev_cot/lab/ask.py` |
| Laya Lab page (live JEV vs Laya on any question) | ✅ done, verified, not pushed | main | `web/src/pages/LayaLab.tsx`, `POST /api/laya/compare` |
| Prompt Layer page (the extension flow, in the UI) | ✅ done, verified, not pushed | main | `web/src/pages/PromptLayer.tsx` |
| Security fixes in the dashboard route | ✅ done, tested, not pushed | main | `server.py`, `tests/server/` |
| Whole-system check | ✅ done | main | `scripts/verify_system.py` |
| Prompt API and Chrome extension | ✅ done by agent B, under review | agent B | `src/jev_cot/lab/prompt_api.py`, `extension/`, `tests/prompt/` |
| Institution use case | 🔄 in progress | agent A | `src/jev_cot/lab/usecases/{base,institution,api}.py`, `web/src/pages/UseCases.tsx`, `tests/usecases/` |
| Marketing and healthcare use cases | 🔄 in progress | agent C (Sonnet) | `src/jev_cot/lab/usecases/{marketing,healthcare}.py`, `tests/usecases_more/` |
| Static Stronger-style report page | ⚠️ superseded by the real dashboard | main | `artifacts/lab/laya-dashboard/index.html` |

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
| Ollama | **not installed**; anything that writes answers with an LLM returns 503, which is expected |

## 5. Run, test, verify

| Task | Command (from `D:\jev-shit\Jev`, with the env above) |
|---|---|
| Start the dashboard and API | `uv run --extra laya jev-lab --no-browser --host 127.0.0.1 --port 8000` → http://127.0.0.1:8000 |
| All tests | `uv run --extra dev python -m pytest -q` |
| Real-Laya tests (opt-in) | `JEV_TEST_REAL_LAYA=1 uv run --extra dev --extra laya python -m pytest -q tests/laya` |
| Extension browser tests (opt-in) | `JEV_TEST_E2E=1 uv run --extra dev python -m pytest -q tests/prompt` |
| Extension JS tests | `node --test extension/test/` |
| Build the web UI | `cd web && npm ci && npm run build` (output in `web/dist`, served by the API) |
| Whole-system API check | `python scripts/verify_system.py --laya` (exit code = number of failed checks) |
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
| 2026-12-11 | Full pytest, after agent B finished | 452 passed, 15 skipped, 0 failed (agent B's report; one earlier failure did not repeat, probably in-progress work from another agent) |
| 2026-12-11 | `verify_system.py --laya` against the live server | 18/22 before the prompt and use-case routes existed; the 4 failures were those routes. **Re-run after all agents finish.** |
| 2026-12-11 | Path traversal `/%2e%2e/%2e%2e/pyproject.toml` | Before: file contents served. After: dashboard HTML. Regression tests in `tests/server/` |
| 2026-12-11 | Live `POST /api/laya/compare` (EMI question) | Both routers chose finance; JEV took RETRIEVE, RETRIEVE, COMPUTE, STOP to 89% coverage in 7 ms; Laya stopped at once with 0% coverage in 906 ms |
| 2026-12-11 | Live `POST /api/prompt/decisions` | Split into sub-questions, secrets redacted (`api_key=[redacted]`), disclaimer present, block rendered |
| 2026-12-11 | Headless Edge screenshots | Laya Lab and Prompt Layer render with live data |
| 2026-12-11 | Extension end-to-end (agent B) | 3/3 pass in headless Edge with the real extension, against a **mock** composer. Real chatgpt.com is **not tested** (needs a login) |
| 2026-12-11 | Review of institution access control (main) | `visible()` is default-deny and `Engine.ask` rejects unknown roles. `scope()` falls through to the director view for unknown roles, so a fail-closed fix was requested from agent A |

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
| 1 | Finish the institution use case, generic `/api/usecases/{id}/...` routes, use-case switcher in `UseCases.tsx`, fail-closed `scope()` | agent A | Keep `base.py`'s interface stable |
| 2 | Marketing and healthcare use cases with access-control tests and a measured eval | agent C | Needs `usecases/__init__.py` to import the modules (agent A or main) |
| 3 | Verify everything from agents A, B and C, run the full suite, `verify_system.py`, the web build and screenshots, then commit and push | main | Then update §2 and §8 |
| 4 | Try the extension on real chatgpt.com (needs the user's login) | user | Selectors live in `extension/content/selectors.js` |
| 5 | Optional: install Ollama (`ollama pull llama3.2:3b`) to enable answer writing in Ask JEV and the Decision Lab | user | Everything else works without it |
| 6 | Known JEV limit: `LabJEV.decide({})` raises `KeyError` on missing feature keys | open | Recorded by a test; not changed |
| 7 | The claude.ai artifacts (`Kj6co3cTxTo3viugQiUspg` and the empty `6Zn9aEiUYaxH8A6QJMFpgJ`) are superseded | user | Delete only if the user asks |
