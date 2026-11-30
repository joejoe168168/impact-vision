"""Target / commitment sentences never become reported IRIS+ values (and a headcount
does not drive an unrelated SDG when the sector is known)."""

from __future__ import annotations

import pytest

from impact_vision.impact.claim_metric_mapper import map_claim_metrics
from impact_vision.impact.extractors.regex_extractor import RegexExtractor
from impact_vision.impact.pipeline import assess_document


@pytest.mark.parametrize("sentence", [
    "By year 3 the programme targets 1,300 to 2,700 farm households served.",
    "The company aims to serve 5,000 households by the end of year 2.",
    "We plan to reach 12,000 customers within three years.",
    "The programme is targeting 40,000 clients served in Kenya.",
])
def test_target_sentences_are_commitments_and_never_mapped(sentence):
    claims = RegexExtractor().extract(sentence)
    assert claims and all(c.category == "commitment" for c in claims)
    assert map_claim_metrics(sentence) == []


@pytest.mark.parametrize("sentence", [
    "We served 2,700 households with clean cookstoves in 2025.",
    "Our insurance plans reached 3,000 customers last year.",
])
def test_results_are_still_mapped(sentence):
    assert map_claim_metrics(sentence), sentence


def test_targets_do_not_make_energy_the_top_sdg_for_a_fish_farm():
    text = ("# Solution\nWe supply weaned fingerlings and pellet feed to mandarin fish farms, replacing live bait "
            "fish.\n\n# Targets\nBy year 3 the programme targets 1,300 to 2,700 farm households served, with margin "
            "at least RMB 8,000 per mu above the comparison group.\n")
    bundle = assess_document(text, name="Fishco", sector="aquaculture")
    assert "PI7954" not in bundle.company.reported_metrics
    assert any("2,700" in t for t in bundle.report_data["expected_impact"]["targets"])


def test_headcount_metric_does_not_lift_unrelated_goal_for_known_sector():
    text = "# Results\nWe served 2,700 households with pellet feed and fingerlings for their fish ponds in 2025.\n"
    fish = assess_document(text, name="Fishco", sector="aquaculture")
    assert fish.company.reported_metrics.get("PI7954")
    sdg7 = next(a for a in fish.assessment.sdg_alignments if a.goal == 7)
    assert "PI7954" not in sdg7.matched_metrics
    energy = assess_document(text.replace("pellet feed and fingerlings for their fish ponds", "solar home systems"),
                             name="Sunco", sector="energy")
    sdg7e = next(a for a in energy.assessment.sdg_alignments if a.goal == 7)
    assert "PI7954" in sdg7e.matched_metrics


def test_short_horizon_forms_count_as_targets():
    sentence = "Margin rises across an estimated 1,300 to 2,700 farm households served by Y3."
    assert map_claim_metrics(sentence) == []
    assert RegexExtractor().extract(sentence)[0].category == "commitment"
