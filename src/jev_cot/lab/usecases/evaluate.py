"""
jev_cot.lab.usecases.evaluate
=============================
Measure the controllers on a use case against a rule-based reference, and write real numbers to
``artifacts/lab/usecase_<id>.json``.

The reference for a question is what a correct analysis returns when the intent's computation is
run directly (``Engine.reference``). A gate run is **perfect** when its decisions equal the
reference decisions and, for comparison questions, its group breakdown equals the reference too.

Run:  python -m jev_cot.lab.usecases.evaluate institution
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from datetime import UTC, datetime
from typing import Any

from jev_cot.lab import pipeline
from jev_cot.lab.usecases import institution  # noqa: F401  (registers the use case)
from jev_cot.lab.usecases.base import Ctx, Engine, Question, Unroutable, get_engine
from jev_cot.lab.usecases.gates import get_jev, get_laya, laya_installed


def _ref_path(q: Question) -> list[str]:
    return ["RETRIEVE", "COMPUTE"] + (["BRANCH"] if q.needs_branch else []) + ["STOP"]


def _sigs(decisions: list[dict[str, Any]]) -> list[tuple[str, int]]:
    return [(d["action"], d["count"]) for d in decisions]


def run_gate(eng: Engine, q: Question, gate: str, jev: Any, laya: Any) -> dict[str, Any]:
    ctx = Ctx(q.role, q.dept, q.user_id)
    ref, ref_rows = eng.reference(q)
    out = eng.ask(q.text, ctx, gate, jev=jev, laya=laya)
    seq = [s["action"] for s in out["steps"] if s.get("source") != "guard"]
    computed = out["metrics"]["computed"]
    decisions_ok = computed and _sigs(out["decisions"]) == [d.signature() for d in ref.decisions]
    branch_ok = (not q.needs_branch) or out["breakdown"] == ref_rows
    return {
        "question": q.id,
        "intent": q.intent,
        "role": q.role,
        "needs_branch": q.needs_branch,
        "gate": gate,
        "actions": seq,
        "exact_path": seq == _ref_path(q),
        "computed": computed,
        "perfect": bool(decisions_ok and branch_ok),
        "steps": len(out["steps"]),
        "unproductive": out["metrics"]["unproductive"],
        "decision_ms": out["metrics"]["decision_ms"],
        "min_confidence": out["metrics"]["min_confidence"],
        "coverage": out["metrics"]["coverage"],
    }


def _summ(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    conf = [r["min_confidence"] for r in rows if r["min_confidence"] is not None]
    ms = [r["decision_ms"] for r in rows]
    return {
        "n": n,
        "perfect_rate": round(sum(r["perfect"] for r in rows) / n, 4),
        "computed_rate": round(sum(r["computed"] for r in rows) / n, 4),
        "exact_path_rate": round(sum(r["exact_path"] for r in rows) / n, 4),
        "mean_steps": round(statistics.mean(r["steps"] for r in rows), 2),
        "mean_unproductive_steps": round(statistics.mean(r["unproductive"] for r in rows), 2),
        "mean_decision_ms": round(statistics.mean(ms), 3),
        "median_decision_ms": round(statistics.median(ms), 3),
        "mean_min_confidence": round(statistics.mean(conf), 3) if conf else None,
    }


def route_accuracy(eng: Engine, laya: Any) -> dict[str, Any]:
    cases = [(q.text, q.role, q.intent) for q in eng._questions]
    cases += [(v, q.role, q.intent) for q in eng._questions for v in q.variants]
    out: dict[str, Any] = {"n": len(cases)}
    hit, miss = 0, []
    for text, role, want in cases:
        try:
            got = eng.route_rules(text, Ctx(role))[0]
        except Unroutable:
            got = None
        if got == want:
            hit += 1
        else:
            miss.append({"text": text, "want": want, "got": got})
    out["rules"] = {"accuracy": round(hit / len(cases), 4), "misses": miss}
    if laya is None:
        out["laya"] = None
        return out
    hit, fallbacks, ms, miss = 0, 0, [], []
    for text, role, want in cases:
        t0 = time.perf_counter()
        got, _, src = eng.route(text, Ctx(role), laya.route_choice)
        ms.append((time.perf_counter() - t0) * 1000)
        fallbacks += src != "laya"
        if got == want:
            hit += 1
        else:
            miss.append({"text": text, "want": want, "got": got, "source": src})
    out["laya"] = {
        "accuracy": round(hit / len(cases), 4),
        "fallbacks_to_rules": fallbacks,
        "median_ms": round(statistics.median(ms), 1),
        "misses": miss,
    }
    return out


def evaluate(use_case: str = "institution", include_laya: bool = True) -> dict[str, Any]:
    eng = get_engine(use_case)
    jev = get_jev()
    laya = get_laya() if include_laya and laya_installed() else None
    if jev is None:
        raise RuntimeError("JEV model missing: run the experiment first")
    gates: dict[str, Any] = {"jev": jev, "baseline": None}
    if laya is not None:
        gates["laya"] = laya
    rows: dict[str, list[dict[str, Any]]] = {g: [] for g in gates}
    for q in eng._questions:
        for g in gates:
            rows[g].append(run_gate(eng, q, g, jev if g == "jev" else None, laya if g == "laya" else None))
    by_intent: dict[str, Any] = {}
    for g in gates:
        for intent in sorted({r["intent"] for r in rows[g]}):
            sub = [r for r in rows[g] if r["intent"] == intent]
            by_intent.setdefault(intent, {})[g] = {
                "perfect": round(sum(r["perfect"] for r in sub) / len(sub), 2),
                "exact_path": round(sum(r["exact_path"] for r in sub) / len(sub), 2),
                "actions": sub[0]["actions"],
            }
    laya_version = None
    if laya is not None:
        import laya as _laya

        laya_version = getattr(_laya, "__version__", None)
    result = {
        "meta": {
            "use_case": use_case,
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "seed": eng.uc.seed,
            "n_questions": len(eng._questions),
            "laya_version": laya_version,
            "laya_included": laya is not None,
            "jev_trained_on": "five other domains (simulated FinTrace-style tasks), not on this use case",
            "reference": "rule-based: each intent's computation run directly",
        },
        "gates": {g: _summ(r) for g, r in rows.items()},
        "router": route_accuracy(eng, laya),
        "by_intent": by_intent,
        "per_question": [r for g in gates for r in rows[g]],
    }
    return result


def main(argv: list[str] | None = None) -> None:
    args = argv if argv is not None else sys.argv[1:]
    use_case = args[0] if args else "institution"
    res = evaluate(use_case)
    out = pipeline.ARTIFACTS / f"usecase_{use_case}.json"
    out.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"wrote {out}")
    for g, s in res["gates"].items():
        print(f"{g:9} perfect {s['perfect_rate']:.0%}  path {s['exact_path_rate']:.0%}  steps {s['mean_steps']}  decide {s['median_decision_ms']} ms")
    r = res["router"]
    print("router rules", r["rules"]["accuracy"], "laya", None if r["laya"] is None else r["laya"]["accuracy"])


if __name__ == "__main__":
    main()
