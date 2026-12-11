"""
jev_cot.lab.usecases.base
=========================
A small reusable engine that turns a *question over organisational data* into concrete
**decisions**, with JEV (or Laya, or a naive baseline) deciding each controller step.

A new use case (marketing, healthcare, ...) only has to provide a :class:`UseCase`:

* ``build_data(seed)``       deterministic synthetic dataset (any object)
* ``passages(data)``         ``(passages, meta)``: the text the RAG layer indexes, plus per-passage
                             metadata (``kind``, ``dept``, ``owner`` ...) used for access control
* ``visible(meta, ctx)``     may this caller see this passage?  (enforced inside retrieval)
* ``scope(data, ctx)``       a role-scoped *view* of the data; intents only ever see the view
* ``dept_views(scope)``      one view per group (department, campaign ...), used by BRANCH
* ``intents``                the decision types: keywords for routing, allowed roles, and a
                             deterministic ``compute(scope, ctx) -> Result``
* ``questions(data)``        preset questions (role, text, expected intent)

The controller loop is the one Ask JEV uses: build the 15 live features, let the gate pick
RETRIEVE / COMPUTE / BRANCH / CONTINUE / STOP, run the tool, repeat. The gate is the only thing
that changes between JEV, Laya and the baseline.

Nothing here needs an LLM. Answers are templated from computed results.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any

from jev_cot.lab.ask import BM25, Passage, toks

ACTIONS = ("RETRIEVE", "COMPUTE", "BRANCH", "CONTINUE", "STOP")
MAX_STEPS = 8
MAX_NO_PROGRESS = 3
GATES = ("jev", "laya", "baseline")


# ── errors the API maps to HTTP status codes ─────────────────────────────────
class UseCaseError(ValueError):
    """Bad input (HTTP 422)."""


class Forbidden(UseCaseError):
    """The caller's role may not ask this (HTTP 403)."""


class Unroutable(UseCaseError):
    """The question maps to no decision type (HTTP 422)."""


# ── data classes ─────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Ctx:
    """Who is asking. ``dept`` narrows director/admin and fixes professors; ``user_id`` fixes students."""

    role: str
    dept: str | None = None
    user_id: str | None = None


@dataclass
class Decision:
    """One concrete recommendation. ``count`` records support it; ``evidence_ids`` are record ids."""

    action: str  # what to do
    target: str  # for whom
    count: int  # how many records
    owner: str  # who should act
    priority: str  # Critical | High | Medium | Low
    detail: str = ""
    evidence_ids: list[str] = field(default_factory=list)

    def signature(self) -> tuple[str, int]:
        return (self.action, self.count)


@dataclass
class Result:
    """Output of one intent's deterministic computation."""

    headline: str
    decisions: list[Decision]
    metric: float = 0.0  # one number per group, used by BRANCH to compare groups
    metric_label: str = ""
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Intent:
    id: str
    title: str
    blurb: str
    roles: tuple[str, ...]
    keywords: tuple[str, ...]  # phrases; a phrase scores its token count when all tokens appear
    complexity: float  # feeds the question_complexity feature
    needs_passages: int  # relevant passages a full answer would cite
    compute: Callable[[Any, Ctx], Result]


@dataclass(frozen=True)
class Question:
    id: str
    role: str
    text: str
    intent: str  # reference intent (for measuring the router)
    dept: str | None = None
    user_id: str | None = None
    needs_branch: bool = False  # a complete answer compares groups
    variants: tuple[str, ...] = ()  # paraphrases used only to measure routing


@dataclass
class UseCase:
    id: str
    title: str
    blurb: str
    roles: tuple[str, ...]
    intents: dict[str, Intent]
    build_data: Callable[[int], Any]
    passages: Callable[[Any], tuple[list[Passage], dict[str, dict[str, Any]]]]
    visible: Callable[[dict[str, Any], Ctx], bool]
    scope: Callable[[Any, Ctx], Any]
    dept_views: Callable[[Any], dict[str, Any]]
    questions: Callable[[Any], list[Question]]
    overview: Callable[[Any, Ctx], dict[str, Any]]
    validate_ctx: Callable[[Any, Ctx], None]
    role_default: dict[str, str] = field(default_factory=dict)  # role -> self-service intent
    broad_words: frozenset[str] = frozenset()  # tokens that mean "not just me"
    dept_aliases: dict[str, str] = field(default_factory=dict)
    seed: int = 42


