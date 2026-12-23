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


def test_counting_targets_is_not_a_target_to_covenant():
    from impact_vision.impact.expected_impact import suggest_conditions

    data = assess_file("data/sample_decks/brightpath_microfinance.md").report_data
    assert not [c for c in suggest_conditions(data["expected_impact"]) if c["source"] == "stated target"]


def test_sample_lender_headlines_its_clients_not_its_staff():
    bundle = assess_file("data/sample_decks/brightpath_microfinance.md")
    row = bundle.report_data["expected_impact"]["outcomes"][0]
    assert row["stakeholder"] == "clients"
    assert row["factors"][0]["median"] == 45_000


# --- better or worse -------------------------------------------------------------------------

from impact_vision.impact.pipeline import assess_document  # noqa: E402
from impact_vision.impact.quantity_roles import (  # noqa: E402
    change_direction,
    is_avoided_tonnage,
    is_company_metric,
    is_denied,
    is_need_or_market,
)

TRIAL = "We treated 20,000 patients in 2024. A randomized trial with a control group found patients mortality {} by 12%, " \
        "independently verified by KPMG."


def _impact(text: str, sector: str = "healthcare"):
    bundle = assess_document(text, name="Acme", sector=sector)
    return bundle, bundle.report_data["expected_impact"]


def test_a_trial_showing_harm_is_never_ready_or_a_benefit():
    _, good = _impact(TRIAL.format("fell"))
    bundle, bad = _impact(TRIAL.format("increased"))
    assert good["gate"]["state"] == "ready" and good["outcomes"]
    assert bad["gate"]["state"] == "evidence_plan"
    assert not [o for o in bad["outcomes"] if o["kind"] == "people"]
    assert "mortality increased by 12%" in bad["adverse_changes"][0]["text"]
    assert bad["evidence_plan"][0]["kind"] == "adverse_change"
    assert any("got worse" in r for r in bad["gate"]["reasons"])


@pytest.mark.parametrize(("text", "change", "expected"), [
    ("Farmers' yields fell by 20% in the trial.", "fell by 20%", "worse"),
    ("Households cut energy costs by 23%.", "cut energy costs by 23%", "better"),
    ("Farm income rose by 30% while costs fell by 10%.", "fell by 10%", "better"),
    ("農民收入下降20%", "下降20%", "worse"),
    ("農民收入提升20%", "提升20%", "better"),
    ("Farmers received 18% higher farm-gate prices.", "18% higher", "better"),
    ("We reduced antibiotic use by 62% through vaccination.", "reduced antibiotic use by 62%", "better"),
    ("Portfolio grew by 20%.", "grew by 20%", "unclear"),
])
def test_direction_follows_the_measure_that_changed(text, change, expected):
    at = text.index(change)
    assert change_direction(text, at, at + len(change)) == expected


def test_a_company_cost_increase_is_not_a_stakeholder_harm():
    _, block = _impact("We served 5,000 farmers in 2024. Our operating costs rose by 8%.", "agriculture")
    assert block["adverse_changes"] == [] and block["outcomes"]


# --- tonnes ----------------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "tonnes", "avoided"), [
    ("Our plant emitted 900,000 tCO2e in 2024, 1% lower than 2023.", "900,000 tCO2e", False),
    ("We purchased offsets for 3,000 tCO2e.", "3,000 tCO2e", False),
    ("We cut emissions to 5,000 tCO2e.", "5,000 tCO2e", False),
    ("We reduced our emissions by 900 tCO2e.", "900 tCO2e", True),
    ("We emit 400 tCO2e and avoid 9,000 tCO2e.", "400 tCO2e", False),
    ("We emit 400 tCO2e and avoid 9,000 tCO2e.", "9,000 tCO2e", True),
    ("5,000 tCO2e avoided each year.", "5,000 tCO2e", True),
])
def test_only_avoided_tonnes_are_a_benefit(text, tonnes, avoided):
    at = text.index(tonnes)
    assert is_avoided_tonnage(text, at, at + len(tonnes)) is avoided


def test_lifetime_tonnes_are_not_multiplied_by_years():
    _, block = _impact("The plant avoids 500,000 tCO2e over its 25-year life.", "energy")
    row = next(o for o in block["outcomes"] if o["kind"] == "climate")
    assert next(f for f in row["factors"] if f["name"].startswith("Duration"))["median"] == 1.0


# --- reach -----------------------------------------------------------------------------------

def test_denied_and_need_figures_are_not_reach():
    denied = "We have not yet treated any of the 50,000 patients in the district."
    assert is_denied(denied, denied.index("50,000"))
    bundle, block = _impact(denied)
    assert not block["outcomes"] and "PI4060" not in bundle.company.reported_metrics
    _, block = _impact("40 million people in Kenya have no clinic nearby. We treated 2,000 people last year.")
    assert block["outcomes"][0]["factors"][0]["median"] == 2000
    served = "We serve 5,000 farmers who lack access to credit."
    assert not is_need_or_market(served, served.index("5,000"), served.index("farmers") + 7)


def test_latest_year_of_a_series_is_the_reach():
    bundle, block = _impact("We served 8,000 farmers in 2023 and 5,000 in 2024.", "agriculture")
    assert block["outcomes"][0]["factors"][0]["median"] == 5000
    assert bundle.company.reported_metrics["PI6372"].startswith("5,000")


def test_projections_are_never_reported_metrics():
    bundle, block = _impact("We will generate 50,000 MWh a year and will avoid 40,000 tCO2e.", "energy")
    assert not bundle.company.reported_metrics and not block["outcomes"]


def test_revenue_and_payroll_are_not_outcomes_in_the_pathway():
    assert is_company_metric("Revenue grew 32% last year.")
    assert is_company_metric("We employ 180 permanent staff, including 85 women.")
    assert not is_company_metric("We serve 45,000 clients, 68% of them women.")


# --- funding ask -----------------------------------------------------------------------------

@pytest.mark.parametrize(("text", "usd"), [
    ("Pre-money valuation of USD 40 million; raising USD 4 million.", 4_000_000),
    ("We raised USD 1 million in a seed round in 2023. We are raising $5,000,000 Series A.", 5_000_000),
    ("Series A: USD 6m.", 6_000_000),
])
def test_ask_is_the_round_being_raised(text, usd):
    _, block = _impact(text + " We served 5,000 farmers.")
    assert block["ask"]["usd"] == pytest.approx(usd)


def test_chinese_ask_and_patients_are_read():
    _, block = _impact("我們正融資5000萬港元。已服務5,000名患者，計劃服務50,000名患者。")
    assert block["ask"] and 6_000_000 < block["ask"]["usd"] < 7_000_000
    assert block["outcomes"][0]["factors"][0]["median"] == 5000
