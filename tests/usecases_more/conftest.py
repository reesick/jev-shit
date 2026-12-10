"""Shared fixtures for the marketing and healthcare use-case tests."""

from __future__ import annotations

import pytest

from jev_cot.lab.usecases import healthcare, marketing
from jev_cot.lab.usecases.base import Ctx, Engine


@pytest.fixture(scope="session")
def mkt() -> Engine:
    return Engine(marketing.MARKETING)


@pytest.fixture(scope="session")
def hc() -> Engine:
    return Engine(healthcare.HEALTHCARE)


@pytest.fixture(scope="session")
def mdata() -> marketing.MarketingData:
    return marketing.build_data(42)


@pytest.fixture(scope="session")
def hdata() -> healthcare.HealthData:
    return healthcare.build_data(42)


@pytest.fixture(scope="session")
def jev_model():
    """The trained JEV gate, or skip when the model files are not present."""
    from jev_cot.lab.usecases.gates import get_jev

    try:
        model = get_jev()
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"JEV model failed to load: {exc}")
    if model is None:
        pytest.skip("artifacts/lab/jev_model is not present")
    return model


def ctx_of(q) -> Ctx:
    return Ctx(q.role, q.dept, q.user_id)
