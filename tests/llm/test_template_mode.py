"""Template mode: the LLM is paused, every call is answered locally and nothing touches the network."""

from typing import Any

import pytest

from jev_cot.lab import llm


@pytest.fixture(autouse=True)
def paused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_LLM_MODE", "template")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_not_a_real_key")

    def no_network(*a: Any, **k: Any) -> None:
        raise AssertionError("template mode must not make network calls")

    monkeypatch.setattr(llm.requests, "post", no_network)
    monkeypatch.setattr(llm.requests, "get", no_network)


GATE = "Answer with one word: RETRIEVE, COMPUTE, BRANCH, CONTINUE or STOP."

GATE_CASES = [
    ("Question: What is NEP 2020?\nEvidence so far:\n(nothing yet)\nActions taken so far: none yet\n", "RETRIEVE"),
    ("Question: How much urea for 120 kg?\nEvidence so far:\n[1] Urea is 46% N\nActions taken so far: RETRIEVE\n", "COMPUTE"),
    ("Question: How much urea for 120 kg?\nEvidence so far:\n[1] a\nCalculator: 120 / 0.46 = 260.87\n"
     "Actions taken so far: RETRIEVE, COMPUTE\n", "RETRIEVE"),
    ("Question: Why legumes?\nEvidence so far:\n[1] a\n[2] b\nActions taken so far: RETRIEVE, RETRIEVE\n", "STOP"),
    ('Current state: {"coverage_signal": 0.2, "numeric_question": 0.0}\n', "RETRIEVE"),
    ('Current state: {"coverage_signal": 0.9, "numeric_question": 1.0, "has_computed": 0.0}\n', "COMPUTE"),
    ('Current state: {"coverage_signal": 0.9, "numeric_question": 1.0, "has_computed": 1.0}\n', "STOP"),
]


@pytest.mark.parametrize(("body", "expected"), GATE_CASES)
def test_gate_rules(body: str, expected: str) -> None:
    # Even an explicit Groq model must not leave the machine while paused.
    c = llm.generate(body + GATE, model="groq/openai/gpt-oss-120b", host="", max_tokens=6)
    assert (c.text, c.provider) == (expected, "template")


def test_answer_cites_passages_and_calculator() -> None:
    prompt = (
        "Passages:\n[1] A loan EMI is P r (1 + r)^n / ((1 + r)^n - 1). More text.\n"
        "[2] Longer tenure lowers the EMI.\nCalculator: 500000 * 0.0075 = 3750\n\nQuestion: EMI?\nAnswer:"
    )
    text = llm.generate(prompt, model="auto", host="", max_tokens=220).text
    assert "[1]" in text and "[2]" in text and "3750" in text and llm.TEMPLATE_NOTE in text


def test_answer_without_evidence_says_so() -> None:
    text = llm.generate("Passages:\n(nothing yet)\n\nQuestion: dengue?\nAnswer:", model="auto", host="", max_tokens=50).text
    assert text.startswith("The knowledge base does not cover this")


def test_expression_is_read_from_the_question() -> None:
    p = "Write ONE arithmetic expression ...\nFacts:\nx\n\nQuestion: What is 1200 * 12 / 100?\nExpression:"
    assert llm.generate(p, model="auto", host="", max_tokens=40).text.replace(" ", "") == "1200*12/100"


def test_reword_passes_text_through() -> None:
    p = "Reword this for a busy decision-maker in 2 plain sentences." + chr(10) * 2 + "309 students need a warning."
    assert llm.generate(p, model="auto", host="", max_tokens=160).text == "309 students need a warning."


def test_status_reports_template() -> None:
    assert llm.status({"up": False, "models": []}) == {
        "up": True,
        "provider": "template",
        "model": "template",
        "models": ["template"],
    }
