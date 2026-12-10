"""Secret redaction and the shared block renderer."""

from __future__ import annotations

import pytest

from jev_cot.lab.prompt_api import DISCLAIMER, redact, render_block

from .cases import SECRETS

DECISION = {
    "id": "d1",
    "plan": ["RETRIEVE x2", "STOP"],
    "label": "Look up supporting evidence first",
    "confidence": 0.94,
    "reason": "Factual question",
    "sub_question": "What is a SIP?",
    "evidence_found": True,
}


@pytest.mark.parametrize(("typed", "leak"), SECRETS)
def test_redact_masks_credentials(typed, leak):
    out = redact(f"please use {typed} for this")
    assert "redacted" in out
    assert leak not in out


def test_redact_leaves_normal_text_alone():
    text = "How do I calculate the EMI on a 5 lakh loan at 9% for 5 years?"
    assert redact(text) == text


def test_render_marks_jev_and_includes_disclaimer():
    block = render_block(
        [DECISION], [{"text": "A SIP is a plan.", "source": "Finance: SIP"}], "finance"
    )
    assert block.startswith("--- JEV DECISION LAYER")
    assert "open-source model, not an LLM" in block.splitlines()[0]
    assert "Disclaimer: " + DISCLAIMER in block
    assert block.rstrip().endswith("--- END JEV DECISION LAYER ---")
    assert "94%" in block and "RETRIEVE x2 > STOP" in block


def test_render_flags_missing_evidence_and_empty_context():
    block = render_block([DECISION | {"evidence_found": False}], [], None)
    assert "no supporting evidence found" in block
    assert "Context retrieved" not in block
    assert "outside JEV knowledge base" in block
