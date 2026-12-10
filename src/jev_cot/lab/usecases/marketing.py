"""
jev_cot.lab.usecases.marketing
==============================
Use case: a marketing organisation with eight channels, 500 campaigns over 12 months, customer
cohorts with churn, A/B tests and a monthly budget plan.

Everything is synthetic ("Sample Campaign 0042", "Owner Sample 07"); no real company or person is
described. ``build_data(42)`` is deterministic, and ``write_csvs`` exports the tables to
``data/marketing/``.

Roles and what they may see (enforced in retrieval *and* in the data scope):

================ ==========================================================================
cmo              everything
channel_manager  only their own channel (``ctx.dept``): campaigns, tests, budget; no segments
analyst          read-only aggregates: channels, segments, tests, budget, regions. No campaign
                 rows and no individual owner performance
agency           only the campaigns assigned to them (``ctx.user_id`` such as ``AG01``)
================ ==========================================================================

Money is in US dollars (synthetic). "Active" campaigns are those of the last three months.
"""

from __future__ import annotations

import csv
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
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
DATA_DIR = ROOT / "data" / "marketing"

ROLES = ("cmo", "channel_manager", "analyst", "agency")

# channel: n campaigns, mean budget, typical spend/budget ratio, spend drift per month, ROAS centre,
# average order value, conversion rate, click-through rate, brand-safety mean, agency share
CHANNELS: dict[str, dict[str, Any]] = {
    "search": dict(n=85, budget=22000, over=0.95, drift=0.000, roas=3.4, aov=82, cvr=0.040, ctr=0.030, safe=92, ag=0.10),
    "social": dict(n=80, budget=15000, over=0.96, drift=0.020, roas=2.1, aov=64, cvr=0.020, ctr=0.012, safe=82, ag=0.60),
    "email": dict(n=70, budget=4000, over=0.97, drift=0.000, roas=4.6, aov=75, cvr=0.060, ctr=0.080, safe=95, ag=0.10),
    "influencer": dict(n=60, budget=9000, over=0.97, drift=0.040, roas=1.6, aov=70, cvr=0.018, ctr=0.020, safe=74, ag=0.80),
    "display": dict(n=55, budget=12000, over=0.98, drift=0.010, roas=1.1, aov=58, cvr=0.008, ctr=0.004, safe=78, ag=0.70),
    "video": dict(n=40, budget=25000, over=0.95, drift=0.045, roas=1.9, aov=90, cvr=0.014, ctr=0.010, safe=86, ag=0.50),
    "affiliate": dict(n=60, budget=7000, over=0.97, drift=0.000, roas=2.7, aov=66, cvr=0.030, ctr=0.025, safe=76, ag=0.70),
    "offline": dict(n=50, budget=30000, over=0.96, drift=-0.010, roas=1.35, aov=95, cvr=0.010, ctr=0.006, safe=93, ag=0.10),
}  # fmt: skip
REGIONS = {"NA": 1.1, "EMEA": 1.0, "APAC": 0.9, "LATAM": 0.8}
PRODUCTS = {"Core": 1.1, "Plus": 1.0, "Pro": 0.95, "Lite": 0.8}
AGENCIES = [f"AG{i:02d}" for i in range(1, 6)]
SEGMENTS = {  # base 90-day churn, average lifetime value
    "Price-sensitive": (0.34, 210),
    "Loyal": (0.09, 640),
    "New-to-category": (0.27, 280),
    "High-value": (0.12, 980),
    "Lapsing": (0.42, 150),
    "Enterprise": (0.08, 2400),
}  # fmt: skip
CHANNEL_CHURN_OFFSET = {"influencer": 0.05, "display": 0.04, "email": -0.04, "search": -0.01}
DEPT_ALIASES = {c: c for c in CHANNELS}  # a channel name in the question narrows / is checked

# policy thresholds
MIN_ROAS = 1.5  # pause below this
REGION_WATCH_ROAS = 2.0  # region / product combinations below this are reviewed
SCALE_ROAS = 3.0  # scale at or above this
MIN_SPEND_JUDGE = 2000  # do not judge a campaign that has spent less
REALLOC_SHARE = 0.15  # at most 15% of a donor channel's monthly budget moves
CMO_APPROVAL = 50000  # reallocations above this need the CMO
CHANNEL_APPROVAL = 10000  # a channel manager approves up to this
OVERSPEND_TOL = 0.10  # spend above budget by more than 10% needs approval
OVERRUN_TOL = 0.10  # forecast above plan by more than 10% is an overrun
BRAND_SAFETY_MIN = 70
SEGMENT_CHURN_MAX = 0.25
TEST_MIN_ARM = 1000
TEST_ALPHA = 0.05
TEST_MIN_LIFT = 0.05
CAC_OUTLIER_X = 2.0
OWNER_MIN_SPEND = 20000
ACTIVE_FROM = 10  # campaigns from this month on are active
NEXT_MONTH = 13

POLICIES: dict[str, list[str]] = {
    "Budget Reallocation Rules": [
        "Budget reallocation: a channel with ROAS below the minimum of 1.5 over the last three months "
        "may give up to 15 percent of its monthly budget to channels with ROAS of 3.0 or higher.",
        "Reallocation approval: moves of up to 10,000 dollars are approved by the channel manager; "
        "larger moves need the CMO, and increases above 50,000 dollars a month also need finance. "
        "Money moves only between channels, never out of brand-safety reserves.",
        "Scaling rule: a channel with ROAS of 3.0 or more, CAC below the portfolio median and spend "
        "within budget may increase its monthly budget by 20 percent.",
    ],
    "Minimum ROAS Thresholds": [
        "Minimum ROAS: an active campaign that has spent at least 2,000 dollars and returns less than "
        "1.5 dollars of revenue per dollar spent must be paused or restructured.",
        "Critical ROAS: a campaign below 1.0 ROAS loses money on every dollar and is paused "
        "immediately by its channel manager or agency.",
        "Regional review: a region and product-line combination whose blended ROAS is below 2.0 is "
        "reviewed for targeting and offer fit.",
        "CAC outlier rule: a campaign whose customer acquisition cost is more than twice the channel "
        "median is reviewed for targeting, creative and bids within one week.",
    ],
    "Brand Safety Rules": [
        "Brand safety: any active campaign with a brand-safety score below 70 is paused pending a "
        "placement review. Influencer, affiliate and display campaigns are audited monthly.",
        "Brand safety escalation: three or more campaigns below 70 in one channel are escalated to the "
        "CMO and the channel partner contract is reviewed.",
    ],
    "Test and Learn Rules": [
        "Test and learn: an A/B test needs at least 1,000 visitors per arm before a decision.",
        "Significance rule: roll out the variant only if the two-proportion z-test gives p below 0.05 "
        "and the relative lift is at least 5 percent. A significant loss keeps the control.",
        "Inconclusive tests are closed or extended once; never roll out a variant on a non-significant "
        "difference.",
    ],
    "Approval Limits": [
        "Overspend approval: a campaign that spends more than 10 percent over its budget needs written "
        "approval. Overage up to 10,000 dollars is approved by the channel manager, above that by the "
        "CMO.",
        "Forecast overrun: a channel forecast to exceed next month's plan by more than 10 percent must "
        "cap its spend or request an increase from the CMO.",
        "Agency rule: agencies may only act on campaigns assigned to them and must not exceed the "
        "campaign budget without written approval.",
    ],
    "Retention Rules": [
        "Retention: a customer segment whose 90-day churn is above 25 percent receives a retention "
        "offer through lifecycle marketing. Churn above 35 percent is critical.",
        "Cohort review: cohorts with churn above 30 percent are reviewed for acquisition channel "
        "quality before more budget is spent on that channel.",
    ],
}


