"""POST /api/prompt/decisions and GET /api/prompt/health against the real model."""

from __future__ import annotations

import pytest

from jev_cot.lab.prompt_api import DISCLAIMER

from .cases import BAD_REQUESTS, ODD_PROMPTS, SECRETS


def post(client, **body):
    return client.post("/api/prompt/decisions", json=body)


def test_health(client):
    r = client.get("/api/prompt/health")
    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "JEV" and "model_ready" in body


def test_response_shape_and_jev_marking(client, jev):
    r = post(client, prompt="How do I calculate the EMI on a 5 lakh loan at 9% for 5 years?")
    assert r.status_code == 200
    d = r.json()
    assert d["model"] == "JEV" and d["disclaimer"] == DISCLAIMER
    assert d["domain"] == "finance"
    assert d["decisions"] and d["context"]
    first = d["decisions"][0]
    assert {"id", "action", "label", "confidence", "reason", "sub_question", "plan"} <= first.keys()
    assert 0.0 <= first["confidence"] <= 1.0
    assert {"latency_ms", "laya_used", "gate"} <= d["meta"].keys()
    assert d["meta"]["gate"] == "jev" and d["meta"]["laya_used"] is False
    assert d["rendered"].startswith("--- JEV DECISION LAYER")
    assert DISCLAIMER in d["rendered"]


def test_compound_prompt_gives_one_decision_per_part(client, jev):
    prompt = "1. What is a SIP?\n2. How does irrigation save water?\n3. What causes smog?"
    d = post(client, prompt=prompt).json()
    assert [x["id"] for x in d["decisions"]] == ["d1", "d2", "d3"]


def test_max_decisions_caps_the_list(client, jev):
    prompt = "\n".join(f"{i}. What is a SIP?" for i in range(1, 8))
    assert len(post(client, prompt=prompt, max_decisions=2).json()["decisions"]) == 2


@pytest.mark.parametrize("name", list(ODD_PROMPTS))
def test_odd_prompts_still_return_decisions_with_disclaimer(client, jev, name):
    r = post(client, prompt=ODD_PROMPTS[name])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["decisions"], name
    assert DISCLAIMER in d["rendered"]
    assert all(0.0 <= x["confidence"] <= 1.0 for x in d["decisions"])


@pytest.mark.parametrize(("body", "status"), BAD_REQUESTS)
def test_bad_requests_are_4xx_not_5xx(client, body, status):
    assert client.post("/api/prompt/decisions", json=body).status_code == status


@pytest.mark.parametrize(("typed", "leak"), SECRETS)
def test_secrets_are_not_echoed(client, jev, typed, leak):
    d = post(client, prompt=f"What is a SIP? my key is {typed}").json()
    assert leak not in d["rendered"]


def test_laya_request_degrades_gracefully_when_unavailable(client, jev, monkeypatch):
    from jev_cot.lab import laya_gate

    def boom():
        raise laya_gate.LayaUnavailable("not installed")

    monkeypatch.setattr(laya_gate, "default_gate", boom)
    r = post(client, prompt="What is a SIP?", laya=True)
    assert r.status_code == 200
    meta = r.json()["meta"]
    assert meta["laya_used"] is False and "Laya unavailable" in meta["laya_note"]


def test_prompt_text_is_not_logged(client, jev, caplog):
    import logging

    with caplog.at_level(logging.DEBUG):
        post(client, prompt="What is a SIP? zebra-unique-marker-123")
    assert "zebra-unique-marker-123" not in caplog.text
