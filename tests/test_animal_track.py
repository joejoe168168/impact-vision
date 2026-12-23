"""The opt-in animal track: unweighted counts beside people / climate, never mixed in."""

from __future__ import annotations

import pytest

from impact_vision.impact.expected_impact import animal_track_enabled, assess_expected_impact
from impact_vision.impact.pipeline import assess_document, format_summary

DOC = """# Solution
In 2025 our partner farms raised 2 million mandarin fish on pellets instead of live bait, and we served
1,200 farming households.

# Evidence from comparable programmes
Each 1,000 tonnes converted avoids an estimated 0.4 to 10 billion live bait fish a year at another firm.

# Targets
By year 3 the programme targets about 20 million mandarin fish a year.
"""


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("IMPACT_VISION_ANIMAL_TRACK", raising=False)
    assert not animal_track_enabled()
    block = assess_expected_impact([], DOC, sector="aquaculture", full_text=DOC)
    assert "animals" not in block


def test_env_and_flag_turn_it_on(monkeypatch):
    monkeypatch.setenv("IMPACT_VISION_ANIMAL_TRACK", "1")
    assert animal_track_enabled() and not animal_track_enabled(False)


def test_animals_are_a_separate_track_with_results_commitments_and_context():
    off = assess_expected_impact([], DOC, sector="aquaculture", full_text=DOC, animal_track=False)
    on = assess_expected_impact([], DOC, sector="aquaculture", full_text=DOC, animal_track=True)
    # People / climate numbers and the gate are identical with or without the animal track.
    assert on["outcomes"] == off["outcomes"] and on["gate"] == off["gate"]
    assert on["outcomes"][0]["kind"] == "people" and on["outcomes"][0]["stakeholder"] == "households"
    animals = on["animals"]
    assert [(r["animal"], r["count"]) for r in animals["results"]] == [("mandarin fish", 2_000_000)]
    result = animals["results"][0]
    assert result["p10"] < result["p50"] < result["count"]  # deadweight / attribution / p(success), no depth
    assert [(r["animal"], r["count"]) for r in animals["commitments"]] == [("mandarin fish", 20_000_000)]
    assert animals["context"][0]["animal"] == "bait fish"
    assert round(animals["context"][0]["count"]) == 2_000_000_000  # geometric mean of 0.4-10 bn
    assert "unweighted" in animals["unit"] and animals["welfare_weight"] is None


def test_ratios_and_industry_totals_are_not_results():
    text = ("# Solution\nWe avoid 250 to 4,500 bait fish per mandarin fish. China produced about 1 billion "
            "mandarin fish in 2025. Per 1,000 t converted: 2 billion bait fish avoided.\n")
    block = assess_expected_impact([], text, sector="aquaculture", full_text=text, animal_track=True)
    assert block["animals"]["results"] == []


def test_pipeline_flag_and_summary():
    bundle = assess_document(DOC, name="Fishco", sector="aquaculture", animal_track=True)
    summary = bundle.summary()
    assert summary["animal_impact"]["results"][0]["animal"] == "mandarin fish"
    assert summary["expected_impact"]["kind"] == "people"  # the headline is still people
    assert "Animals (separate track" in format_summary(bundle)
    assert assess_document(DOC, name="Fishco", sector="aquaculture").summary()["animal_impact"] is None


def test_report_shows_the_animal_track_apart():
    from impact_vision.impact.report_templates.decision_report import render_decision_report

    bundle = assess_document(DOC, name="Fishco", sector="aquaculture", animal_track=True)
    html = render_decision_report(bundle.report_data)
    assert "Animals (separate track, unweighted)" in html and "mandarin fish" in html
    zh = render_decision_report(bundle.report_data, lang="zh-CN")
    assert "动物（独立追踪，未加权）" in zh


def test_cli_animals_flag(tmp_path):
    from typer.testing import CliRunner

    from impact_vision import cli

    deck = tmp_path / "fish.md"
    deck.write_text(DOC, encoding="utf-8")
    result = CliRunner().invoke(cli.app, ["assess", str(deck), "--sector", "aquaculture", "--animals",
                                          "-o", str(tmp_path / "out")])
    assert result.exit_code == 0, result.output
    assert "Animals (separate track" in result.output


@pytest.mark.parametrize("sentence", [
    "We have not yet helped any of the 10,000 chickens.",
    "We have not yet improved welfare for the 10,000 chickens on partner farms.",
    "We have never stunned any of the 10,000 fish.",
    "None of the 10,000 chickens were moved.",
    "10,000 chickens have not yet been moved to barns.",
    "我們尚未幫助 10,000 尾魚。",
])
def test_animals_not_reached_are_not_results(sentence):
    text = f"# Solution\n{sentence}\n"
    block = assess_expected_impact([], text, sector="agriculture", full_text=text, animal_track=True)
    assert not (block.get("animals") or {}).get("results")


def test_a_denial_elsewhere_does_not_hide_a_result():
    text = "# Solution\nWe have not only cut costs. In 2025 we improved welfare for 10,000 chickens.\n"
    block = assess_expected_impact([], text, sector="agriculture", full_text=text, animal_track=True)
    assert [r["count"] for r in block["animals"]["results"]] == [10_000]
