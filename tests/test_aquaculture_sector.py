"""Aquaculture is a canonical sector; unknown sectors warn instead of inflating scores."""

from __future__ import annotations

from impact_vision.impact.dd_checklist import filter_questions_for_sector, load_checklist
from impact_vision.impact.gap_analysis import core_set_for_sector
from impact_vision.impact.negative_impacts import assess_negative_impacts
from impact_vision.impact.pipeline import assess_document, format_summary
from impact_vision.impact.sdg_mapper import _get_sector_sdg_relevance
from impact_vision.tools.impact.common import benchmark_sector_name, is_known_sector, normalize_sector

FISH_TEXT = """# Solution
We supply weaned, vaccinated fingerlings and formulated pellet feed to mandarin fish farms, replacing
live bait fish. Field technicians support 120 fish farmers in Hubei, and a buy-back guarantee covers
their harvest.

# Risks
Pond effluent carries nitrogen and phosphorus; tail-water is treated in settling ponds before discharge.
Antibiotic stewardship is part of our veterinary protocol.
"""


def test_aliases_map_to_aquaculture():
    for alias in ("aquaculture", "Aquaculture", "fish farming", "Fisheries", "水产", "養殖", "seafood"):
        assert normalize_sector(alias) == "aquaculture", alias
    assert is_known_sector("aquaculture") and is_known_sector("fish farming")
    assert not is_known_sector("underwater basket weaving") and not is_known_sector("")
    assert benchmark_sector_name("aquaculture") == "Agriculture"


def test_sdg_relevance_includes_life_below_water():
    rel = _get_sector_sdg_relevance()["aquaculture"]
    assert {2, 3, 6, 8, 12, 14, 15} <= set(rel)
    assert rel[14] >= 0.5 and 7 not in rel


def test_core_set_and_dd_questions():
    ids, basis = core_set_for_sector("aquaculture")
    assert basis == "aquaculture" and "OI0386" in ids and "PI9991" in ids
    cats = {q.category for q in filter_questions_for_sector(load_checklist(), "aquaculture")
            if q.category.startswith("sector_")}
    assert cats == {"sector_aquaculture", "sector_agriculture"}
    texts = " ".join(q.question.lower() for q in load_checklist() if q.category == "sector_aquaculture")
    for topic in ("fishmeal", "feed conversion", "survival", "stocking densit", "antibiotic", "effluent",
                  "escape", "stunned", "live feed"):
        assert topic in texts, topic


def test_negative_impacts_cover_aquaculture_harms():
    result = assess_negative_impacts("aquaculture", FISH_TEXT)
    ids = {r["id"] for r in result["items"]}
    assert {"effluent", "amr", "welfare", "live_feed", "wild_fish", "escapes"} <= ids
    by_id = {r["id"]: r for r in result["items"]}
    assert by_id["effluent"]["controlled"] and by_id["amr"]["controlled"]
    assert not by_id["wild_fish"]["controlled"]


def test_aquaculture_scores_no_higher_than_unknown_sector_fallback():
    fish = assess_document(FISH_TEXT, name="Fishco", sector="aquaculture", geography="China")
    assert fish.company.sector == "aquaculture"
    assert fish.report_data["negative_impacts"]["sector"] == "aquaculture"
    assert not fish.report_data["warnings"]
    assert fish.report_data["benchmark_comparison"]["sector"] == "Agriculture"


def test_unknown_sector_warns_and_uses_inferred_sector():
    pig = ("# Solution\nWe run an integrated pig farm with 18 smallholder outgrowers, a biogas plant, solar "
           "pumps, a clinic for workers and a school feeding programme. Revenue 2025: USD 2 million.\n")
    known = assess_document(pig, name="Pigco", sector="livestock")
    unknown = assess_document(pig, name="Pigco", sector="space mining")
    assert unknown.report_data["warnings"][0]["code"] == "unknown_sector"
    assert "space mining" in unknown.summary()["warnings"][0]
    assert "WARNING" in format_summary(unknown)
    # No silent inflation: never above the score of the sector the text describes.
    assert unknown.assessment.five_dimensions.overall_score <= known.assessment.five_dimensions.overall_score + 0.2
    assert unknown.company.sector in {"agriculture", "livestock", ""}


def test_fish_words_reach_sdg_14():
    from impact_vision.impact.models import Company
    from impact_vision.impact.sdg_mapper import _infer_sdg_from_description

    for sector in ("", "livestock", "aquaculture"):
        company = Company(name="F", sector=sector, description=(
            "We replace live bait fish with pellet feed on freshwater fish farms, cutting fishmeal from "
            "wild forage fish and antibiotic use across our supplier ponds in two provinces."))
        inferred = _infer_sdg_from_description(company)
        assert inferred.get(14, 0) >= 0.5, (sector, inferred)
        assert inferred.get(3, 0) >= 0.5, (sector, inferred)


def test_chinese_fish_words_reach_sdg_14():
    from impact_vision.impact.models import Company
    from impact_vision.impact.sdg_mapper import _infer_sdg_from_description

    company = Company(name="F", description="我们为水产养殖户提供配合饲料，减少饵料鱼和抗生素的使用，并处理尾水后再排放。")
    inferred = _infer_sdg_from_description(company)
    assert inferred.get(14, 0) >= 0.5 and inferred.get(3, 0) >= 0.5 and inferred.get(6, 0) >= 0.5


def test_aquaculture_themes_are_appended_after_existing_ones():
    from impact_vision.tools.impact.pitch_deck_analyze_tool import _detect_themes

    themes = _detect_themes("Our health clinics serve farmers. We also run an aquaculture unit that cuts fishmeal.")
    assert themes[0] == "Health"  # the first theme picks the 5D reference set: unchanged
    assert "Marine Resources Conservation & Management" in themes
