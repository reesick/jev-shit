"""A misbehaving router must degrade (STOP / no domain), never crash the controller."""

from __future__ import annotations

import pytest

from .cases import MALFORMED_RESULTS

ERRORS = [RuntimeError("boom"), ValueError("bad"), TimeoutError("slow"), OSError("disk"), MemoryError()]


@pytest.mark.parametrize("exc", ERRORS, ids=lambda e: type(e).__name__)
def test_router_exception_degrades_to_stop(gate_for, exc):
    action, conf, _, _ = gate_for(raw=exc).decide({"a": 1.0})
    assert (action, conf) == ("STOP", 0.0)


@pytest.mark.parametrize("exc", ERRORS, ids=lambda e: type(e).__name__)
def test_router_exception_degrades_to_no_domain(gate_for, exc):
    dom, scores = gate_for(raw=exc).detect_domain("q")
    assert dom is None and not any(scores.values())


@pytest.mark.parametrize(("name", "raw"), MALFORMED_RESULTS, ids=[m[0] for m in MALFORMED_RESULTS])
def test_malformed_result_degrades(gate_for, name, raw):
    gate = gate_for(raw=raw) if raw is not None else gate_for(raw=lambda s, q: None)
    assert gate.decide({"a": 1.0})[0] == "STOP"
    assert gate.detect_domain("q")[0] is None
