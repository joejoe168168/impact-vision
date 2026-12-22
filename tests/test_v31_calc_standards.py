"""SBTi V1.3.2, 2X fund/institution rule, and the dollar year of the carbon value."""

from __future__ import annotations

from datetime import date

import pytest

from impact_vision.impact.frameworks.sbti import SBTiClaim, check_sbti_alignment
from impact_vision.impact.frameworks.two_x import TwoXInput, assess_2x_criteria, screen_2x_from_text
from impact_vision.impact.impact_valuation import ImpactQuantity, get_value_factor, monetize_impacts


@pytest.mark.parametrize(("today", "version"), [
    (date(2026, 11, 19), "V1.3.1"), (date(2026, 11, 20), "V1.3.2"), (date(2026, 12, 22), "V1.3.2"),
])
def test_sbti_reference_follows_the_effective_date(today: date, version: str) -> None:
    refs = check_sbti_alignment(SBTiClaim(company_name="A"), today=today).references
    assert any(f"Corporate Net-Zero Standard {version}:" in r for r in refs)


MIN = dict(has_gender_governance_accountability=True, addresses_gbvh=True)


@pytest.mark.parametrize(("inputs", "qualifies"), [
    # Funds and institutions: own level AND portfolio level.
    (dict(portfolio_2x_aligned_pct=40), False),
    (dict(women_board_pct=40), False),
    (dict(women_board_pct=40, portfolio_2x_aligned_pct=29), False),
    (dict(women_board_pct=40, portfolio_2x_aligned_pct=30), True),
    # Either level may be a time-bound commitment, but not both.
    (dict(portfolio_2x_aligned_pct=40, has_time_bound_commitment=True), True),
    (dict(women_board_pct=40, has_time_bound_commitment=True), True),
    (dict(has_time_bound_commitment=True), False),
    # Two direct criteria do not replace the portfolio one.
    (dict(women_board_pct=40, women_ownership_pct=60), False),
    # 50% applies at exit and to loans to individuals.
    (dict(women_board_pct=40, portfolio_2x_aligned_pct=40, portfolio_basis="exit"), False),
    (dict(women_board_pct=40, portfolio_2x_aligned_pct=50, portfolio_basis="loans_to_individuals"), True),
])
def test_2x_fund_needs_both_levels(inputs: dict, qualifies: bool) -> None:
    result = assess_2x_criteria(TwoXInput(is_financial_intermediary=True, **MIN, **inputs))
    assert result.qualifies_2x is qualifies


@pytest.mark.parametrize(("inputs", "qualifies"), [
    (dict(women_board_pct=40), False),
    (dict(women_board_pct=40, has_time_bound_commitment=True), True),
    (dict(women_board_pct=40, women_ownership_pct=60), True),
])
def test_2x_company_needs_two_criteria_or_a_commitment(inputs: dict, qualifies: bool) -> None:
    assert assess_2x_criteria(TwoXInput(**MIN, **inputs)).qualifies_2x is qualifies


def test_2x_thresholds_vary_by_country_and_sector() -> None:
    result = assess_2x_criteria(TwoXInput(women_board_pct=40, leadership_threshold_override=45, **MIN))
    assert not next(d for d in result.dimensions if d.dimension == "Leadership").met
    assert "vary by country and sector" in result.limitations[0] and "45%" in result.limitations[0]
    assert "January 2024" in result.framework


def test_2x_commitment_from_reported_metrics() -> None:
    kw = dict(description="A fund with a gender policy and anti-harassment rules.")
    metrics = {"women_board_pct": "40%"}
    assert not screen_2x_from_text(**kw, reported_metrics=metrics).qualifies_2x
    assert screen_2x_from_text(**kw, reported_metrics={**metrics, "time_bound_commitment": "yes"}).qualifies_2x


def test_carbon_value_names_its_years_and_maintainer() -> None:
    for pathway in ("ghg_emissions", "ghg_avoided"):
        factor = get_value_factor(pathway)
        assert (factor.value_usd_per_unit, factor.year, factor.price_year) == (236.0, 2023, 2023)
    result = monetize_impacts([ImpactQuantity(pathway="ghg_emissions", amount=10)])
    assert result.total_cost_usd == 2360.0                      # 10 t x $236
    notes = " ".join(result.notes)
    assert "2023 US dollars" in notes and "Impact Value Standards Board" in notes
