"""A number's role decides whether it is evidence: result, plan or the company's own payroll."""

from __future__ import annotations

import pytest

from impact_vision.impact.claim_metric_mapper import map_claim_metrics
from impact_vision.impact.expected_impact import read_outcomes
from impact_vision.impact.pipeline import assess_file
from impact_vision.impact.quantity_roles import is_forward_looking, is_own_workforce, split_result_from_plan


@pytest.mark.parametrize("text", [
    "In 2025 we served 5,000 farmers, exceeding our targets.",
    "Our insurance plans reached 3,000 customers last year.",
    "We trained 1,200 teachers against a target of 1,000.",
    "By 2024 we had connected 9,000 households.",
])
def test_completed_results_that_mention_plans_stay_results(text):
    assert not is_forward_looking(text)


@pytest.mark.parametrize("text", [
    "Next year's forecast is 8,500 clients.",
    "The company aims to serve 5,000 households by the end of year 2.",
    "We will generate 50,000 MWh and avoid 40,000 tCO2e.",
    "The project is expected to avoid 40,000 tCO2e.",
    "Year 5: 1,000,000 customers.",
    "Target: 60,000 students by 2028.",
    "計劃服務50,000名長者。",
    "力争覆盖5万名患者",
])
def test_intentions_are_forward_looking(text):
    assert is_forward_looking(text)
    assert map_claim_metrics(text) == []


@pytest.mark.parametrize(("text", "reach"), [
    ("We served 4,000 students in 2024 and will serve 60,000 students by 2028.", 4000),
    ("我們已服務12,000名長者，計劃服務50,000名長者。", 12000),
])
def test_result_and_plan_in_one_sentence_are_read_apart(text, reach):
    head, tail = split_result_from_plan(text)
    assert head in text and tail in text  # both still trace to the source
    out = read_outcomes([], text)
    assert out.reach and out.reach.value == reach
    assert out.targets


def test_staff_headcount_is_not_reach():
    text = "We employ 180 permanent staff, including 85 women."
    at = text.index("85")
    assert is_own_workforce(text, at, len(text) - 1)
    assert read_outcomes([], text).reach is None


@pytest.mark.parametrize("text", [
    "We employ 200 formerly homeless women in our bakery.",
    "Our team of nurses treated 9,000 women.",
])
def test_jobs_as_impact_and_people_served_by_staff_still_count(text):
    assert read_outcomes([], text).reach is not None


def test_sample_lender_headlines_its_clients_not_its_staff():
    bundle = assess_file("data/sample_decks/brightpath_microfinance.md")
    row = bundle.report_data["expected_impact"]["outcomes"][0]
    assert row["stakeholder"] == "clients"
    assert row["factors"][0]["median"] == 45_000
