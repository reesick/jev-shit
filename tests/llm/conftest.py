"""Tests must not depend on the developer's .env: default every test to live mode with no key."""

import pytest


@pytest.fixture(autouse=True)
def _live_mode_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JEV_LLM_MODE", "live")
