"""Every API response carries timing headers; /api/models/status reports the loaded models."""

from fastapi.testclient import TestClient

from jev_cot.lab.server import app

client = TestClient(app)


def test_timing_headers_on_api_responses() -> None:
    r = client.get("/api/health/live")
    assert float(r.headers["X-Response-Time-Ms"]) >= 0
    assert r.headers["Server-Timing"].startswith("app;dur=")
    assert r.headers["X-Request-Received-At"] <= r.headers["X-Responded-At"]


def test_gate_time_appears_in_server_timing() -> None:
    from jev_cot.lab.server import S

    feats = {f: 0.0 for f in S.model.features}
    r = client.post("/api/predict", json={"features": feats})
    assert r.status_code == 200
    assert "gate;dur=" in r.headers["Server-Timing"]


def test_models_status_reports_jev() -> None:
    body = client.get("/api/models/status").json()
    jev = next(m for m in body["models"] if m["id"] == "jev")
    assert jev["loaded"] and jev["load_ms"] is not None and jev["kind"] == "gate"
    assert set(body["llm"]) == {"provider", "model", "configured"}


def test_health_has_provider_neutral_llm_block() -> None:
    llm = client.get("/api/health").json()["llm"]
    assert set(llm) == {"up", "provider", "model", "models"}
