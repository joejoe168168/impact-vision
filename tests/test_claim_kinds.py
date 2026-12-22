"""The pathway and the evidence ledger must agree on what each claim is evidence of."""

import pytest

from impact_vision.impact.quantity_roles import is_own_footprint
from impact_vision.impact.report_templates.decision_report import _claim_kind, _pathway
from impact_vision.impact.report_templates.design.strings import translator


@pytest.mark.parametrize(("text", "kind"), [
    ("We served 45,000 clients in 2025.", "output"),
    ("Client incomes rose by 18% after one year.", "outcome"),
    ("Annual revenue reached USD 4.2 million.", "company"),
    ("Our Scope 1 emissions were 120 tCO2e.", "footprint"),
])
def test_outcome_claims_are_relabelled_by_what_they_show(text, kind):
    assert _claim_kind({"category": "outcome", "text": text}) == kind


def test_targets_and_risks_keep_their_type():
    assert _claim_kind({"category": "intent", "text": "We aim to serve 90,000 clients."}) == "intent"
    assert _claim_kind({"category": "risk", "text": "Revenue may fall."}) == "risk"


def test_a_cut_in_emissions_is_not_just_the_footprint():
    assert not is_own_footprint("We reduced our Scope 1 emissions by 30%.")
    assert is_own_footprint("公司範圍一排放為 120 噸")


def test_pathway_leaves_out_company_figures_and_footprint():
    claims = [{"category": "outcome", "text": x, "evidence_strength": 2} for x in (
        "We served 45,000 clients in 2025.", "Annual revenue reached USD 4.2 million.",
        "Our Scope 1 emissions were 120 tCO2e.")]
    stages = _pathway({"company": {}, "impact_claims": claims}, translator("en"))
    assert [i["text"] for i in stages[1]["items"]] == ["We served 45,000 clients in 2025."]
    assert stages[2]["items"] == []


def test_advice_skips_metrics_the_document_already_names():
    from impact_vision.impact.database import get_metric_store
    from impact_vision.impact.gap_analysis import analyze_gaps
    from impact_vision.impact.models import Company

    text = "We have a published Client Protection Policy (OI4753) and a grievance system (OI5049)."
    gaps = analyze_gaps(Company(name="X", sector="fintech", assessment_text=text), get_metric_store())
    advice = " ".join(gaps["recommendations"])
    assert "OI4753" not in advice and "OI5049" not in advice
    assert {"OI4753", "OI5049"} <= {m["id"] for m in gaps["missing"]}  # still not a reported value
