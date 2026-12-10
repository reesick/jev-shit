"""HTTP layer: generic listing, validation, status codes."""

from __future__ import annotations

import json

import pytest

from jev_cot.lab import pipeline
from jev_cot.lab.usecases import api as usecases_api

from .cases import BAD_REQUESTS, PERMISSION_CASES

BASE = {"question": "Which students are below 75% attendance in my department?", "role": "professor", "dept": "CSE", "gate": "baseline"}


def test_list_includes_institution_with_metadata(client) -> None:
    rows = client.get("/api/usecases").json()
    inst = next(r for r in rows if r["id"] == "institution")
    assert inst["roles"] == ["director", "admin", "professor", "student"]
    assert inst["n_questions"] >= 16
    assert inst["meta"]["roles"]["professor"]["needs_group"] is True
    assert inst["meta"]["roles_are_simulated"] is True
    assert len(inst["groups"]) == 6 and inst["sample_users"]


def test_overview_shape(client) -> None:
    ov = client.get("/api/usecases/institution/overview").json()
    assert ov["totals"]["students"] == 1000 and len(ov["departments"]) == 6
    assert ov["chart"]["group_key"] == "dept"


def test_questions_endpoint(client) -> None:
    body = client.get("/api/usecases/institution/questions").json()
    assert len(body["questions"]) >= 16 and set(body["roles"]) == {"director", "admin", "professor", "student"}
    assert all("variants" not in q for q in body["questions"])


def test_unknown_use_case_is_404(client) -> None:
    for path in ("overview", "questions", "evaluation"):
        assert client.get(f"/api/usecases/nope/{path}").status_code == 404
    assert client.post("/api/usecases/nope/ask", json=BASE).status_code == 404


def test_ask_baseline_ok(client) -> None:
    r = client.post("/api/usecases/institution/ask", json=BASE)
    assert r.status_code == 200
    assert r.json()["gate"] == "baseline" and r.json()["advisory"]


def test_ask_jev_returns_decisions(client, jev) -> None:
    r = client.post("/api/usecases/institution/ask", json=BASE | {"gate": "jev"})
    body = r.json()
    assert r.status_code == 200 and body["complete"] and body["decisions"]
    assert body["steps"][-1]["action"] == "STOP"


@pytest.mark.parametrize(("role", "dept", "question", "status"), PERMISSION_CASES)
def test_role_permissions(client, role, dept, question, status) -> None:
    body = {"question": question, "role": role, "dept": dept, "gate": "baseline"}
    if role == "student":
        body["user_id"] = "S0001"
    assert client.post("/api/usecases/institution/ask", json=body).status_code == status


@pytest.mark.parametrize(("override", "status"), BAD_REQUESTS)
def test_bad_requests(client, override, status) -> None:
    assert client.post("/api/usecases/institution/ask", json=BASE | override).status_code == status


def test_laya_gate_503_when_not_installed(client, monkeypatch) -> None:
    monkeypatch.setattr(usecases_api, "gate_kwargs", lambda gate, router=False: {"laya": None})
    r = client.post("/api/usecases/institution/ask", json=BASE | {"gate": "laya"})
    assert r.status_code == 503 and "Laya is not installed" in r.json()["detail"]


def test_jev_gate_409_when_model_missing(client, monkeypatch) -> None:
    monkeypatch.setattr(usecases_api, "gate_kwargs", lambda gate, router=False: {"jev": None})
    assert client.post("/api/usecases/institution/ask", json=BASE | {"gate": "jev"}).status_code == 409


def test_evaluation_404_then_served(client, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(pipeline, "ARTIFACTS", tmp_path)
    assert client.get("/api/usecases/institution/evaluation").status_code == 404
    (tmp_path / "usecase_institution.json").write_text(json.dumps({"gates": {}}), encoding="utf-8")
    assert client.get("/api/usecases/institution/evaluation").json() == {"gates": {}}


def test_phrase_flag_degrades_when_ollama_is_down(client, monkeypatch) -> None:
    monkeypatch.setattr(usecases_api, "_ollama_phrase", lambda text, host: None)
    r = client.post("/api/usecases/institution/ask", json=BASE | {"phrase": True})
    assert r.status_code == 200 and r.json()["phrased"] is None