# ── data ─────────────────────────────────────────────────────────────────────
@dataclass
class MarketingData:
    campaigns: list[dict[str, Any]] = field(default_factory=list)
    cohorts: list[dict[str, Any]] = field(default_factory=list)
    ab_tests: list[dict[str, Any]] = field(default_factory=list)
    plan: list[dict[str, Any]] = field(default_factory=list)
    owners: list[dict[str, Any]] = field(default_factory=list)
    agencies: list[dict[str, Any]] = field(default_factory=list)

    def tables(self) -> dict[str, list[dict[str, Any]]]:
        return {
            "campaigns": self.campaigns,
            "cohorts": self.cohorts,
            "ab_tests": self.ab_tests,
            "plan": self.plan,
            "owners": self.owners,
            "agencies": self.agencies,
        }


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def build_data(seed: int = 42) -> MarketingData:
    r = random.Random(seed)
    d = MarketingData()
    for i, a in enumerate(AGENCIES, 1):
        d.agencies.append({"agency_id": a, "name": f"Agency Sample {i:02d}"})
    own_by_ch: dict[str, list[str]] = {}
    oid = 0
    for ch in CHANNELS:
        own_by_ch[ch] = []
        for _ in range(2):
            oid += 1
            code = f"OWN{oid:02d}"
            own_by_ch[ch].append(code)
            d.owners.append(
                {
                    "owner_id": code,
                    "name": f"Owner Sample {oid:02d}",
                    "channel": ch,
                    "skill": round(r.lognormvariate(0, 0.22), 3),
                }
            )
    skill = {o["owner_id"]: o["skill"] for o in d.owners}
    cid = 0
    for ch, spec in CHANNELS.items():
        for _ in range(spec["n"]):
            cid += 1
            month = r.randint(1, 12)
            region = r.choice(list(REGIONS))
            product = r.choice(list(PRODUCTS))
            owner = r.choice(own_by_ch[ch])
            agency = r.choice(AGENCIES) if r.random() < spec["ag"] else "none"
            budget = max(1500, round(spec["budget"] * r.lognormvariate(0, 0.5), -2))
            ratio = _clip(r.gauss(spec["over"] + spec["drift"] * (month - 6), 0.09), 0.55, 1.6)
            spend = max(500, round(budget * ratio))
            true_roas = (
                spec["roas"] * r.lognormvariate(0, 0.38) * skill[owner] * PRODUCTS[product] * REGIONS[region]
            )
            revenue = round(spend * true_roas)
            aov = spec["aov"] * r.uniform(0.85, 1.15)
            conversions = max(1, round(revenue / aov))
            clicks = max(conversions, round(conversions / _clip(spec["cvr"] * r.uniform(0.8, 1.2), 0.002, 0.2)))
            impressions = max(clicks, round(clicks / _clip(spec["ctr"] * r.uniform(0.8, 1.2), 0.002, 0.3)))
            d.campaigns.append(
                {
                    "campaign_id": f"C{cid:04d}",
                    "name": f"Sample Campaign {cid:04d}",
                    "channel": ch,
                    "month": month,
                    "month_label": f"2025-{month:02d}",
                    "region": region,
                    "product_line": product,
                    "owner": owner,
                    "agency": agency,
                    "status": "active" if month >= ACTIVE_FROM else "ended",
                    "budget": budget,
                    "spend": spend,
                    "impressions": impressions,
                    "clicks": clicks,
                    "conversions": conversions,
                    "revenue": revenue,
                    "cac": round(spend / conversions, 2),
                    "roas": round(revenue / spend, 3),
                    "brand_safety": int(_clip(round(r.gauss(spec["safe"], 8 if spec["safe"] < 90 else 4)), 30, 100)),
                }
            )
    # monthly plan: budget and actual spend per channel; month 13 is next month's plan
    by = defaultdict(lambda: {"budget": 0, "spend": 0})
    for c in d.campaigns:
        k = (c["channel"], c["month"])
        by[k]["budget"] += c["budget"]
        by[k]["spend"] += c["spend"]
    for ch in CHANNELS:
        for m in range(1, 13):
            v = by[(ch, m)]
            d.plan.append(
                {"channel": ch, "month": m, "month_label": f"2025-{m:02d}", "planned_budget": v["budget"], "actual_spend": v["spend"]}
            )
        nxt = round(sum(by[(ch, m)]["budget"] for m in (10, 11, 12)) / 3)
        d.plan.append({"channel": ch, "month": NEXT_MONTH, "month_label": "2026-01", "planned_budget": nxt, "actual_spend": ""})
    # customer cohorts: segment x acquisition month
    kid = 0
    for seg, (base, ltv) in SEGMENTS.items():
        for m in range(1, 13):
            kid += 1
            ch = r.choice(list(CHANNELS))
            customers = r.randint(300, 1800)
            rate = _clip(r.gauss(base + CHANNEL_CHURN_OFFSET.get(ch, 0.0), 0.04), 0.02, 0.6)
            churned = round(customers * rate)
            d.cohorts.append(
                {
                    "cohort_id": f"K{kid:03d}",
                    "segment": seg,
                    "month": m,
                    "channel": ch,
                    "customers": customers,
                    "churned_90d": churned,
                    "churn_rate": round(churned / customers, 4),
                    "avg_ltv": round(ltv * r.uniform(0.85, 1.15)),
                }
            )
    # A/B tests (conversion rate), some real winners, some noise, some small samples
    names = ["Subject line B", "Hero image B", "Short form", "Free shipping banner", "Bid strategy B", "CTA colour", "Landing layout B", "Urgency copy", "Creator brief B", "Video hook B", "Coupon wording", "Retarget window", "Audience lookalike", "Offer bundle"]
    for i, name in enumerate(names):
        ch = list(CHANNELS)[i % len(CHANNELS)]
        n1 = r.choice([600, 900, 1500, 2400, 4000, 6500, 9000])
        n2 = max(300, round(n1 * r.uniform(0.92, 1.08)))
        p1 = r.uniform(0.02, 0.09)
        uplift = r.choice([-0.12, 0.0, 0.0, 0.04, 0.08, 0.15, 0.25])
        p2 = p1 * (1 + uplift)
        c1 = max(1, round(n1 * p1 + r.gauss(0, math.sqrt(n1 * p1 * (1 - p1)))))
        c2 = max(1, round(n2 * p2 + r.gauss(0, math.sqrt(n2 * p2 * (1 - p2)))))
        d.ab_tests.append(
            {
                "test_id": f"T{i + 1:02d}",
                "name": f"Sample Test {i + 1:02d}: {name}",
                "channel": ch,
                "control_n": n1,
                "control_conv": c1,
                "variant_n": n2,
                "variant_conv": c2,
            }
        )
    return d