# ── registry ─────────────────────────────────────────────────────────────────
REGISTRY: dict[str, UseCase] = {}


def register(uc: UseCase) -> UseCase:
    REGISTRY[uc.id] = uc
    return uc


# ── gates ────────────────────────────────────────────────────────────────────
class BaselineGate:
    """Naive controller: retrieve once, then stop. What a plain RAG pipeline does."""

    name = "baseline"

    def decide(self, feats: dict[str, float]) -> tuple[str, float, dict[str, float], float]:
        action = "RETRIEVE" if feats.get("num_retrievals", 0) == 0 else "STOP"
        return action, 1.0, {action: 1.0}, 0.0


def _wrap_gate(name: str, obj: Any) -> Any:
    if obj is None:
        raise UseCaseError(f"The {name} gate is not available")
    return obj


class LayaAdapter:
    """Wraps ``LayaGate``: its step gate, plus an optional intent router. Both are opt-in."""

    name = "laya"

    def __init__(self, gate: Any) -> None:
        self.gate = gate

    def decide(self, feats: dict[str, float]) -> tuple[str, float, dict[str, float], float]:
        return self.gate.decide(feats)

    def route_choice(self, text: str, criteria: dict[str, str]) -> str | None:
        res = self.gate.router.predict(
            text,
            {
                "intent": {
                    "type": "choice",
                    "instructions": "Which kind of decision does this question ask for?",
                    "criteria": criteria,
                }
            },
        )
        return res["answers"]["intent"]["choice"]


# ── retrieval with access control ────────────────────────────────────────────
class Corpus:
    """All passages of a use case plus per-caller BM25 indexes built from *visible* passages only.

    Access control happens before indexing: a passage the caller may not see is never scored,
    never returned and does not influence the idf statistics.
    """

    def __init__(self, uc: UseCase, data: Any) -> None:
        self.uc = uc
        self.passages, self.meta = uc.passages(data)
        self._cache: dict[tuple[str, str | None, str | None], BM25] = {}

    def visible_passages(self, ctx: Ctx) -> list[Passage]:
        return [p for p in self.passages if self.uc.visible(self.meta[p.pid], ctx)]

    def index(self, ctx: Ctx) -> BM25:
        key = (ctx.role, ctx.dept, ctx.user_id)
        if key not in self._cache:
            if len(self._cache) > 256:
                self._cache.clear()
            self._cache[key] = BM25(self.visible_passages(ctx))
        return self._cache[key]


