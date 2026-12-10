"""The dashboard catch-all route: no files outside web/dist, no HTML for unknown API paths."""

import pytest
from fastapi.testclient import TestClient

from jev_cot.lab.server import app

client = TestClient(app)

TRAVERSALS = [
    "/%2e%2e/%2e%2e/pyproject.toml",
    "/%2e%2e%2f%2e%2e%2fpyproject.toml",
    "/..%2F..%2Fpyproject.toml",
    "/assets/%2e%2e/%2e%2e/%2e%2e/pyproject.toml",
]


@pytest.mark.parametrize("path", TRAVERSALS)
def test_traversal_never_serves_project_files(path: str) -> None:
    r = client.get(path)
    assert "[project]" not in r.text


@pytest.mark.parametrize("path", ["/api/nope", "/api/usecases/nope/deeper", "/api"])
def test_unknown_api_route_is_404_json(path: str) -> None:
    r = client.get(path)
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/json")
