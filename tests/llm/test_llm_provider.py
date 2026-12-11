"""The LLM layer: provider routing, Groq request shape and error mapping (network mocked)."""

from typing import Any

import pytest
import requests

from jev_cot.lab import llm

FAKE_KEY = "gsk_test_not_a_real_key"


class FakeResp:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status_code, self._body = status, body
        self.ok = 200 <= status < 300

    def json(self) -> dict[str, Any]:
        return self._body


@pytest.fixture
def groq_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", FAKE_KEY)
    monkeypatch.setenv("JEV_GROQ_MODEL", "llama-3.3-70b-versatile")


@pytest.fixture
def groq_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("auto", ("groq", "llama-3.3-70b-versatile")),
        ("", ("groq", "llama-3.3-70b-versatile")),
        ("groq/llama-3.1-8b-instant", ("groq", "llama-3.1-8b-instant")),
        ("llama3.2:3b", ("ollama", "llama3.2:3b")),
    ],
)
def test_resolve_with_groq(groq_on: None, model: str, expected: tuple[str, str]) -> None:
    assert llm.resolve(model) == expected


def test_auto_falls_back_to_ollama_without_key(groq_off: None) -> None:
    assert llm.resolve("auto")[0] == "ollama"
    assert llm.default_model() == "llama3.2:3b"


def test_groq_request_shape_and_result(groq_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, **kw: Any) -> FakeResp:
        seen.update(url=url, **kw)
        return FakeResp(200, {"choices": [{"message": {"content": " RETRIEVE "}}],
                              "usage": {"prompt_tokens": 12, "completion_tokens": 1}})

    monkeypatch.setattr(llm.requests, "post", fake_post)
    c = llm.generate("pick one", model="auto", host="http://x", max_tokens=6)
    assert seen["url"] == llm.GROQ_URL
    assert seen["headers"]["Authorization"] == f"Bearer {FAKE_KEY}"
    assert seen["json"]["model"] == "llama-3.3-70b-versatile" and seen["json"]["max_tokens"] == 6
    assert (c.text, c.tok_in, c.tok_out, c.provider) == ("RETRIEVE", 12, 1, "groq")


@pytest.mark.parametrize(("status", "word"), [(401, "key"), (429, "rate limit"), (500, "HTTP 500")])
def test_groq_errors_are_clear_and_never_leak_the_key(
    groq_on: None, monkeypatch: pytest.MonkeyPatch, status: int, word: str
) -> None:
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: FakeResp(status, {}))
    with pytest.raises(llm.LLMError) as exc:
        llm.generate("x", model="auto", host="http://x", max_tokens=4)
    assert word in str(exc.value) and FAKE_KEY not in str(exc.value)


def test_groq_network_failure_is_unavailable(groq_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: Any, **k: Any) -> None:
        raise requests.ConnectionError(f"failed with {FAKE_KEY}")

    monkeypatch.setattr(llm.requests, "post", boom)
    with pytest.raises(llm.LLMUnavailable) as exc:
        llm.generate("x", model="auto", host="http://x", max_tokens=4)
    assert FAKE_KEY not in str(exc.value)


def test_no_provider_at_all_is_unavailable(groq_off: None, monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*a: Any, **k: Any) -> None:
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(llm.requests, "post", refused)
    with pytest.raises(llm.LLMUnavailable):
        llm.generate("x", model="auto", host="http://127.0.0.1:9", max_tokens=4)


def test_status_lists_groq_first(groq_on: None) -> None:
    st = llm.status({"up": True, "models": ["llama3.2:3b"]})
    assert st["up"] and st["provider"] == "groq"
    assert st["models"] == ["groq/llama-3.3-70b-versatile", "llama3.2:3b"]


def test_status_down_without_any_provider(groq_off: None) -> None:
    assert llm.status({"up": False, "models": []}) == {"up": False, "provider": None, "model": None, "models": []}


def test_reasoning_model_gets_low_effort_and_room_to_answer(
    groq_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # gpt-oss spends hidden reasoning tokens first: a 6-token gate call came back empty live.
    seen: dict[str, Any] = {}

    def fake_post(url: str, **kw: Any) -> FakeResp:
        seen.update(kw["json"])
        return FakeResp(200, {"choices": [{"message": {"content": "STOP"}}], "usage": {}})

    monkeypatch.setattr(llm.requests, "post", fake_post)
    llm.generate("x", model="groq/openai/gpt-oss-120b", host="", max_tokens=6)
    assert seen["reasoning_effort"] == "low"
    assert seen["max_tokens"] == 6 + llm.REASONING_BUDGET


def test_non_reasoning_model_keeps_plain_request(groq_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, **kw: Any) -> FakeResp:
        seen.update(kw["json"])
        return FakeResp(200, {"choices": [{"message": {"content": "STOP"}}], "usage": {}})

    monkeypatch.setattr(llm.requests, "post", fake_post)
    llm.generate("x", model="groq/qwen/qwen3.8-27b", host="", max_tokens=6)
    assert "reasoning_effort" not in seen and seen["max_tokens"] == 6


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("about 260.9 kg【1†L1】【2†L1】.", "about 260.9 kg[1][2]."),
        ("confirms this【Calculator】.", "confirms this(calculator)."),
        ("plain [1] text", "plain [1] text"),
    ],
)
def test_gpt_oss_citations_are_normalised(raw: str, clean: str) -> None:
    assert llm._clean(raw) == clean


def test_live_mode_never_falls_back_to_templates(groq_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    # The user's rule: with a real LLM in use, a failure is an error, never a template answer.
    monkeypatch.setenv("JEV_LLM_MODE", "live")
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: FakeResp(503, {}))
    assert llm.resolve("auto")[0] == "groq"
    with pytest.raises(llm.LLMError):
        llm.generate("Passages:\n[1] x\n\nQuestion: y\nAnswer:", model="auto", host="", max_tokens=50)
    assert llm.status({"up": False, "models": []})["provider"] == "groq"
