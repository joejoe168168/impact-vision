"""v2.3: don't multiply a different cohort's change into headline reach."""

import pytest

from impact_vision.impact.expected_impact import _gate, assess_expected_impact, read_outcomes
from impact_vision.impact.extractors.base import to_impact_claims
from impact_vision.impact.extractors.regex_extractor import RegexExtractor
from impact_vision.impact.pipeline import assess_file, sample_deck_path


def _score(text):
    claims = to_impact_claims(RegexExtractor().extract(text))
    return assess_expected_impact(claims, text, sector="agriculture")


@pytest.mark.parametrize(("name", "pct"), [("pig-farm", 0.23), ("solar", 0.30)])
def test_demo_uses_the_outcome_reported_for_the_headline_households(name, pct):
    row = assess_file(sample_deck_path(name)).report_data["expected_impact"]["outcomes"][0]
    assert row["depth_basis"] == "same_claim"
    assert row["depth_source"] == row["source"]
    assert next(f["median"] for f in row["factors"] if f["name"] == "Depth of change") == pct


@pytest.mark.parametrize("first", [False, True])
def test_unrelated_higher_grade_change_cannot_override_same_claim(first):
    reach = "We served 5,000 students and their test scores rose by 12%."
    other = "A controlled trial found 70% higher yields for farmers versus a control group."
    row = _score(" ".join([other, reach] if first else [reach, other]))["outcomes"][0]
    assert row["depth_source"] == reach
    assert row["depth_measured"] and not row["provisional"]
    factors = {factor["name"]: factor["median"] for factor in row["factors"]}
    assert factors["Depth of change"] == 0.12
    assert factors["Without deadweight"] < 1


@pytest.mark.parametrize("change", [
    "Revenue rose by 80%, independently verified.",
    "In 2021, student test scores rose by 24% compared with a control group.",
    "Farmers saw a 20% increase in yields versus a matched comparison group.",
    "Our separate pilot of 30 students saw a 45% increase in test scores.",
])
def test_unlinked_change_is_provisional_and_cannot_clear_the_gate(change):
    block = _score("In 2025 we served 5,000 students. " + change)
    row = block["outcomes"][0]
    assert row["depth_basis"] == "assumed_unlinked"
    assert row["provisional"] and not row["depth_measured"] and row["depth_source"] is None
    depth = next(f for f in row["factors"] if f["name"] == "Depth of change")
    assert "assumed" in depth["why"] and "not measured" in depth["why"]
    # Even an artificially narrow range and a perfect evidence score cannot override the hold.
    gate = _gate([dict(row, spread=1, evidence_level=5)], {"score": 100, "label": "strong"}, 100, None, [], [])
    assert gate["state"] == "evidence_plan"
    assert any("linked" in reason for reason in gate["reasons"])


def test_distinct_source_files_do_not_form_one_cohort():
    a = {"text": "We reached 1,000 farmers.", "source_file": "a.txt"}
    b = {"text": "Farmers' yields rose by 12%.", "source_file": "b.txt"}
    inp = read_outcomes([a, b], a["text"] + " " + b["text"])
    assert inp.depth is None and inp.depth_basis == "assumed_unlinked"


def test_assurance_is_not_a_counterfactual():
    block = _score("For 500 farmers, yields rose by 15%, independently verified.")
    row = block["outcomes"][0]
    factors = {f["name"]: f["median"] for f in row["factors"]}
    assert row["verified"] and row["depth_measured"]
    assert factors["Without deadweight"] < 1 and factors["Probability of success"] == 0.65
    assert any(item["kind"] == "comparison" for item in block["evidence_plan"])


def test_projection_and_normalized_intent_are_not_actual_reach():
    text = "We intend to provide food for 10,000 households."
    block = _score(text)
    assert not block["outcomes"] and block["targets"] == [text]
    phrase = "A service for 12,000 households."
    inp = read_outcomes([{"category": "intent", "text": phrase}], phrase)
    assert inp.reach is None and inp.targets == [phrase]


def test_household_measure_is_a_provisional_proxy_not_a_second_reach_count():
    block = _score("We served 120 people. Household income rose by 150% compared with a control group.")
    row = block["outcomes"][0]
    assert row["depth_basis"] == "household_proxy" and row["provisional"]
    assert block["gate"]["state"] == "evidence_plan"
    assert block["plausibility"][0]["kind"] == "depth_capped"


@pytest.mark.parametrize("prefix", ["", "We reached 500 students. "])
def test_unlinked_extreme_change_reports_source_not_a_fictitious_cap(prefix):
    from impact_vision.impact.i18n_phrasebook import localize

    block = _score(prefix + "Our turnover rose by 170%.")
    flag, = block["plausibility"]
    assert flag["kind"] == "depth_unlinked" and flag["severity"] == "note"
    assert flag["value"] == pytest.approx(1.7)
    assert "not used" in flag["action"] and "100%" not in flag["action"]
    assert "未採用" in localize(flag["action"], "zh-HK")
    assert "未采用" in localize(flag["action"], "zh-CN")


@pytest.mark.parametrize(("noun", "base"), [
    ("households", "household"), ("homes", "household"), ("businesses", "business"),
    ("SMEs", "business"), ("people", "person"), ("students", "person"), ("clients", "stakeholder"),
])
def test_units_follow_reach_for_forecasts_actuals_and_zero_values(noun, base):
    from impact_vision.impact.expected_impact import assess_actual_impact

    text = f"We reached 500 {noun}."
    projected = assess_expected_impact([], text)["outcomes"][0]
    actual = assess_actual_impact([], text)["outcomes"][0]
    zero = assess_actual_impact([], explicit_reach=0, explicit_stakeholder=actual["stakeholder"])["outcomes"][0]
    assert projected["unit"] == actual["unit"] == zero["unit"] == f"depth-weighted {base}-years"
    assert projected["factors"][0]["median"] == actual["factors"][0]["median"] == 500
    assert zero["p50"] == 0


@pytest.mark.parametrize(("lang", "label"), [
    ("en", "depth-weighted household-years"), ("zh-HK", "按深度加權的住戶年"), ("zh-CN", "按深度加权的住户年"),
])
def test_household_denominator_survives_rendering(lang, label):
    from impact_vision.impact.ic_memo import _impact_html
    from impact_vision.impact.report_templates.decision_report import render_decision_report
    from impact_vision.impact.report_templates.technical_report import render_technical_report

    data = assess_file(sample_deck_path("pig-farm")).report_data
    for html in (render_decision_report(data, lang=lang), render_technical_report(data, lang=lang),
                 _impact_html(data["expected_impact"], lang)):
        assert label in html
        assert "depth-weighted person-years" not in html