def write_csvs(data: MarketingData, out: Path = DATA_DIR) -> list[Path]:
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


# ── statistics ───────────────────────────────────────────────────────────────
def two_proportion_z(c1: int, n1: int, c2: int, n2: int) -> tuple[float, float]:
    """Pooled two-proportion z-test. Returns (z, two-sided p). Deterministic, no SciPy."""
    p1, p2 = c1 / n1, c2 / n2
    pool = (c1 + c2) / (n1 + n2)
    se = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
    if se == 0:
        return 0.0, 1.0
    z = (p2 - p1) / se
    return z, math.erfc(abs(z) / math.sqrt(2))


def _ols_forecast(ys: list[float], x_next: float) -> float:
    """Least-squares line through (1..n, ys), evaluated at ``x_next``."""
    n = len(ys)
    xs = list(range(1, n + 1))
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return my + slope * (x_next - mx)


# ── access control: scopes and visibility ────────────────────────────────────
@dataclass
class Scope:
    """Role-scoped view of the data. Intents only ever receive this, never the raw tables."""

    campaigns: list[dict[str, Any]]
    cohorts: list[dict[str, Any]]
    tests: list[dict[str, Any]]
    plan: list[dict[str, Any]]
    owners: list[dict[str, Any]]
    channels: list[str]
    ctx: Ctx


ANALYST_HIDDEN = ("owner", "agency")


def scope(data: MarketingData, ctx: Ctx) -> Scope:
    ca, co, te, pl, ow = data.campaigns, data.cohorts, data.ab_tests, data.plan, data.owners
    if ctx.role == "channel_manager":
        ca = [c for c in ca if c["channel"] == ctx.dept]
        co, te = [], [t for t in te if t["channel"] == ctx.dept]
        pl = [p for p in pl if p["channel"] == ctx.dept]
        ow = [o for o in ow if o["channel"] == ctx.dept]
    elif ctx.role == "agency":
        ca = [c for c in ca if c["agency"] == ctx.user_id]
        co, te, pl, ow = [], [], [], []
    else:  # cmo, analyst: optionally narrowed to one channel
        if ctx.dept:
            ca = [c for c in ca if c["channel"] == ctx.dept]
            co = [k for k in co if k["channel"] == ctx.dept]
            te = [t for t in te if t["channel"] == ctx.dept]
            pl = [p for p in pl if p["channel"] == ctx.dept]
            ow = [o for o in ow if o["channel"] == ctx.dept]
        if ctx.role == "analyst":
            ca = [{k: v for k, v in c.items() if k not in ANALYST_HIDDEN} for c in ca]
            ow = []
    chans = [c for c in CHANNELS if any(x["channel"] == c for x in ca) or any(p["channel"] == c for p in pl)]
    return Scope(ca, co, te, pl, ow, chans, ctx)


def dept_views(sc: Scope) -> dict[str, Scope]:
    out = {}
    for ch in sc.channels:
        out[ch] = Scope(
            [c for c in sc.campaigns if c["channel"] == ch],
            [k for k in sc.cohorts if k["channel"] == ch],
            [t for t in sc.tests if t["channel"] == ch],
            [p for p in sc.plan if p["channel"] == ch],
            [o for o in sc.owners if o["channel"] == ch],
            [ch],
            sc.ctx,
        )
    return out


def visible(meta: dict[str, Any], ctx: Ctx) -> bool:
    """May ``ctx`` see a passage with this metadata? Enforced before any scoring happens."""
    kind, ch, agency = meta["kind"], meta.get("dept"), meta.get("agency")
    if kind == "policy":
        return True
    role = ctx.role
    if role == "cmo":
        return ctx.dept is None or ch in (None, ctx.dept)
    if role == "channel_manager":
        return kind in ("channel_summary", "budget", "campaign", "ab_test") and ch == ctx.dept
    if role == "analyst":
        ok = kind in ("channel_summary", "budget", "segment", "ab_test", "region_summary")
        return ok and (ctx.dept is None or ch in (None, ctx.dept))
    if role == "agency":
        return kind == "campaign" and agency == ctx.user_id
    return False


# ── passages (the RAG corpus) ────────────────────────────────────────────────
def _sum(rows: list[dict[str, Any]], k: str) -> float:
    return sum(r[k] for r in rows)


def _roas(rows: list[dict[str, Any]]) -> float:
    s = _sum(rows, "spend")
    return _sum(rows, "revenue") / s if s else 0.0


def _cac(rows: list[dict[str, Any]]) -> float:
    c = _sum(rows, "conversions")
    return _sum(rows, "spend") / c if c else 0.0


