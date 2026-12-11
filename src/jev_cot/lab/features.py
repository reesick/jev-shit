"""
jev_cot.lab.features
====================
On/off switches for each part of JEV Lab, read from the environment (``.env``). Every part can be
turned off on its own; a disabled part answers with a clear "switched off" message instead of
failing.

    JEV_ENABLE_JEV=yes|no     the trained JEV gate (default yes)
    JEV_ENABLE_LAYA=yes|no    the optional Laya router/gate (default yes)
    JEV_LLM_MODE=live|template  real LLM calls, or templates with no network (default live)

``live`` mode never falls back to templates: an LLM failure is reported as an error.
"""

from __future__ import annotations

import os
from typing import Any

from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv(usecwd=True))

_YES = {"yes", "y", "true", "1", "on"}
_NO = {"no", "n", "false", "0", "off"}

JEV_OFF = "JEV is switched off in .env (JEV_ENABLE_JEV=no)."
LAYA_OFF = "Laya is switched off in .env (JEV_ENABLE_LAYA=no)."


def _flag(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip().lower()
    if value in _YES:
        return True
    if value in _NO:
        return False
    raise ValueError(f"{name} must be yes or no, not {raw!r}")


def jev_enabled() -> bool:
    return _flag("JEV_ENABLE_JEV")


def laya_enabled() -> bool:
    return _flag("JEV_ENABLE_LAYA")


def jev_missing_detail() -> str:
    return JEV_OFF if not jev_enabled() else "The JEV model is not trained yet. Run the experiment first."


def laya_missing_detail() -> str:
    return LAYA_OFF if not laya_enabled() else "Laya is not installed. Run: uv sync --extra laya  (then restart)"


def snapshot() -> dict[str, Any]:
    from jev_cot.lab.llm import template_mode

    return {"jev": jev_enabled(), "laya": laya_enabled(), "llm_mode": "template" if template_mode() else "live"}
