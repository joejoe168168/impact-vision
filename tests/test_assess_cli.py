"""W1.1 / W1.2: `impact-vision demo` and `impact-vision assess` work offline."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact.pipeline import (
    SAMPLE_DECKS,
    assess_file,
    reflow_pdf_text,
    sample_deck_path,
)

runner = CliRunner()


@pytest.mark.parametrize("stakeholder,new_unit", [
    ("households", "depth-weighted household-years"), ("businesses", "depth-weighted business-years"),
])
def test_diff_preserves_historical_unit_without_cross_unit_delta(monkeypatch, stakeholder, new_unit):
    from impact_vision.impact import company_record

    def snapshot(p50, unit):
        return {"metadata": {"summary": {"expected_impact": {
            "kind": "people", "stakeholder": stakeholder, "p50": p50, "unit": unit,
        }}}}

    old_unit = "depth-weighted person-years"
    history = {"old": snapshot(100, old_unit), "new": snapshot(900, new_unit)}
    monkeypatch.setattr(company_record._store(), "get_assessment_by_id", history.get)
    result = runner.invoke(app, ["diff", "old", "new"])
    assert result.exit_code == 0, result.output
    assert f"100 {old_unit} -> 900 {new_unit} (delta n/a)" in result.output
    export = runner.invoke(app, ["diff", "old", "new", "--json"])
    assert export.exit_code == 0, export.output
    change = json.loads(export.output)["expected_impact_p50"]
    assert (change["from_unit"], change["to_unit"]) == (old_unit, new_unit)
    assert not change["unit"] and change["delta"] is None


@pytest.mark.parametrize("key", list(SAMPLE_DECKS))
def test_sample_decks_ship_as_pdf_and_assess(key):
    path = sample_deck_path(key)
    assert path.suffix == ".pdf" and path.is_file()
    summary = assess_file(path).summary()
    assert summary["company"] and "\n" not in summary["company"]
    assert summary["claims"] > 0
    assert summary["gate"] != "FAIL"  # fictional decks are data-light, not red flags


def test_pdf_reflow_keeps_headings_and_joins_wrapped_lines():
    text = "People & smallholders\nWe employ 142\nstaff, of whom 38% are women.\nRisks\nWe audit."
    out = reflow_pdf_text(text)
    assert "We employ 142 staff" in out
    assert out.startswith("People & smallholders\n")


def test_demo_writes_gallery_and_deliverables(tmp_path):
    result = runner.invoke(app, ["demo", "--no-open", "--out-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    index = tmp_path / "index.html"
    assert index.is_file()
    html = index.read_text(encoding="utf-8")
    for key in SAMPLE_DECKS:
        assert sample_deck_path(key).name  # sanity
    assert html.count('class="gcard"') == len(SAMPLE_DECKS)
    assert len(list(tmp_path.glob("*_impact_report.html"))) == len(SAMPLE_DECKS)
    assert "impact-vision assess" in result.output


def test_demo_rejects_unknown_deck(tmp_path):
    result = runner.invoke(app, ["demo", "--deck", "nope", "--no-open", "-o", str(tmp_path)])
    assert result.exit_code == 2


def test_assess_markdown_json(tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text(
        "SunPath Energy Ltd sells solar home systems to off-grid households in Kenya. "
        "We have connected 42,000 households. Our systems avoided 20,000 tCO2e in 2024.",
        encoding="utf-8",
    )
    out = tmp_path / "out"
    result = runner.invoke(app, ["assess", str(deck), "--json", "-o", str(out), "--audience", "lp"])
    assert result.exit_code == 0, result.output
    summary = json.loads(result.output)
    assert summary["company"] == "SunPath Energy Ltd"
    assert summary["reported_metrics"]["PI7954"] == "42,000"
    report = out / "sunpath_energy_ltd_impact_report.html"
    assert report.is_file()
    assert 'id="sec-greenwashing"' not in report.read_text(encoding="utf-8")  # LP view


@pytest.mark.parametrize("stage,kind", [("", "expected"), ("invested", "projection")])
def test_assess_save_files_the_record_and_writes_deliverables(tmp_path, stage, kind):
    from impact_vision.impact.company_record import company_timeline

    deck = tmp_path / "deck.md"
    deck.write_text("Sunlit Homes has served 12,000 households in Uganda.", encoding="utf-8")
    out = tmp_path / "out"
    args = ["assess", str(deck), "--name", "Sunlit Homes", "--save", "--period", "2025", "--json", "-o", str(out)]
    result = runner.invoke(app, args + (["--stage", stage] if stage else []))
    assert result.exit_code == 0, result.output
    assessment_id = json.loads(result.output)["assessment_id"]
    timeline = company_timeline("Sunlit Homes")
    assert timeline["stage"] == (stage or "screening")
    assert [a["id"] for a in timeline["assessments"]] == [assessment_id]
    row = timeline["outcomes"][0]
    assert (row["assessment_id"], row["record_kind"], row["period"]) == (assessment_id, kind, "2025")
    assert (out / "sunlit_homes_impact_report.html").is_file()


def test_assess_stage_keeps_funding_and_pipeline_values_separate(tmp_path, monkeypatch):
    from impact_vision.impact import pipeline
    from impact_vision.impact.storage import get_assessment_store

    deck = tmp_path / "deck.md"
    deck.write_text("Sunlit Homes has served 12,000 households in Uganda.", encoding="utf-8")
    args = ["assess", str(deck), "--stage", "seed", "-o", str(tmp_path / "out")]
    invalid = runner.invoke(app, [*args, "--save"])
    assert invalid.exit_code == 2 and "--stage" in invalid.output
    assert not (tmp_path / "out").exists()
    assert not get_assessment_store().list_assessments()
    assert not get_assessment_store().list_pipeline()

    stages = []

    def capture(bundle, *args, **kwargs):
        stages.append(bundle.company.stage)
        return []

    monkeypatch.setattr(pipeline, "write_deliverables", capture)
    assert runner.invoke(app, args).exit_code == 0
    assert stages == ["seed"]


def test_assess_errors_are_friendly(tmp_path):
    missing = runner.invoke(app, ["assess", str(tmp_path / "nope.pdf")])
    assert missing.exit_code == 1 and "No such file" in missing.output
    bad = tmp_path / "deck.xlsx"
    bad.write_text("x", encoding="utf-8")
    assert runner.invoke(app, ["assess", str(bad)]).exit_code == 1
    deck = tmp_path / "d.md"
    deck.write_text("Hello", encoding="utf-8")
    assert runner.invoke(app, ["assess", str(deck), "--audience", "everyone"]).exit_code == 2
