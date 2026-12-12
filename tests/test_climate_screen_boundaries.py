"""Release counterexamples and positive controls for class-specific and local climate screens."""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

from pydantic import ValidationError
import pytest

from impact_vision.impact.frameworks import pcaf, sbti
from impact_vision.tools.base import ToolExecutionContext
from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool

DAY = date(2026, 12, 12)
DENIED = (
    "There is no fossil expansion policy. No forest risk screening. No board seat. "
    "No FINZ commitment. No net zero by 2050. No PCAF disclosure."
)


def _tool(framework="pcaf", action="assess", **kwargs):
    args = FrameworkInput(framework=framework, action=action, **kwargs)
    return asyncio.run(FrameworkTool().execute(args, ToolExecutionContext(cwd=Path.cwd())))


def _holding(**updates):
    values = dict(company_name="Issuer", asset_class="listed_equity", outstanding_investment_eur=10,
                  enterprise_value_eur=100, reported_emissions_tco2e=200)
    return pcaf.FinancedEmissionsInput.model_validate({**values, **updates})


@pytest.mark.parametrize("inputs", [{}, {"entries": []}, {"outstanding_investment_eur": 0},
                                     {"outstanding_investment_eur": 1, "company_name": "Missing class"}])
def test_no_implicit_position_or_input_scope(inputs):
    result = _tool(structured_inputs=inputs, reported_metrics={"OI4112": "100"})
    assert not result.is_error
    assert result.metadata["status"] == "insufficient_data"
    assert result.metadata["company_count"] == 0
    assert result.metadata["portfolio_size_eur"] is None
    assert result.metadata["total_financed_emissions_tco2e"] is None
    assert "not calculated" in result.output and "1,000,000" not in result.output


def test_drawn_zero_is_not_unknown_emissions():
    position = _holding(outstanding_investment_eur=0, enterprise_value_eur=None)
    result = _tool(structured_inputs=position.model_dump())
    assert result.metadata["portfolio_size_eur"] == 0
    assert result.metadata["total_financed_emissions_tco2e"] == 0
    assert result.metadata["entries"][0]["calculation_status"] == "zero_exposure"
    positive = _holding(reported_emissions_tco2e=0).model_dump()
    assert _tool(structured_inputs=positive).metadata["entries"][0]["calculation_status"] == "reported_input"
    positive.pop("reported_emissions_tco2e")
    incomplete = _tool(structured_inputs=positive, reported_metrics={"OI4112": "100", "OI1479": "200"})
    assert incomplete.metadata["total_financed_emissions_tco2e"] is None
    assert "withheld" in incomplete.output


@pytest.mark.parametrize("missing", [0, None])
def test_zero_or_absent_denominator_not_forced_to_full(missing):
    item = _holding(enterprise_value_eur=missing)
    gap = pcaf.calculate_financed_emissions(item)
    assert gap.attribution_factor is None and gap.financed_emissions_tco2e is None
    result = _tool(structured_inputs={"entries": [_holding().model_dump(), item.model_dump()]})
    assert result.metadata["status"] == "partial"
    assert result.metadata["total_financed_emissions_tco2e"] is None
    assert result.metadata["calculated_subtotal_tco2e"] == 20
    assert "not a portfolio total" in result.output
    assert "positive EVIC" in result.output


@pytest.mark.parametrize(("asset", "basis"), [
    ("mortgages", {"property_value_at_origination_eur": 50}),
    ("commercial_real_estate", {"property_value_at_origination_eur": 50}),
    ("business_loans", {"issuer_is_listed": False, "total_equity_and_debt_eur": 50}),
    ("corporate_bonds", {"issuer_is_listed": True, "enterprise_value_eur": 50}),
    ("project_finance", {"total_equity_and_debt_eur": 50}),
])
def test_boundaries_must_match(asset, basis):
    gap = pcaf.calculate_financed_emissions(_holding(asset_class=asset))
    assert gap.calculation_status == "insufficient_data"
    row = pcaf.calculate_financed_emissions(_holding(asset_class=asset, **basis))
    assert row.attribution_factor == 0.2 and row.financed_emissions_tco2e == 40


@pytest.mark.parametrize("asset", ["securitised_products", "use_of_proceeds", "sovereign_bonds",
                                   "sub_sovereign_debt", "motor_vehicle_loans"])
def test_reference_only_classes_never_inherit_evic(asset):
    row = pcaf.calculate_financed_emissions(_holding(asset_class=asset))
    assert row.calculation_status == "unsupported"
    assert row.attribution_factor is None and row.financed_emissions_tco2e is None


@pytest.mark.parametrize("invalid", [-1, float("inf"), float("nan"), True, ""])
def test_invalid_amounts_cannot_silently_select_a_fallback(invalid):
    with pytest.raises(ValidationError):
        _holding(outstanding_investment_eur=invalid)


def test_invalid_input_and_no_revenue_proxy_by_default():
    assert _tool(structured_inputs={"entries": [{"asset_class": "unknown"}]}).is_error
    no_proxy = _holding(reported_emissions_tco2e=None, company_revenue_eur=2e6, sector="energy")
    assert pcaf.calculate_financed_emissions(no_proxy).financed_emissions_tco2e is None
    enabled = no_proxy.model_copy(update={"allow_revenue_proxy": True})
    assert pcaf.calculate_financed_emissions(enabled).calculation_status == "estimated"
    assert _tool(structured_inputs=enabled.model_dump()).metadata["total_financed_emissions_tco2e"] == 900