def _active(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [c for c in rows if c["status"] == "active"]


def passages(data: MarketingData) -> tuple[list[Passage], dict[str, dict[str, Any]]]:
    ps: list[Passage] = []
    meta: dict[str, dict[str, Any]] = {}

    def add(pid: str, kind: str, doc: str, text: str, dept: str | None = None, agency: str | None = None) -> None:
        ps.append(Passage(pid, kind, doc, text, toks(f"{doc} {text}")))
        meta[pid] = {"kind": kind, "dept": dept, "agency": agency}

    for doc, texts in POLICIES.items():
        for j, t in enumerate(texts):
            add(f"policy-{doc.split()[0].lower()}-{j}", "policy", doc, t)
    for ch in CHANNELS:
        rows = [c for c in data.campaigns if c["channel"] == ch]
        rec = _active(rows)
        add(
            f"chan-{ch}",
            "channel_summary",
            f"{ch} channel summary",
            f"The {ch} channel ran {len(rows)} campaigns and spent {_sum(rows, 'spend'):,.0f} dollars with ROAS "
            f"{_roas(rows):.2f} and CAC {_cac(rows):.2f}. Last three months: {len(rec)} active campaigns, ROAS "
            f"{_roas(rec):.2f}, CAC {_cac(rec):.2f}, {sum(1 for c in rec if c['roas'] < MIN_ROAS)} active campaigns "
            f"below the minimum ROAS of {MIN_ROAS}.",
            dept=ch,
        )
        plan = [p for p in data.plan if p["channel"] == ch]
        nxt = next(p for p in plan if p["month"] == NEXT_MONTH)
        last = [p["actual_spend"] for p in plan if p["month"] in (10, 11, 12)]
        add(
            f"budget-{ch}",
            "budget",
            f"{ch} budget plan",
            f"{ch} budget plan: next month planned budget {nxt['planned_budget']:,} dollars; spend in the last "
            f"three months {', '.join(f'{v:,}' for v in last)} dollars.",
            dept=ch,
        )
    for c in data.campaigns:
        add(
            f"camp-{c['campaign_id']}",
            "campaign",
            f"Campaign {c['campaign_id']}",
            f"Campaign {c['campaign_id']} on {c['channel']} in {c['region']} for {c['product_line']} ({c['month_label']}, "
            f"{c['status']}): budget {c['budget']:,} spend {c['spend']:,} revenue {c['revenue']:,} dollars, ROAS "
            f"{c['roas']}, CAC {c['cac']}, conversions {c['conversions']}, brand safety score {c['brand_safety']}.",
            dept=c["channel"],
            agency=c["agency"],
        )
    for seg in SEGMENTS:
        rows = [k for k in data.cohorts if k["segment"] == seg]
        n = _sum(rows, "customers")
        add(
            f"seg-{seg.lower().replace(' ', '-')}",
            "segment",
            f"{seg} segment churn",
            f"Segment {seg}: {n:,.0f} customers acquired across {len(rows)} cohorts, 90-day churn "
            f"{100 * _sum(rows, 'churned_90d') / n:.1f} percent, average lifetime value "
            f"{sum(k['avg_ltv'] for k in rows) / len(rows):,.0f} dollars.",
        )
    for t in data.ab_tests:
        z, p = two_proportion_z(t["control_conv"], t["control_n"], t["variant_conv"], t["variant_n"])
        add(
            f"test-{t['test_id']}",
            "ab_test",
            f"A/B test {t['test_id']}",
            f"A/B test {t['test_id']} on {t['channel']}: control {t['control_conv']} of {t['control_n']} converted, "
            f"variant {t['variant_conv']} of {t['variant_n']} converted. z {z:.2f}, p value {p:.3f}.",
            dept=t["channel"],
        )
    for rg in REGIONS:
        for pl in PRODUCTS:
            rows = [c for c in data.campaigns if c["region"] == rg and c["product_line"] == pl]
            add(
                f"region-{rg}-{pl}",
                "region_summary",
                f"{rg} {pl} summary",
                f"Region {rg} product line {pl}: {len(rows)} campaigns, spend {_sum(rows, 'spend'):,.0f} dollars, "
                f"ROAS {_roas(rows):.2f}, CAC {_cac(rows):.2f}.",
            )
    for o in data.owners:
        rows = [c for c in data.campaigns if c["owner"] == o["owner_id"]]
        add(
            f"owner-{o['owner_id']}",
            "owner_perf",
            f"Owner performance {o['owner_id']}",
            f"Campaign owner {o['owner_id']} {o['name']} of {o['channel']} manages {len(rows)} campaigns with "
            f"ROAS {_roas(rows):.2f} on {_sum(rows, 'spend'):,.0f} dollars of spend.",
            dept=o["channel"],
        )
    return ps, meta


# ── intents: deterministic computations ──────────────────────────────────────
def _ids(rows: list[dict[str, Any]], key: str = "campaign_id", n: int = 8) -> list[str]:
    return [r[key] for r in rows[:n]]


def _usd(x: float) -> str:
    return f"${x:,.0f}"


def _by_channel(rows: list[dict[str, Any]], key: str = "channel") -> str:
    c: dict[str, int] = defaultdict(int)
    for r in rows:
        c[r[key]] += 1
    return ", ".join(f"{k} {v}" for k, v in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[:3])


def _pause(sc: Scope, ctx: Ctx) -> Result:
    low = [c for c in _active(sc.campaigns) if c["spend"] >= MIN_SPEND_JUDGE and c["roas"] < MIN_ROAS]
    crit = sorted((c for c in low if c["roas"] < 1.0), key=lambda c: c["roas"])
    warn = sorted((c for c in low if c["roas"] >= 1.0), key=lambda c: c["roas"])
    ds = []
    if crit:
        ds.append(Decision("Pause immediately: the campaign loses money on every dollar", f"{len(crit)} active campaigns with ROAS below 1.0", len(crit), "Channel managers and agencies", "Critical", f"Spend {_usd(_sum(crit, 'spend'))} returned {_usd(_sum(crit, 'revenue'))}. Most affected: {_by_channel(crit)}.", _ids(crit)))
    if warn:
        ds.append(Decision("Pause or restructure creative, targeting and bids", f"{len(warn)} active campaigns with ROAS 1.0 to 1.5", len(warn), "Channel managers and agencies", "High", f"Spend {_usd(_sum(warn, 'spend'))}. Most affected: {_by_channel(warn)}.", _ids(warn)))
    return Result(f"{len(low)} active campaigns are below the minimum ROAS of {MIN_ROAS}.", ds, float(len(low)), "campaigns below minimum ROAS", {"below_min_roas": len(low), "below_1": len(crit), "wasted_spend": round(_sum(low, "spend") - _sum(low, "revenue"))})


def _brand_safety(sc: Scope, ctx: Ctx) -> Result:
    bad = sorted((c for c in _active(sc.campaigns) if c["brand_safety"] < BRAND_SAFETY_MIN), key=lambda c: c["brand_safety"])
    ds = []
    if bad:
        ds.append(Decision("Pause pending a placement review", f"{len(bad)} active campaigns with brand-safety score below 70", len(bad), "Channel managers and agencies", "Critical", f"Most affected: {_by_channel(bad)}. Spend at risk {_usd(_sum(bad, 'spend'))}.", _ids(bad)))
    esc = [ch for ch in {c['channel'] for c in bad} if sum(1 for c in bad if c["channel"] == ch) >= 3]
    for ch in sorted(esc):
        n = sum(1 for c in bad if c["channel"] == ch)
        ds.append(Decision(f"Escalate {ch} to the CMO and review the partner contract", f"{n} unsafe campaigns in {ch}", n, "CMO", "High", "Three or more below 70 in one channel.", _ids([c for c in bad if c["channel"] == ch])))
    return Result(f"{len(bad)} active campaigns break the brand-safety rule.", ds, float(len(bad)), "unsafe active campaigns", {"unsafe": len(bad), "escalated_channels": sorted(esc)})


def _channel_table(sc: Scope) -> dict[str, dict[str, float]]:
    out = {}
    for ch in sc.channels:
        rows = [c for c in sc.campaigns if c["channel"] == ch]
        rec = _active(rows)
        out[ch] = {
            "roas": _roas(rec),
            "cac": _cac(rec),
            "budget": _sum(rec, "budget"),
            "spend": _sum(rec, "spend"),
            "n": len(rec),
        }
    return out


def _realloc(sc: Scope, ctx: Ctx) -> Result:
    tab = _channel_table(sc)
    donors = {ch: v for ch, v in tab.items() if v["n"] and v["roas"] < MIN_ROAS}
    recv = sorted(((ch, v) for ch, v in tab.items() if v["roas"] >= SCALE_ROAS), key=lambda kv: -kv[1]["roas"])[:2]
    ds = []
    total = 0.0
    for ch, v in sorted(donors.items(), key=lambda kv: kv[1]["roas"]):
        amount = round(REALLOC_SHARE * v["budget"] / 3, -2)  # monthly
        total += amount
        approver = "Channel manager" if amount <= CHANNEL_APPROVAL else "CMO"
        rows = sorted((c for c in _active(sc.campaigns) if c["channel"] == ch), key=lambda c: c["roas"])
        dest = " and ".join(k for k, _ in recv) if recv else "a reserve until a channel reaches ROAS 3.0"
        ds.append(Decision(f"Move {_usd(amount)} of monthly budget from {ch} to {dest}", f"{ch}: ROAS {v['roas']:.2f} against the minimum 1.5", v["n"], approver, "High", f"15% of the monthly budget. Receivers: " + (", ".join(f"{k} ROAS {x['roas']:.2f}" for k, x in recv) or "none above 3.0") + ".", _ids(rows)))
    metric = min((v["roas"] for v in tab.values()), default=0.0)
    if len(tab) == 1:
        metric = next(iter(tab.values()))["roas"]
    return Result(f"{len(donors)} channel(s) are below the minimum ROAS; {_usd(total)} of monthly budget can move to {len(recv)} stronger channel(s).", ds, round(metric, 3), "recent channel ROAS", {"donors": sorted(donors), "receivers": [k for k, _ in recv], "amount": total})


def _scale(sc: Scope, ctx: Ctx) -> Result:
    tab = _channel_table(sc)
    med = median([v["cac"] for v in tab.values() if v["cac"] > 0]) if tab else 0.0
    ok = sorted(((ch, v) for ch, v in tab.items() if v["roas"] >= SCALE_ROAS and v["cac"] <= med and v["spend"] <= 1.05 * v["budget"]), key=lambda kv: -kv[1]["roas"])
    ds = []
    for ch, v in ok:
        add = round(0.2 * v["budget"] / 3, -2)
        ds.append(Decision(f"Scale {ch} by 20% (about {_usd(add)} more per month)", f"{ch}: ROAS {v['roas']:.2f}, CAC {v['cac']:.0f}", int(v["n"]), "CMO" if add > CMO_APPROVAL else "Channel manager", "High", "ROAS 3.0 or more, CAC at or below the median and spend within budget.", _ids(sorted((c for c in _active(sc.campaigns) if c["channel"] == ch), key=lambda c: -c["roas"]))))
    best = max(tab, key=lambda k: tab[k]["roas"]) if tab else "none"
    return Result(f"{len(ok)} channel(s) qualify to scale; best recent ROAS is {best} at {tab[best]['roas']:.2f}." if tab else "No channels in scope.", ds, round(tab[best]["roas"], 3) if tab else 0.0, "recent channel ROAS", {"scale": [k for k, _ in ok], "median_cac": round(med, 2)})


def _churn(sc: Scope, ctx: Ctx) -> Result:
    segs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for k in sc.cohorts:
        segs[k["segment"]].append(k)
    ds = []
    flagged = []
    for seg, rows in sorted(segs.items()):
        n = _sum(rows, "customers")
        rate = _sum(rows, "churned_90d") / n if n else 0.0
        if rate >= SEGMENT_CHURN_MAX:
            risk = [k for k in rows if k["churn_rate"] >= SEGMENT_CHURN_MAX]
            active = int(sum(k["customers"] - k["churned_90d"] for k in risk))
            flagged.append((seg, rate, active, risk))
    for seg, rate, active, risk in sorted(flagged, key=lambda x: -x[1]):
        ds.append(Decision(f"Send a retention offer to the {seg} segment", f"{seg}: 90-day churn {100 * rate:.1f}%, {len(risk)} cohorts above 25%", active, "Lifecycle marketing", "Critical" if rate >= 0.35 else "High", f"{active:,} still-active customers in the high-churn cohorts. Worst channel mix: {_by_channel(risk)}.", _ids(risk, "cohort_id")))
    tot = _sum(sc.cohorts, "customers")
    allr = _sum(sc.cohorts, "churned_90d") / tot if tot else 0.0
    return Result(f"{len(flagged)} segment(s) churn above 25% (overall 90-day churn {100 * allr:.1f}%).", ds, round(100 * allr, 2), "90-day churn %", {"segments": [s for s, *_ in flagged], "overall_churn": round(allr, 4)})


def _ab(sc: Scope, ctx: Ctx) -> Result:
    roll, keep, extend, inconc = [], [], [], []
    for t in sc.tests:
        z, p = two_proportion_z(t["control_conv"], t["control_n"], t["variant_conv"], t["variant_n"])
        r1, r2 = t["control_conv"] / t["control_n"], t["variant_conv"] / t["variant_n"]
        lift = (r2 - r1) / r1 if r1 else 0.0
        row = {**t, "z": z, "p": p, "lift": lift}
        if min(t["control_n"], t["variant_n"]) < TEST_MIN_ARM:
            extend.append(row)
        elif p < TEST_ALPHA and lift >= TEST_MIN_LIFT:
            roll.append(row)
        elif p < TEST_ALPHA and lift < 0:
            keep.append(row)
        else:
            inconc.append(row)
    ds = []
    if roll:
        ds.append(Decision("Roll out the variant", f"{len(roll)} significant winning test(s) (p < 0.05, lift 5% or more)", len(roll), "Channel managers", "High", "; ".join(f"{x['test_id']} lift {100 * x['lift']:.1f}% p {x['p']:.3f}" for x in roll[:4]), _ids(roll, "test_id")))
    if keep:
        ds.append(Decision("Keep the control and retire the variant", f"{len(keep)} significant losing test(s)", len(keep), "Channel managers", "Medium", "; ".join(f"{x['test_id']} lift {100 * x['lift']:.1f}% p {x['p']:.3f}" for x in keep[:4]), _ids(keep, "test_id")))
    if extend:
        ds.append(Decision("Extend the test: fewer than 1,000 visitors in an arm", f"{len(extend)} test(s) too small to judge", len(extend), "Channel managers", "Medium", "Never decide on a small sample.", _ids(extend, "test_id")))
    if inconc:
        ds.append(Decision("Close as inconclusive; do not roll out", f"{len(inconc)} test(s) without significant lift", len(inconc), "Channel managers", "Low", "; ".join(f"{x['test_id']} p {x['p']:.3f}" for x in inconc[:4]), _ids(inconc, "test_id")))
    return Result(f"{len(roll)} of {len(sc.tests)} A/B tests are significant winners (two-proportion z-test, alpha 0.05).", ds, float(len(roll)), "significant winning tests", {"roll_out": len(roll), "keep_control": len(keep), "extend": len(extend), "inconclusive": len(inconc)})


def _forecast(sc: Scope, ctx: Ctx) -> Result:
    ds = []
    f_tot = p_tot = 0.0
    rows = []
    for ch in sc.channels:
        hist = sorted((p for p in sc.plan if p["channel"] == ch and p["month"] <= 12), key=lambda p: p["month"])[-6:]
        nxt = next((p for p in sc.plan if p["channel"] == ch and p["month"] == NEXT_MONTH), None)
        if not hist or nxt is None:
            continue
        f = _ols_forecast([float(p["actual_spend"]) for p in hist], len(hist) + 1)
        plan = float(nxt["planned_budget"])
        f_tot += f
        p_tot += plan
        rows.append((ch, f, plan))
    for ch, f, plan in sorted(rows, key=lambda x: -(x[1] / x[2] if x[2] else 0)):
        if plan and f > plan * (1 + OVERRUN_TOL):
            over = f - plan
            ds.append(Decision(f"Cap {ch} spend at plan or request a budget increase", f"{ch}: forecast {_usd(f)} against plan {_usd(plan)} (+{100 * over / plan:.0f}%)", 1, "CMO" if over > CMO_APPROVAL else "Channel manager", "Critical" if over / plan > 0.25 else "High", f"Overrun {_usd(over)} on the six-month linear trend.", [ch]))
    pct = 100 * (f_tot / p_tot - 1) if p_tot else 0.0
    return Result(f"Next month's forecast spend is {_usd(f_tot)} against a plan of {_usd(p_tot)} ({pct:+.1f}%); {len(ds)} channel(s) overrun by more than 10%.", ds, round(pct, 2), "forecast overrun %", {"forecast": round(f_tot), "plan": round(p_tot), "overrun_channels": [d.evidence_ids[0] for d in ds]})


def _owners(sc: Scope, ctx: Ctx) -> Result:
    rows = []
    for o in sc.owners:
        cs = [c for c in sc.campaigns if c["owner"] == o["owner_id"]]
        rows.append((o, _roas(cs), _sum(cs, "spend"), len(cs)))
    weak = sorted(((o, r, s, n) for o, r, s, n in rows if r < MIN_ROAS and s >= OWNER_MIN_SPEND), key=lambda x: x[1])
    star = sorted(((o, r, s, n) for o, r, s, n in rows if r >= SCALE_ROAS and s >= OWNER_MIN_SPEND), key=lambda x: -x[1])
    ds = []
    if weak:
        ds.append(Decision("Coach the owner and review campaign selection", f"{len(weak)} owners with ROAS below 1.5", len(weak), "CMO and channel managers", "High", "; ".join(f"{o['owner_id']} ({o['channel']}) ROAS {r:.2f}" for o, r, _, _ in weak[:4]), [o["owner_id"] for o, *_ in weak][:8]))
    if star:
        ds.append(Decision("Capture the playbook and share it with peers", f"{len(star)} owners with ROAS of 3.0 or more", len(star), "CMO", "Low", "; ".join(f"{o['owner_id']} ({o['channel']}) ROAS {r:.2f}" for o, r, _, _ in star[:4]), [o["owner_id"] for o, *_ in star][:8]))
    return Result(f"{len(weak)} campaign owners are below the minimum ROAS and {len(star)} are above 3.0.", ds, float(len(weak)), "owners below minimum ROAS", {"weak": len(weak), "strong": len(star)})


def _cac_outliers(sc: Scope, ctx: Ctx) -> Result:
    med: dict[str, float] = {}
    for ch in sc.channels:
        vals = [c["cac"] for c in sc.campaigns if c["channel"] == ch]
        med[ch] = median(vals) if vals else 0.0
    out = sorted((c for c in _active(sc.campaigns) if med.get(c["channel"]) and c["cac"] > CAC_OUTLIER_X * med[c["channel"]]), key=lambda c: -c["cac"] / med[c["channel"]])
    ds = []
    if out:
        ds.append(Decision("Review targeting, creative and bids within one week", f"{len(out)} active campaigns with CAC above twice the channel median", len(out), "Channel managers and agencies", "High", f"Most affected: {_by_channel(out)}. Extra spend {_usd(sum(c['spend'] - med[c['channel']] * c['conversions'] for c in out))}.", _ids(out)))
    return Result(f"{len(out)} active campaigns have an outlier CAC.", ds, float(len(out)), "CAC outliers", {"outliers": len(out)})


def _overspend(sc: Scope, ctx: Ctx) -> Result:
    over = [c for c in _active(sc.campaigns) if c["spend"] > c["budget"] * (1 + OVERSPEND_TOL)]
    big = sorted((c for c in over if c["spend"] - c["budget"] > CHANNEL_APPROVAL), key=lambda c: c["budget"] - c["spend"])
    small = sorted((c for c in over if c["spend"] - c["budget"] <= CHANNEL_APPROVAL), key=lambda c: c["budget"] - c["spend"])
    ds = []
    if big:
        ds.append(Decision("Obtain CMO approval for the overage or stop spend", f"{len(big)} campaigns more than 10,000 dollars over budget", len(big), "CMO", "Critical", f"Overage {_usd(sum(c['spend'] - c['budget'] for c in big))}. Most affected: {_by_channel(big)}.", _ids(big)))
    if small:
        ds.append(Decision("Obtain channel manager approval for the overage", f"{len(small)} campaigns more than 10% over budget", len(small), "Channel managers", "Medium", f"Overage {_usd(sum(c['spend'] - c['budget'] for c in small))}.", _ids(small)))
    return Result(f"{len(over)} active campaigns exceeded their budget by more than 10%.", ds, float(len(over)), "campaigns over budget", {"over_budget": len(over), "needs_cmo": len(big)})


def _region_mix(sc: Scope, ctx: Ctx) -> Result:
    cells: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for c in sc.campaigns:
        cells[(c["region"], c["product_line"])].append(c)
    rows = sorted(((k, _roas(v), _sum(v, "spend"), len(v)) for k, v in cells.items() if len(v) >= 3), key=lambda x: x[1])
    weak = [x for x in rows if x[1] < REGION_WATCH_ROAS]
    ds = [Decision(f"Review targeting for {rg} {pl}", f"{rg} {pl}: ROAS {r:.2f} on {_usd(s)} of spend", n, "Channel managers and the CMO", "High", "Blended ROAS below the 2.0 watch level across all campaigns of this region and product line.", []) for (rg, pl), r, s, n in weak[:4]]
    lo = rows[0][1] if rows else 0.0
    worst = f"{rows[0][0][0]} {rows[0][0][1]}" if rows else "none"
    return Result(f"Weakest region and product line: {worst} at ROAS {lo:.2f}; {len(weak)} combination(s) are below the watch level of {REGION_WATCH_ROAS}.", ds, round(lo, 3), "lowest region/product ROAS", {"weak": len(weak)})


def _kw(*xs: str) -> tuple[str, ...]:
    return xs


INTENTS: dict[str, Intent] = {
    i.id: i
    for i in [
        Intent("pause_campaigns", "Campaigns to pause", "Active campaigns below the minimum ROAS", ("cmo", "channel_manager", "agency"), _kw("pause", "pause campaign", "roas below", "below threshold", "minimum roas", "underperforming campaigns", "stop campaigns", "low roas"), 1.6, 2, _pause),
        Intent("brand_safety", "Brand-safety violations", "Active campaigns below the brand-safety score", ("cmo", "channel_manager", "agency"), _kw("brand safety", "brand safe", "unsafe", "safety rules", "brand rules", "safety violations"), 1.5, 2, _brand_safety),
        Intent("budget_realloc", "Budget reallocation", "Where to move budget from weak to strong channels", ("cmo", "analyst"), _kw("move budget", "reallocate", "reallocation", "shift budget", "underperforming channels", "move money", "budget between channels"), 2.4, 3, _realloc),
        Intent("scale_channel", "Channel to scale", "Which channel earns more budget", ("cmo", "analyst"), _kw("scale", "scale channel", "best channel", "double down", "invest more", "grow channel"), 2.2, 3, _scale),
        Intent("churn_retention", "Churn and retention offers", "Customer segments churning and needing retention offers", ("cmo", "analyst"), _kw("churn", "churning", "retention", "retention offer", "retain customers", "segments churning", "cohort churn"), 2.0, 2, _churn),
        Intent("ab_test", "A/B test significance", "Which tests are significant and what to roll out", ("cmo", "analyst", "channel_manager"), _kw("b test", "test significant", "significant", "significance", "variant", "experiment", "statistically"), 2.2, 2, _ab),
        Intent("spend_forecast", "Spend forecast", "Next month's forecast spend against the plan", ("cmo", "analyst", "channel_manager"), _kw("spend overrun", "overrun", "forecast", "next month spend", "over plan", "budget overrun", "forecast spend"), 2.6, 3, _forecast),
        Intent("owner_performance", "Campaign owner performance", "Owners who need coaching and owners to learn from", ("cmo",), _kw("owner", "campaign owners", "owner performance", "coaching", "underperforming owners"), 1.8, 2, _owners),
        Intent("cac_outliers", "CAC outliers", "Campaigns with an unusually high acquisition cost", ("cmo", "channel_manager", "agency"), _kw("cac", "acquisition cost", "customer acquisition", "expensive", "cost acquisition", "high cac", "cac outliers"), 1.8, 2, _cac_outliers),
        Intent("overspend_approval", "Overspend approvals", "Campaigns over budget that need approval", ("cmo", "channel_manager", "agency"), _kw("overspent", "overspend", "exceed budget", "over budget", "approval", "budget exceed", "need approval"), 1.8, 2, _overspend),
        Intent("region_mix", "Region and product mix", "Weakest region and product-line combinations", ("cmo", "analyst"), _kw("region", "product line", "weakest return", "region product", "regional"), 1.8, 2, _region_mix),
    ]
}


# ── questions, overview, validation ──────────────────────────────────────────
def _busiest_agency(data: MarketingData, kind: str) -> str:
    best, best_n = AGENCIES[0], -1
    for a in AGENCIES:
        rows = _active([c for c in data.campaigns if c["agency"] == a])
        if kind == "pause":
            n = sum(1 for c in rows if c["roas"] < MIN_ROAS and c["spend"] >= MIN_SPEND_JUDGE)
        elif kind == "safety":
            n = sum(1 for c in rows if c["brand_safety"] < BRAND_SAFETY_MIN)
        else:
            n = sum(1 for c in rows if c["spend"] > c["budget"] * (1 + OVERSPEND_TOL))
        if n > best_n:
            best, best_n = a, n
    return best


def questions(data: MarketingData) -> list[Question]:
    return [
        Question("cmo-pause", "cmo", "Which active campaigns should we pause because ROAS is below the minimum threshold?", "pause_campaigns", needs_branch=True, variants=("Which campaigns have a low ROAS and should be stopped?", "List the campaigns to pause below the minimum ROAS")),
        Question("cmo-realloc", "cmo", "Where should we move budget from underperforming channels?", "budget_realloc", needs_branch=True, variants=("Which channels should give up budget in a reallocation?", "Shift budget away from the weak channels, where to?")),
        Question("cmo-scale", "cmo", "Which channel should we scale next month?", "scale_channel", needs_branch=True, variants=("Which channel deserves more investment? Scale it.", "Where should we double down on spend?")),
        Question("cmo-churn", "cmo", "Which customer segments are churning and need retention offers?", "churn_retention", needs_branch=True, variants=("Which segments have high churn and need a retention offer?", "Show cohort churn and who to retain")),
        Question("cmo-abtest", "cmo", "Is the A/B test result significant enough to roll out?", "ab_test", variants=("Which experiments have a statistically significant variant?", "Which tests are significant and should be rolled out?")),
        Question("cmo-forecast", "cmo", "Will next month's spend overrun the plan, and by how much?", "spend_forecast", needs_branch=True, variants=("Forecast next month spend against the plan", "Which channels will overrun their budget plan next month?")),
        Question("cmo-owner", "cmo", "Which campaign owners are underperforming and need coaching?", "owner_performance", needs_branch=True, variants=("Show owner performance: who needs coaching?",)),
        Question("cmo-brand", "cmo", "Which campaigns break brand-safety rules and must be paused?", "brand_safety", needs_branch=True, variants=("List the unsafe campaigns below the brand safety score", "Where are the brand safety violations?")),
        Question("cmo-overspend", "cmo", "Which campaigns overspent their budget and need approval?", "overspend_approval", variants=("Which campaigns went over budget and need approval?",)),
        Question("cmo-region", "cmo", "Which region and product line has the weakest return?", "region_mix", variants=("Show the weakest regional product line combination",)),
        Question("cmo-cac", "cmo", "Which campaigns have an outlier CAC compared with their channel?", "cac_outliers", variants=("Which campaigns have an expensive customer acquisition cost?",)),
        Question("cm-pause", "channel_manager", "Which of my search campaigns should we pause because ROAS is below the minimum?", "pause_campaigns", dept="search", variants=("Which low ROAS campaigns in my channel should be stopped?",)),
        Question("cm-cac", "channel_manager", "Which of my social campaigns have an outlier CAC?", "cac_outliers", dept="social", variants=("Show the expensive customer acquisition campaigns in my channel",)),
        Question("cm-forecast", "channel_manager", "Will my video channel overrun next month's spend plan?", "spend_forecast", dept="video", variants=("Forecast next month spend for my channel",)),
        Question("cm-abtest", "channel_manager", "Is the A/B test on my email channel significant?", "ab_test", dept="email", variants=("Which experiments on my channel have a significant variant?",)),
        Question("an-realloc", "analyst", "Where should we move budget between channels to improve ROAS?", "budget_realloc", needs_branch=True, variants=("Which channels should give up budget in a reallocation?",)),
        Question("an-churn", "analyst", "Which customer segments are churning and need retention offers?", "churn_retention", needs_branch=True, variants=("Show cohort churn by segment",)),
        Question("an-forecast", "analyst", "Forecast the spend overrun for next month by channel", "spend_forecast", needs_branch=True, variants=("Will next month spend overrun the plan?",)),
        Question("an-region", "analyst", "Which region and product line has the weakest return?", "region_mix", variants=("Show the weakest regional product line combination",)),
        Question("ag-pause", "agency", "Which of my assigned campaigns should we pause because ROAS is below the minimum?", "pause_campaigns", user_id=_busiest_agency(data, "pause"), variants=("Which of my campaigns have a low ROAS and should be stopped?",)),
        Question("ag-brand", "agency", "Do any of my assigned campaigns break brand-safety rules?", "brand_safety", user_id=_busiest_agency(data, "safety"), variants=("Are any of my campaigns unsafe under the brand safety score?",)),
        Question("ag-overspend", "agency", "Which of my assigned campaigns overspent and need approval?", "overspend_approval", user_id=_busiest_agency(data, "over"), variants=("Which of my campaigns went over budget and need approval?",)),
    ]


def validate_ctx(data: MarketingData, ctx: Ctx) -> None:
    if ctx.dept is not None and ctx.dept not in CHANNELS:
        raise UseCaseError(f"unknown channel {ctx.dept}; use one of {', '.join(CHANNELS)}")
    if ctx.role == "channel_manager" and ctx.dept is None:
        raise UseCaseError("The channel_manager role needs a channel (dept).")
    if ctx.role == "agency":
        if not ctx.user_id:
            raise UseCaseError("The agency role needs a user_id such as AG01.")
        if ctx.user_id not in AGENCIES:
            raise UseCaseError(f"unknown agency {ctx.user_id}; use one of {', '.join(AGENCIES)}")


def overview(data: MarketingData, ctx: Ctx) -> dict[str, Any]:
    sc = scope(data, ctx)
    rows = []
    for ch in sc.channels:
        cs = [c for c in sc.campaigns if c["channel"] == ch]
        rec = _active(cs)
        rows.append(
            {
                "channel": ch,
                "campaigns": len(cs),
                "spend": round(_sum(cs, "spend")),
                "roas": round(_roas(cs), 2),
                "recent_roas": round(_roas(rec), 2),
                "cac": round(_cac(cs), 2),
                "below_min_roas": sum(1 for c in rec if c["roas"] < MIN_ROAS and c["spend"] >= MIN_SPEND_JUDGE),
            }
        )
    return {
        "totals": {
            "campaigns": len(sc.campaigns),
            "channels": len(sc.channels),
            "cohorts": len(sc.cohorts),
            "ab_tests": len(sc.tests),
            "spend": round(_sum(sc.campaigns, "spend")),
            "revenue": round(_sum(sc.campaigns, "revenue")),
        },
        "channels": rows,
        "policies": list(POLICIES),
        "targets": {"min_roas": MIN_ROAS, "scale_roas": SCALE_ROAS, "brand_safety_min": BRAND_SAFETY_MIN, "segment_churn_max": SEGMENT_CHURN_MAX * 100},
    }


MARKETING = register(
    UseCase(
        id="marketing",
        title="Marketing decisions",
        blurb="Eight channels and 500 campaigns: pause, reallocate, scale, retain and test. "
        "Ask as a CMO, channel manager, analyst or agency and get concrete decisions.",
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
        role_default={},
        broad_words=frozenset(toks("channels segments cohorts all every")),
        dept_aliases=DEPT_ALIASES,
    )
)


def main() -> None:
    paths = write_csvs(build_data(42))
    print("wrote", *[str(p) for p in paths], sep="\n  ")


if __name__ == "__main__":
    main()
