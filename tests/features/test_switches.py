"""The .env switches turn each part on or off on its own, with a clear message when off."""

import pytest
from fastapi.testclient import TestClient

from jev_cot.lab import features, server
from jev_cot.lab.laya_gate import LayaGate, LayaUnavailable
from jev_cot.lab.usecases import gates

client = TestClient(server.app)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("yes", True), ("YES", True), ("on", True), ("1", True), ("no", False), ("off", False), ("0", False), ("", True)],
)
def test_flag_values(monkeypatch: pytest.MonkeyPatch, raw: str, expected: bool) -> None:
    monkeypatch.setenv("JEV_ENABLE_LAYA", raw)
    assert features.laya_enabled() is expected


def test_unset_flags_default_to_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JEV_ENABLE_JEV", raising=False)
    monkeypatch.delenv("JEV_ENABLE_LAYA", raising=False)
    assert features.jev_enabled() and features.laya_enabled()


def test_bad_flag_value_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_ENABLE_JEV", "maybe")
    with pytest.raises(ValueError, match="yes or no"):
        features.jev_enabled()


@pytest.fixture
def jev_off(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("JEV_ENABLE_JEV", "no")
    monkeypatch.setattr(server.S, "model", None)
    gates.get_jev.cache_clear()
    yield
    gates.get_jev.cache_clear()


def test_jev_off_ask_says_switched_off(jev_off: None) -> None:
    r = client.post("/api/ask", json={"question": "What is NEP 2020?", "gate": "jev"})
    assert r.status_code == 409 and "JEV_ENABLE_JEV=no" in r.json()["detail"]


def test_jev_off_prompt_layer_says_switched_off(jev_off: None) -> None:
    r = client.post("/api/prompt/decisions", json={"prompt": "What is compound interest?"})
    assert r.status_code == 503 and "JEV_ENABLE_JEV=no" in r.json()["detail"]


def test_jev_off_use_cases_say_switched_off_but_baseline_still_runs(jev_off: None) -> None:
    body = {"question": "Which students are below 75% attendance?", "role": "director"}
    r = client.post("/api/usecases/institution/ask", json=body | {"gate": "jev"})
    assert r.status_code == 409 and "JEV_ENABLE_JEV=no" in r.json()["detail"]
    r = client.post("/api/usecases/institution/ask", json=body | {"gate": "baseline"})
    assert r.status_code == 200


def test_laya_off_gate_refuses_to_load(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_ENABLE_LAYA", "no")
    with pytest.raises(LayaUnavailable, match="JEV_ENABLE_LAYA=no"):
        LayaGate().router  # noqa: B018
    assert gates.get_laya() is None


def test_laya_off_api_reports_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_ENABLE_LAYA", "no")
    assert client.get("/api/laya/status").json()["enabled"] is False
    r = client.post(
        "/api/usecases/institution/ask",
        json={"question": "Which students are below 75% attendance?", "role": "director", "gate": "laya"},
    )
    assert r.status_code == 503 and "JEV_ENABLE_LAYA=no" in r.json()["detail"]


def test_health_lists_the_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_ENABLE_LAYA", "no")
    monkeypatch.setenv("JEV_LLM_MODE", "template")
    assert client.get("/api/health").json()["features"] == {"jev": True, "laya": False, "llm_mode": "template"}