# ── one controlled run ───────────────────────────────────────────────────────
@dataclass
class _Run:
    question: str
    ctx: Ctx
    intent: Intent
    index: BM25
    scope: Any
    uc: UseCase
    q_toks: list[str]
    top_score: float = 0.0
    available: int = 0
    evidence: list[Passage] = field(default_factory=list)
    scores: dict[str, float] = field(default_factory=dict)
    steps: list[dict[str, Any]] = field(default_factory=list)
    retrievals: int = 0
    computations: int = 0
    branches: int = 0
    since_progress: int = 0
    last_gain: float = 0.0
    result: Result | None = None
    breakdown: list[dict[str, Any]] = field(default_factory=list)
    decision_ms: float = 0.0

    def relevant(self, score: float) -> bool:
        return score > 0 and score >= 0.4 * self.top_score

    def coverage(self) -> float:
        """Same cheap verifier Ask JEV uses: relevant passages found over those needed."""
        kw = set(self.q_toks)
        ev: set[str] = set()
        for p in self.evidence:
            ev.update(p.toks)
        kw_cov = len(kw & ev) / len(kw) if kw else 1.0
        if self.available == 0:
            return round(0.3 * kw_cov, 4)
        rel = sum(1 for p in self.evidence if self.relevant(self.scores.get(p.pid, 0.0)))
        need = max(1, min(self.intent.needs_passages, self.available))
        return float(round(min(1.0, rel / need) * (0.85 + 0.15 * kw_cov), 4))

    def features(self) -> dict[str, float]:
        ql = self.question.lower()
        amb = 0.55 if "why" in ql else 0.4 if ("should" in ql or "best" in ql) else 0.15
        ctx_tokens = 900 + 550 * self.retrievals + 700 * self.branches
        return {
            "num_steps_taken": float(len(self.steps)),
            "num_retrievals": float(self.retrievals),
            "num_computations": float(self.computations),
            "num_branches": float(self.branches),
            "evidence_count": float(len(self.evidence)),
            "coverage_signal": self.coverage(),
            "last_retrieval_gain": self.last_gain,
            "distinct_documents_seen": float(len({p.doc for p in self.evidence})),
            "steps_since_progress": float(self.since_progress),
            "context_ktokens": round(ctx_tokens / 1000, 3),
            "has_computed": float(self.result is not None),
            "has_branched": float(self.branches > 0),
            "question_complexity": self.intent.complexity,
            "numeric_question": 1.0,  # every decision question is an aggregation over records
            "ambiguity_signal": amb,
        }

    # tools ------------------------------------------------------------------
    def retrieve(self) -> tuple[bool, str, list[dict[str, Any]]]:
        self.retrievals += 1
        seen = {p.pid for p in self.evidence}
        hits = [(s, p) for s, p in self.index_search() if p.pid not in seen][:2]
        added = []
        gain = 0.0
        for s, p in hits:
            self.evidence.append(p)
            self.scores[p.pid] = s
            added.append(p.public() | {"score": round(s, 2)})
            if self.relevant(s):
                gain += 1
        self.last_gain = round(gain / 2, 3)
        if not hits:
            return False, "No more visible records match", []
        return gain > 0, f"Found {len(hits)} visible record(s)", added

    def index_search(self) -> list[tuple[float, Passage]]:
        return self.index.search(self.q_toks)

    def compute(self) -> tuple[bool, str]:
        self.computations += 1
        if self.result is not None:
            return False, "Analysis already computed"
        self.result = self.intent.compute(self.scope, self.ctx)
        return True, f"Computed: {self.result.headline}"

    def branch(self) -> tuple[bool, str]:
        self.branches += 1
        if self.breakdown:
            return False, "Groups already compared"
        views = self.uc.dept_views(self.scope)
        rows = []
        for name, view in views.items():
            r = self.intent.compute(view, self.ctx)
            rows.append({"group": name, "value": round(r.metric, 2), "label": r.metric_label})
        rows.sort(key=lambda x: x["value"])
        self.breakdown = rows
        if len(rows) < 2:
            return False, "Only one group is visible to this role, nothing to compare"
        return True, f"Compared {len(rows)} groups"

    def step(self, action: str, meta: dict[str, Any]) -> None:
        progress, note, added = False, "", []
        t0 = time.perf_counter()
        if action == "RETRIEVE":
            progress, note, added = self.retrieve()
        elif action == "COMPUTE":
            progress, note = self.compute()
        elif action == "BRANCH":
            progress, note = self.branch()
        elif action == "CONTINUE":
            note = "Thought again without new information"
        else:
            note = f"Unsupported action {action}, ignored"
        self.since_progress = 0 if progress else self.since_progress + 1
        self.steps.append(
            meta
            | {
                "action": action,
                "note": note,
                "passages": added,
                "productive": progress,
                "coverage_after": self.coverage(),
                "tool_ms": round((time.perf_counter() - t0) * 1000, 3),
            }
        )


