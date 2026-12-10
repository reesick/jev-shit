"""Context must be relevant and correctly routed; the disclaimer must match the real KB."""

from __future__ import annotations

from jev_cot.lab.domains import DOMAINS
from jev_cot.lab.prompt_api import DISCLAIMER, analyse

from .cases import MIXED_FINANCE_PROMPT, TWO_DOMAIN_PROMPT


def test_tied_sub_question_follows_the_prompt_domain(jev):
    """A sub-question tying education/finance (3.704 each) must follow the prompt: finance."""
    d = analyse(MIXED_FINANCE_PROMPT, jev)
    assert d["domain"] == "finance"
    assert {c["domain"] for c in d["context"]} == {"finance"}
    assert "SGPA" not in " ".join(c["text"] for c in d["context"])


def test_short_question_keeps_its_context_next_to_a_stronger_one(jev):
    """A global cut-off would drop the SIP passage; per-question relevance must not."""
    d = analyse(TWO_DOMAIN_PROMPT, jev)
    assert {c["domain"] for c in d["context"]} >= {"finance", "agriculture"}


def test_disclaimer_counts_come_from_the_knowledge_base():
    n_passages = sum(len(t) for dom in DOMAINS.values() for t in dom["docs"].values())
    assert f"{len(DOMAINS)} domains, {n_passages} passages" in DISCLAIMER
