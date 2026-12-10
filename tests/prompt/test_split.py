"""Splitting a compound prompt into sub-questions."""

from __future__ import annotations

import pytest

from jev_cot.lab.prompt_api import MAX_SUB_CHARS, split_prompt

from .cases import SPLITS


@pytest.mark.parametrize(("prompt", "expected"), SPLITS, ids=[c[0][:30] for c in SPLITS])
def test_split_table(prompt, expected):
    assert split_prompt(prompt, 8) == expected


def test_split_respects_max_decisions():
    prompt = "\n".join(f"{i}. What is item {i}?" for i in range(1, 9))
    assert len(split_prompt(prompt, 3)) == 3


def test_split_never_returns_empty():
    assert split_prompt("?!", 5) == ["?!"]


def test_split_truncates_each_sub_question():
    out = split_prompt("x" * 5000, 5)
    assert len(out) == 1 and len(out[0]) == MAX_SUB_CHARS
