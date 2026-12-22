"""Investor contribution recognises RMB / CNY / ¥ / 元 amounts (and the old currencies still work)."""

from __future__ import annotations

import pytest

from impact_vision.impact.contribution_split import investor_contribution


def _level(text: str, channel: str) -> int:
    return next(c["level"] for c in investor_contribution(text)["channels"] if c["id"] == channel)


@pytest.mark.parametrize("text", [
    "The fund provides a technical assistance budget of RMB 3 million.",
    "The fund provides a technical assistance budget of CNY 3m.",
    "The fund provides a technical assistance grant of ¥3,000,000.",
    "The fund provides a technical assistance budget of 300万元.",
    "The fund provides a TA budget of USD 250k.",
    "The fund provides a technical assistance facility of HK$ 2 million.",
    "Example Fund commits RMB 3 million of technical assistance to farmer training.",
])
def test_ta_budget_in_any_currency_is_level_two(text):
    assert _level(text, "engage") == 2


def test_chinese_ta_budget():
    assert _level("基金提供技术援助预算300万元，用于养殖户培训。", "engage") == 2


def test_co_investment_and_guarantee_in_rmb():
    assert _level("Our ticket unlocks a further RMB 20 million from a local bank.", "grow") == 2
    assert _level("A guarantee of RMB 5 million covers first-cycle losses.", "flexible") == 2


def test_no_amount_no_level_two():
    assert _level("We may offer technical assistance later.", "engage") == 1