def _claim(**overrides):
    fields = dict(company_name="Example", base_year=2020, target_year_near_term=2030,
                  near_term_pct_reduction=45, target_year_net_zero=2050, net_zero_pct_reduction=90,
                  scope1_2_covered=True, scope1_2_target_coverage_pct=95, scope3_pct_of_inventory=40,
                  scope3_covered=True, scope3_target_coverage_pct=67)
    return sbti.SBTiClaim.model_validate({**fields, **overrides})


def test_local_v1_does_not_stand_in_for_v2():
    check = sbti.check_sbti_alignment
    assert check(_claim(), today=DAY).overall_alignment == "screen_met"
    overlap = date(2027, 2, 1)
    assert check(_claim(), today=overlap).standards_accepted == ["CNZS_V2", "CNZS_V1"]
    for result in [check(_claim(standard_version="CNZS_V2"), today=overlap),
                   check(_claim(), today=date(2028, 2, 1))]:
        assert result.overall_alignment == "unsupported_version"
        assert result.thresholds_version == "none"
        assert not (result.near_term_pass or result.net_zero_pass or result.scope3_pass)


@pytest.mark.parametrize("changes", [
    {"base_year": 2026, "target_year_near_term": 2027, "near_term_pct_reduction": 5,
     "scope1_2_covered": False, "sbti_status": "removed"},
    {"target_year_near_term": 2027}, {"target_year_near_term": 2037},
    {"scope1_2_covered": False}, {"scope1_2_target_coverage_pct": 94.99},
    {"scope3_pct_of_inventory": None}, {"scope3_covered": False}, {"scope3_target_coverage_pct": 66.99},
    {"sbti_status": "expired"}, {"aligned_to_15c": False},
])
def test_withdrawal_dates_and_missing_coverage_block_positive_screen(changes):
    result = sbti.check_sbti_alignment(_claim(**changes), today=DAY)
    assert result.overall_alignment in {"screen_failed", "screen_partial"}
    assert "not SBTi validation" in result.scope_note


def _fi(**changes):
    data = dict(near_term_portfolio_coverage_2030_pct=70, portfolio_coverage_2040_pct=100,
                net_zero_target_year=2045, fossil_expansion_halt_policy=True, deforestation_flag_policy=True,
                pe_24m_onboarding_policy=True, pcaf_cat15_inventory_disclosed=True, gp_scope1_2_15c_aligned=True,
                holdings=[dict(name="A", board_seat=True, ownership_pct=40, months_since_acquisition=18,
                               invested_value_usd=30, has_sbti_validated_target=True)])
    return {**data, **changes}


def test_fi_denials_and_scope1_do_not_earn_points():
    for day in (DAY, date(2027, 1, 1), date(2028, 2, 1)):
        result = sbti.assess_sbti_finz(document_text=DENIED, reported_metrics={"OI4112": 1}, today=day)
        assert result.overall_alignment == "insufficient_data" and result.readiness_pct == 0
        assert not result.disclosure_and_ops_pass
        assert "without a specified end date" in result.transition_window_note
    routed = _tool("sbti_finz", document_text=DENIED)
    assert routed.metadata["pillars_passed"] == 0 and "not SBTi validation" in routed.output
    assert "mandatory" not in _tool("sbti_finz", "list").output
    contradictory = sbti.assess_sbti_finz(document_text=DENIED, structured_inputs=_fi(), today=DAY)
    assert contradictory.pillars_passed == 0


def test_coverage_is_not_an_automatic_target_or_onboarding_exclusion():
    result = sbti.assess_sbti_finz(structured_inputs=_fi(near_term_portfolio_coverage_2030_pct=None), today=DAY)
    assert result.grace_period_holdings == 0 and result.active_pe_alignment_pct == 100
    assert not result.near_term_2030_pass
    assert not sbti.assess_sbti_finz(structured_inputs=_fi(portfolio_coverage_2040_pct=None), today=DAY).net_zero_2050_pass
    single_flag = _fi(gp_scope1_2_15c_aligned=None)
    assert not sbti.assess_sbti_finz(structured_inputs=single_flag, today=DAY).disclosure_and_ops_pass
    repeated = _fi()
    repeated["holdings"].append({**repeated["holdings"][0], "name": " a "})
    duplicate = sbti.assess_sbti_finz(structured_inputs=repeated, today=DAY)
    assert duplicate.overall_alignment == "screen_failed"
    assert duplicate.active_pe_alignment_pct is None and not duplicate.pe_boundary_pass


def test_routed_positive_controls_are_not_validation_claims():
    routed = _tool("sbti_finz", structured_inputs=_fi())
    assert routed.metadata["overall_alignment"] == "screen_met"
    assert routed.metadata["pillars_passed"] == 5
    assert "not SBTi validation" in routed.output and "VERIFIED" not in routed.output
    assert _tool("sbti_finz", structured_inputs=_fi(deforestation_flag_policy="false")).is_error
    assert _tool("sbti", structured_inputs={"scope1_2_covered": "false"}).is_error
