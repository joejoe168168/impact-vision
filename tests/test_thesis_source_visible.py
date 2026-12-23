"""Which fund thesis file was used is visible; a ./data/fund_thesis.yaml picked up from the CWD warns."""

from __future__ import annotations

from impact_vision.impact.fund_thesis import load_fund_thesis
from impact_vision.impact.pipeline import assess_document, format_summary

DOC = "# Solution\nWe sell solar lamps to 2,000 households in Kenya.\n"
THESIS = "fund:\n  name: Stray Fund\nsdg_weights:\n  7: 1.0\n"


def test_cwd_thesis_is_reported_and_warned(tmp_path, monkeypatch):
    monkeypatch.delenv("IMPACT_VISION_FUND_THESIS", raising=False)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "fund_thesis.yaml").write_text(THESIS, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    thesis = load_fund_thesis()
    assert thesis.name == "Stray Fund" and thesis.found_via == "cwd"
    assert thesis.source_path == str((tmp_path / "data" / "fund_thesis.yaml").resolve())
    bundle = assess_document(DOC, name="Sunco", sector="energy")
    summary = bundle.summary()
    assert summary["fund_thesis"]["found_via"] == "cwd" and summary["fund_thesis"]["path"].endswith("fund_thesis.yaml")
    assert any(w["code"] == "thesis_from_cwd" for w in bundle.report_data["warnings"])
    text = format_summary(bundle)
    assert "Stray Fund" in text and "working directory" in text


def test_explicit_thesis_is_reported_without_warning(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "mine.yaml"
    path.write_text(THESIS.replace("Stray", "My"), encoding="utf-8")
    bundle = assess_document(DOC, name="Sunco", sector="energy", thesis_path=path)
    assert bundle.summary()["fund_thesis"]["found_via"] == "explicit"
    assert not bundle.report_data["warnings"]
    assert "via --thesis" in format_summary(bundle)
