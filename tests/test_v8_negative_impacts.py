"""v8 W1.6: negative impacts by severity × likelihood, lowered by disclosed controls."""
from __future__ import annotations

from impact_vision.impact.negative_impacts import assess_negative_impacts, plan_items
from impact_vision.impact.pipeline import assess_document, assess_file, sample_deck_path
from impact_vision.impact.report_templates.decision_report import render_decision_report


def test_disclosed_control_lowers_likelihood():
    bare = {r["id"]: r for r in assess_negative_impacts("fintech", "We lend to small farmers.")["items"]}
    managed = {r["id"]: r for r in assess_negative_impacts(
        "fintech", "We lend to small farmers and cap loans at 30% of repayment capacity.")["items"]}
    assert bare["overindebt"]["score"] == 6 and bare["overindebt"]["band"] == "high"
    assert managed["overindebt"]["controlled"] and managed["overindebt"]["score"] < 6


def test_unaddressed_material_impacts_become_questions_not_findings():
    bundle = assess_file(sample_deck_path("solar"))
    neg = bundle.report_data["negative_impacts"]
    assert any(r["id"] == "labour_supply" and not r["controlled"] for r in neg["material_unaddressed"])
    plan = bundle.report_data["expected_impact"]["evidence_plan"]
    assert any("forced or child labour" in p["action"] for p in plan)
    assert bundle.report_data["expected_impact"]["gate"]["state"] != "fails_thesis"
    assert plan_items({"material_unaddressed": []}) == []


def test_report_shows_the_table():
    html = render_decision_report(assess_file(sample_deck_path("pig-farm")).report_data)
    assert "Potential negative impacts" in html and 'class="neg"' in html


def test_agricultural_storage_does_not_inherit_livestock_risks():
    from impact_vision.impact.i18n_phrasebook import localize

    bundle = assess_document(
        "We run refrigerated warehouses for smallholders' fruit and vegetables. "
        "These crops arrive after harvest. We do not raise livestock. "
        "We cannot yet reconcile refrigerant loss. Temperature monitoring is planned.",
        name="Orchard Gate", sector="agriculture",
    )
    data = bundle.report_data
    risks = {r["id"]: r for r in data["negative_impacts"]["items"]}
    assert {"food_safety", "refrigerants", "workers"} <= risks.keys()
    assert not ({"amr", "pollution", "crop_pollution"} & risks.keys())
    assert not risks["food_safety"]["controlled"] and not risks["refrigerants"]["controlled"]
    actions = [p["action"] for p in data["expected_impact"]["evidence_plan"] if p["kind"] == "negative_control"]
    assert actions and "food" in actions[0]
    for lang in ("zh-HK", "zh-CN"):
        assert "food" not in localize(actions[0], lang)
        assert "Refrigerant" not in localize(risks["refrigerants"]["impact"], lang)
    report = render_decision_report(data).lower()
    assert "antibiotic" not in report and "manure" not in report


def test_activity_cues_and_controls_are_separate():
    # Clear operating disclosures vs future intentions, denials and incidental substrings.
    for text in ("", "We plan to raise pigs.", "We do not run a pig farm.",
                 "We make pigment.", "Livestock-free crops.", "We cultivate partnerships."):
        risks = {r["id"] for r in assess_negative_impacts("agriculture", text)["items"]}
        assert "workers" in risks
        assert not (risks & {"amr", "pollution", "crop_pollution", "food_safety", "refrigerants"})
    crops = assess_negative_impacts("farming", "We grow vegetables and use integrated pest management.")
    assert any(r["id"] == "crop_pollution" and r["controlled"] for r in crops["items"])
    assert not any(r["id"] in {"pollution", "amr"} for r in crops["items"])
    managed = assess_negative_impacts("food", "We run cold-storage facilities with temperature logs.")
    assert any(r["id"] == "food_safety" and r["controlled"] for r in managed["items"])
    assert not any(r["id"] == "refrigerants" and r["controlled"] for r in managed["items"])
    assert "food_safety" in {r["id"] for r in assess_negative_impacts("agriculture", "我們經營冷庫。")["items"]}


def test_explicit_livestock_and_pig_farm_preserve_relevant_risks():
    for sector, text in (("livestock", ""), ("agriculture", "Our pig farm reports antibiotic use.")):
        result = assess_negative_impacts(sector, text)
        assert {"amr", "pollution"} <= {r["id"] for r in result["material_unaddressed"]}
    pig = assess_file(sample_deck_path("pig-farm")).report_data["negative_impacts"]
    managed = {r["id"] for r in pig["items"] if r["controlled"] and r["evidence"]}
    assert {"amr", "pollution"} <= managed


def test_greenwashing_2_judges_claims_not_gaps():
    from pathlib import Path

    green = assess_file(Path(__file__).parent / "golden_decks" / "greenvibe.md")
    review = green.report_data["greenwashing"]["claims_review"]
    assert review["score"] >= 60 and review["flagged"] >= 3
    assert any(c["generic_environmental"] for c in review["claims"])
    assert "claims likely misleading" in green.report_data["expected_impact"]["gate"]["reasons"][0]
    honest = assess_file(Path(__file__).parent / "golden_decks" / "belajar_edtech.md")
    assert honest.report_data["greenwashing"]["claims_review"]["score"] < 30
    html = render_decision_report(green.report_data)
    assert "Claims that drive the risk" in html
