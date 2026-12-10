"""
Measure the marketing and healthcare use cases: for every preset question, compare what the engine
returns under each gate (jev, baseline, laya when importable) with the reference decision
(``Engine.reference``: the same intent computed with no controller).

Writes ``artifacts/lab/usecase_marketing.json`` and ``artifacts/lab/usecase_healthcare.json``.
Every number comes from running the engine; nothing is estimated.

    uv run --extra dev python scripts/eval_usecases_more.py
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jev_cot.lab.usecases import healthcare, marketing  # noqa: F401  (registers both)
from jev_cot.lab.usecases.base import REGISTRY, Ctx, Engine, UseCaseError
from jev_cot.lab.usecases.gates import get_jev, get_laya, laya_installed

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts" / "lab"


def _sig(decisions: list[dict[str, Any]]) -> list[tuple[str, int]]:
    return [(d["action"], d["count"]) for d in decisions]


def _run_gate(eng: Engine, gate: str, jev: Any, laya: Any) -> list[dict[str, Any]]:
    rows = []
    for q in eng._questions:
        ctx = Ctx(q.role, q.dept, q.user_id)
        ref, ref_rows = eng.reference(q)
        ref_sig = [d.signature() for d in ref.decisions]
        try:
            out = eng.ask(q.text, ctx, gate, jev=jev, laya=laya)
        except UseCaseError as exc:
            rows.append({"id": q.id, "role": q.role, "error": str(exc)})
            continue
        got_sig = _sig(out["decisions"])
        decisions_match = out["complete"] and got_sig == ref_sig
        branch_ok = (not q.needs_branch) or bool(out["breakdown"] and out["breakdown"] == ref_rows)
        steps = [s["action"] for s in out["steps"]]
        rows.append(
            {
                "id": q.id,
                "role": q.role,
                "intent": q.intent,
                "routed_intent": out["intent"]["id"],
                "complete": out["complete"],
                "decisions_match_reference": decisions_match,
                "needs_branch": q.needs_branch,
                "branch_ok": branch_ok,
                "full_match": decisions_match and branch_ok,
                "reference_decisions": len(ref_sig),
                "returned_decisions": len(got_sig),
                "steps": steps,
                "decision_ms": out["metrics"]["decision_ms"],
                "coverage": out["metrics"]["coverage"],
                "unproductive_steps": out["metrics"]["unproductive"],
            }
        )
    return rows


def _summ(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok = [r for r in rows if "error" not in r]
    n = len(ok)
    br = [r for r in ok if r["needs_branch"]]
    return {
        "questions": len(rows),
        "errors": len(rows) - n,
        "complete": sum(r["complete"] for r in ok),
        "decisions_match_reference": sum(r["decisions_match_reference"] for r in ok),
        "needs_branch": len(br),
        "branch_ok_of_needed": sum(r["branch_ok"] for r in br),
        "full_match": sum(r["full_match"] for r in ok),
        "full_match_rate": round(sum(r["full_match"] for r in ok) / n, 4) if n else None,
        "mean_steps": round(statistics.mean(len(r["steps"]) for r in ok), 3) if n else None,
        "mean_decision_ms": round(statistics.mean(r["decision_ms"] for r in ok), 4) if n else None,
        "mean_unproductive_steps": round(statistics.mean(r["unproductive_steps"] for r in ok), 3) if n else None,
    }


def _router(eng: Engine) -> dict[str, Any]:
    """Rule-router accuracy on the preset text and on the paraphrase variants."""
    hit = tot = vhit = vtot = 0
    misses = []
    for q in eng._questions:
        ctx = Ctx(q.role, q.dept, q.user_id)
        for text, is_var in [(q.text, False)] + [(v, True) for v in q.variants]:
            try:
                got = eng.route_rules(text, ctx)[0]
            except UseCaseError:
                got = None
            ok = got == q.intent
            if is_var:
                vtot += 1
                vhit += ok
            else:
                tot += 1
                hit += ok
            if not ok:
                misses.append({"id": q.id, "text": text, "routed": got, "expected": q.intent})
    return {
        "preset_correct": hit, "preset_total": tot,
        "variant_correct": vhit, "variant_total": vtot,
        "variant_accuracy": round(vhit / vtot, 4) if vtot else None,
        "misses": misses,
    }  # fmt: skip


def evaluate(uc_id: str) -> dict[str, Any]:
    eng = Engine(REGISTRY[uc_id])
    jev = get_jev()
    laya = get_laya() if laya_installed() else None
    gates: dict[str, Any] = {}
    plan = [("baseline", None, None)]
    if jev is not None:
        plan.insert(0, ("jev", jev, None))
    if laya is not None:
        plan.append(("laya", None, laya))
    for gate, j, ly in plan:
        rows = _run_gate(eng, gate, j, ly)
        gates[gate] = {"summary": _summ(rows), "questions": rows}
    return {
        "use_case": uc_id,
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": eng.uc.seed,
        "questions": len(eng._questions),
        "gates_run": [g for g, *_ in plan],
        "jev_model_loaded": jev is not None,
        "laya_importable": laya_installed(),
        "reference": "Engine.reference: the intent's compute() on the role scope, with no controller",
        "router": _router(eng),
        "gates": gates,
        "note": "Decisions are deterministic computations over synthetic data; the gate only decides "
        "whether the analysis runs (and whether groups are compared). decisions_match_reference "
        "means the gate reached COMPUTE and returned exactly the reference decisions.",
    }


def main() -> None:
    ART.mkdir(parents=True, exist_ok=True)
    for uc_id, name in (("marketing", "usecase_marketing.json"), ("healthcare", "usecase_healthcare.json")):
        res = evaluate(uc_id)
        (ART / name).write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(f"\n{uc_id}: {res['questions']} questions, gates {res['gates_run']}")
        for g, v in res["gates"].items():
            print(" ", g, json.dumps(v["summary"]))
        r = res["router"]
        print(f"  router: preset {r['preset_correct']}/{r['preset_total']}, variants {r['variant_correct']}/{r['variant_total']}")
        print("  wrote", ART / name)


if __name__ == "__main__":
    main()
