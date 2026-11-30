"""A caller's description no longer narrows what the scorers read."""

from __future__ import annotations

from impact_vision.impact.pipeline import assess_document

DOC = """# Solution
We run an integrated pig farm with 18 smallholder outgrowers and a biogas plant.

# Risks
Manure run-off and antibiotic use are our main risks; we have no lagoon yet.
"""


def test_description_is_display_only_and_scores_read_the_document():
    plain = assess_document(DOC, name="Pigco", sector="livestock")
    rosy = assess_document(DOC, name="Pigco", sector="livestock",
                           description="A sustainable, climate-positive farm empowering communities.")
    assert rosy.company.description.startswith("A sustainable")
    assert rosy.company.assessment_text == plain.company.assessment_text
    assert rosy.report_data["negative_impacts"] == plain.report_data["negative_impacts"]
    assert rosy.assessment.five_dimensions.overall_score == plain.assessment.five_dimensions.overall_score
    assert any(w["code"] == "description_display_only" for w in rosy.report_data["warnings"])
    assert not plain.report_data["warnings"]