# ── the engine ───────────────────────────────────────────────────────────────
class Engine:
    def __init__(self, uc: UseCase) -> None:
        self.uc = uc
        from jev_cot.lab import store

        self.data = store.load_use_case(uc)  # data/jev.db, built from build_data on first use
        self.corpus = Corpus(uc, self.data)
        self._questions = uc.questions(self.data)

    # -- routing ---------------------------------------------------------------
    def _scores(self, text: str) -> dict[str, int]:
        qt = set(toks(text))
        out: dict[str, int] = {}
        for iid, it in self.uc.intents.items():
            s = 0
            for kw in it.keywords:
                kt = set(toks(kw))
                if kt and kt <= qt:
                    s += len(kt)
            out[iid] = s
        return out

    def route_rules(self, text: str, ctx: Ctx) -> tuple[str, int, str]:
        """Keyword router. Returns (intent id, score, source). Raises Forbidden / Unroutable."""
        scores = self._scores(text)
        default = self.uc.role_default.get(ctx.role)
        if default and not (set(toks(text)) & self.uc.broad_words):
            return default, scores.get(default, 0), "role-default"
        best = max(scores, key=lambda k: scores[k])
        if scores[best] == 0:
            raise Unroutable(
                "I could not match this question to a decision type. Try one of the preset questions."
            )
        return best, scores[best], "rules"

    def route(
        self, text: str, ctx: Ctx, router: Any | None = None
    ) -> tuple[str, int | float, str]:
        """Route with Laya when ``router`` is given and answers; otherwise with the rules."""
        default = self.uc.role_default.get(ctx.role)
        if router is not None and not (default and not (set(toks(text)) & self.uc.broad_words)):
            try:
                choice = router(text, {k: f"{i.title}: {i.blurb}" for k, i in self.uc.intents.items()})
            except Exception:  # Laya failed or is missing: fall back, never crash a request
                choice = None
            if choice in self.uc.intents:
                return choice, 0.0, "laya"
        return self.route_rules(text, ctx)

    def mentioned_dept(self, text: str) -> str | None:
        words = set(text.lower().replace("&", " ").replace("/", " ").split())
        for alias, code in self.uc.dept_aliases.items():
            if alias in words:
                return code
        return None

    # -- reference (no controller): what a correct analysis returns --------------
    def reference(self, q: Question) -> tuple[Result, list[dict[str, Any]]]:
        ctx = Ctx(q.role, q.dept, q.user_id)
        scope = self.uc.scope(self.data, ctx)
        it = self.uc.intents[q.intent]
        res = it.compute(scope, ctx)
        rows: list[dict[str, Any]] = []
        if q.needs_branch:
            for name, view in self.uc.dept_views(scope).items():
                r = it.compute(view, ctx)
                rows.append({"group": name, "value": round(r.metric, 2), "label": r.metric_label})
            rows.sort(key=lambda x: x["value"])
        return res, rows

    # -- ask ---------------------------------------------------------------------
    def ask(
        self,
        question: str,
        ctx: Ctx,
        gate: str = "jev",
        *,
        jev: Any | None = None,
        laya: Any | None = None,
        use_laya_router: bool = False,
    ) -> dict[str, Any]:
        question = (question or "").strip()
        if len(question) < 3:
            raise UseCaseError("Type a question (at least 3 characters).")
        if gate not in GATES:
            raise UseCaseError(f"gate must be one of {', '.join(GATES)}")
        if ctx.role not in self.uc.roles:
            raise UseCaseError(f"role must be one of {', '.join(self.uc.roles)}")
        self.uc.validate_ctx(self.data, ctx)

        gate_obj: Any
        if gate == "jev":
            gate_obj = _wrap_gate("JEV", jev)
        elif gate == "laya":
            gate_obj = _wrap_gate("Laya", laya)
        else:
            gate_obj = BaselineGate()

        router = getattr(laya, "route_choice", None) if use_laya_router else None
        iid, rscore, rsource = self.route(question, ctx, router)
        intent = self.uc.intents[iid]
        if ctx.role not in intent.roles:
            raise Forbidden(
                f"The {ctx.role} role cannot ask for '{intent.title}'. "
                f"Allowed roles: {', '.join(intent.roles)}."
            )

        mentioned = self.mentioned_dept(question)
        eff = ctx
        scope_note = ""
        if mentioned and ctx.role in ("director", "admin") and ctx.dept is None:
            eff = Ctx(ctx.role, mentioned, ctx.user_id)
            scope_note = f"Narrowed to {mentioned} because the question names it."
        elif mentioned and ctx.dept and mentioned != ctx.dept:
            scope_note = f"Ignored '{mentioned}': this role is limited to {ctx.dept}."
        scope = self.uc.scope(self.data, eff)
        index = self.corpus.index(eff)

        q_toks = toks(question) + toks(intent.title)
        hits = index.search(q_toks)
        run = _Run(
            question=question,
            ctx=eff,
            intent=intent,
            index=index,
            scope=scope,
            uc=self.uc,
            q_toks=q_toks,
            top_score=hits[0][0] if hits else 0.0,
        )
        run.available = sum(1 for s, _ in hits if run.relevant(s))

        t_start = time.perf_counter()
        while True:
            if len(run.steps) >= MAX_STEPS or run.since_progress >= MAX_NO_PROGRESS:
                run.steps.append(
                    {
                        "action": "STOP",
                        "source": "guard",
                        "note": "Stopped by the step limit"
                        if len(run.steps) >= MAX_STEPS
                        else f"Stopped after {MAX_NO_PROGRESS} steps without progress",
                        "passages": [],
                        "productive": True,
                        "coverage_after": run.coverage(),
                        "decide_ms": 0.0,
                    }
                )
                break
            feats = run.features()
            action, conf, probs, ms = gate_obj.decide(feats)
            meta: dict[str, Any] = {
                "source": gate,
                "confidence": round(float(conf), 4),
                "probs": probs,
                "decide_ms": round(float(ms), 4),
                "features": feats,
            }
            if gate == "jev" and hasattr(jev, "explain"):
                meta["why"] = jev.explain(feats, action, top=3)
            run.decision_ms += ms
            if action == "STOP":
                run.steps.append(
                    meta
                    | {
                        "action": "STOP",
                        "note": "Controller decided the evidence is enough",
                        "passages": [],
                        "productive": True,
                        "coverage_after": run.coverage(),
                    }
                )
                break
            run.step(action, meta)
        wall = (time.perf_counter() - t_start) * 1000

        res = run.result
        decisions = [asdict(d) for d in res.decisions] if res else []
        confs = [s["confidence"] for s in run.steps if s.get("source") == gate]
        compute_done = res is not None
        return {
            "question": question,
            "role": ctx.role,
            "dept": eff.dept,
            "user_id": eff.user_id,
            "gate": gate,
            "intent": {"id": iid, "title": intent.title, "score": rscore, "router": rsource},
            "scope_note": scope_note,
            "complete": compute_done,
            "headline": res.headline if res else None,
            "summary": _summarise(res, run.breakdown, compute_done),
            "decisions": decisions,
            "stats": res.stats if res else {},
            "breakdown": run.breakdown,
            "steps": run.steps,
            "evidence": [p.public() | {"score": round(run.scores.get(p.pid, 0), 2)} for p in run.evidence],
            "visible_passages": len(index.passages),
            "metrics": {
                "wall_ms": round(wall, 3),
                "decision_ms": round(run.decision_ms, 3),
                "decisions_made": len([s for s in run.steps if s.get("source") != "guard"]),
                "unproductive": sum(1 for s in run.steps if not s["productive"]),
                "coverage": run.coverage(),
                "min_confidence": round(min(confs), 4) if confs else None,
                "computed": compute_done,
                "branched": bool(run.breakdown),
            },
            "advisory": "Advisory output from synthetic data. A person must review before acting.",
        }


def _summarise(res: Result | None, breakdown: list[dict[str, Any]], computed: bool) -> str:
    if not computed or res is None:
        return (
            "The controller stopped before the data analysis ran, so there are no decisions. "
            "Only retrieved records are shown."
        )
    parts = [res.headline]
    if breakdown and len(breakdown) > 1:
        lo, hi = breakdown[0], breakdown[-1]
        parts.append(
            f"Across groups, {lo['group']} is lowest ({lo['value']:g}) and {hi['group']} is highest "
            f"({hi['value']:g}) on {lo['label'] or 'the metric'}."
        )
    parts.append(f"{len(res.decisions)} decision(s) recommended.")
    return " ".join(parts)


@lru_cache(maxsize=8)
def get_engine(use_case_id: str) -> Engine:
    if use_case_id not in REGISTRY:
        raise UseCaseError(f"unknown use case {use_case_id}")
    return Engine(REGISTRY[use_case_id])
