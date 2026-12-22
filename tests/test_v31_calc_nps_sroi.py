"""NPS from raw answers, and SROI deductions that multiply. Arithmetic worked by hand."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from impact_vision.impact.sroi import SROIOutcome, compute_sroi
from impact_vision.tools.base import ToolExecutionContext
from impact_vision.tools.impact.beneficiary_feedback_tool import (
    BeneficiaryFeedbackInput,
    BeneficiaryFeedbackTool,
    nps_from_responses,
)


def _run(**kwargs):
    return asyncio.run(BeneficiaryFeedbackTool().execute(
        BeneficiaryFeedbackInput(**kwargs), ToolExecutionContext(cwd=Path.cwd())))


@pytest.mark.parametrize(("answers", "expected"), [
    ([10, 10, 0, 0], 0.0),               # 50% - 50%
    ([6, 6, 6], -100.0),                 # 0% - 100%
    ([9, 10], 100.0),
    ([7, 8], 0.0),                       # passives only
    ([10, 9, 8, 7, 6], 20.0),            # 2/5 - 1/5
    ([9, 7, 3], 0.0),
])
def test_nps_is_promoters_minus_detractors(answers: list[float], expected: float) -> None:
    assert nps_from_responses(answers) == expected
    result = _run(action="import", raw_data="nps\n" + "\n".join(str(a) for a in answers))
    assert not result.is_error
    assert result.metadata["feedback"]["nps"] == expected
    assert "Avg NPS" not in result.output


@pytest.mark.parametrize("bad", ["11", "-1", "45", "8.5"])
def test_values_that_are_not_a_0_to_10_answer_are_rejected(bad: str) -> None:
    result = _run(action="import", raw_data=f"nps\n10\n{bad}")
    assert result.is_error and "0 to 10" in result.output


def test_blank_and_not_answered_rows_are_left_out_of_the_base() -> None:
    result = _run(action="import", raw_data="nps,theme\n10,a\n,b\nn/a,c\n0,d")
    assert result.metadata["feedback"]["nps"] == 0.0          # 1 promoter, 1 detractor, 2 answers
    assert "2 answers" in result.output


def test_an_already_computed_nps_stays_a_separate_input() -> None:
    assert _run(action="import", raw_data=json.dumps({"nps": 45})).metadata["feedback"]["nps"] == 45
    assert _run(action="import", raw_data=json.dumps({"nps_responses": [10, 10, 0]})).metadata["feedback"]["nps"] == 33.3
    assert "NPS: -100.0" in _run(action="summary", nps_responses=[6, 6, 6]).output
    assert _run(action="analyze", nps=45, nps_responses=[10]).is_error


def _outcome(**kw) -> SROIOutcome:
    return SROIOutcome(name="x", unit_value_usd=1000, quantity_per_year=1, **kw)


def test_deductions_multiply() -> None:
    # 1,000 * (1-0.5) * (1-0.3) * (1-0.3) = 245; investment 100 -> 2.45
    report = compute_sroi(project_name="P", total_investment_usd=100, discount_rate=0.0, outcomes=[
        _outcome(deadweight_pct=50, attribution_pct=30, displacement_pct=30)])
    assert report.total_present_value_usd == pytest.approx(245.0)
    assert report.sroi_ratio == pytest.approx(2.45)
    assert report.net_present_value_usd == pytest.approx(145.0)


def test_sensitivity_is_labelled_and_computed_in_percentage_points() -> None:
    report = compute_sroi(project_name="P", total_investment_usd=100, discount_rate=0.0, outcomes=[
        _outcome(deadweight_pct=50, attribution_pct=30, displacement_pct=30, duration_years=2,
                 drop_off_pct_per_year=10)])
    # Base: 245 * (1 + 0.9) = 465.5. Deadweight 50 -> 70: 1,000*0.3*0.7*0.7 = 147; 147 * 1.9 = 279.3.
    assert report.sroi_ratio == pytest.approx(4.655)
    assert report.sensitivity["sroi_deadweight_plus_20_percentage_points"] == pytest.approx(2.793)
    # Drop-off 10 -> 30: 245 * (1 + 0.7) = 416.5.
    assert report.sensitivity["sroi_drop_off_plus_20_percentage_points"] == pytest.approx(4.165)
    assert not any(key.endswith("pct") for key in report.sensitivity)


def test_principles_are_not_assessed_until_someone_assesses_them() -> None:
    report = compute_sroi(project_name="P", total_investment_usd=1, outcomes=[])
    assert len(report.principle_checklist) == 7
    assert set(report.principle_checklist.values()) == {"not assessed"}
    partly = compute_sroi(project_name="P", total_investment_usd=1, outcomes=[],
                          principle_checklist={"be_transparent": "yes"})
    assert partly.principle_checklist["be_transparent"] == "yes"
    assert partly.principle_checklist["verify_the_result"] == "not assessed"
