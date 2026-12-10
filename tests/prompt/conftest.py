"""Shared fixtures for the prompt-layer tests."""

from __future__ import annotations

import pytest

fastapi_testclient = pytest.importorskip("fastapi.testclient")


@pytest.fixture(scope="module")
def client():
    from jev_cot.lab import server

    return fastapi_testclient.TestClient(server.app)


@pytest.fixture(scope="module")
def jev():
    from jev_cot.lab import server

    if server.S.model is None:
        pytest.skip("JEV model artifacts are not trained")
    return server.S.model
