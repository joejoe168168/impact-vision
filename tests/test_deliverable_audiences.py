"""Release contract for bundles, publication boundaries and technical reports."""
from __future__ import annotations

import json

import pytest

from impact_vision.impact.ai_provenance import marking_from_html
from impact_vision.impact.pipeline import assess_document, write_deliverables
from impact_vision.impact.report_templates import pdf

DECK = "Solar Ltd sells solar lamps. We connected 87,654 households in 2024."


@pytest.fixture
def bundle():
    return assess_document(DECK, name="Solar Ltd", source_label="PRIVATE_DECK.pdf")


@pytest.fixture
def printed(monkeypatch):
    # No browser dependency. Check the actual HTML supplied to each PDF job.
    pages = {}

    def print_report(html, path):
        pages[path.name] = html
        path.write_bytes(b"test print")
        return path, "test"

    monkeypatch.setattr(pdf, "html_to_pdf", print_report)
    return pages


@pytest.mark.parametrize("audience", ["full", "ic"])
def test_internal_bundle_prints_all_five_html_reports(tmp_path, bundle, audience, printed):
    bundle.report_data["audience"] = audience
    files = write_deliverables(bundle, tmp_path, pdf=True, lang="zh-HK", include_docx=False, include_data=False)
    kinds = {"impact_report", "ic_memo", "ic_onepager", "dd_report", "technical_report"}
    expected = {f"solar_ltd_{kind}.{ext}" for kind in kinds for ext in ("html", "pdf")}
    summary = tmp_path / "solar_ltd_summary.json"
    assert {p.name for p in files} == expected | {summary.name, "solar_ltd_manifest.json"}
    assert json.loads(summary.read_text(encoding="utf-8"))["files"] == [p.name for p in files]
    assert set(printed) == {f"solar_ltd_{kind}.pdf" for kind in kinds}
    for filename, html in printed.items():
        assert html == (tmp_path / filename).with_suffix(".html").read_text(encoding="utf-8")
        assert marking_from_html(html)
    assert "影響力技術報告" in printed["solar_ltd_technical_report.pdf"]


@pytest.mark.parametrize("audience,report_type", [
    ("public", ""), ("full", "PUBLIC"), ("ic", "public_summary"), ("lp", ""),
    ("regulator", ""), ("full", "lp_ready"),
])
def test_external_bundle_emits_only_its_selected_report(tmp_path, bundle, audience, report_type, printed):
    bundle.report_data.update(audience=audience, report_type=report_type)
    files = write_deliverables(bundle, tmp_path, pdf=True)
    assert [p.name for p in files] == ["solar_ltd_impact_report.html", "solar_ltd_impact_report.pdf"]
    assert files == bundle.files and set(tmp_path.iterdir()) == set(files)
    assert list(printed.values()) == [files[0].read_text(encoding="utf-8")]
    if audience == "public" or "public" in report_type.lower():
        html = next(iter(printed.values()))
        assert "aggregate scores only" in html and "PRIVATE_DECK" not in html and "87,654" not in html


def test_public_manifest_excludes_prior_files_and_warns_without_deleting(tmp_path, bundle, caplog):
    write_deliverables(bundle, tmp_path, include_docx=False, include_data=False)
    internal = tmp_path / "solar_ltd_technical_report.html"
    original = internal.read_bytes()
    bundle.report_data["audience"] = "public"
    files = write_deliverables(bundle, tmp_path)
    assert [p.name for p in files] == bundle.summary()["files"] == ["solar_ltd_impact_report.html"]
    assert internal.read_bytes() == original
    assert "fresh output directory" in caplog.text


def test_public_report_does_not_use_a_source_filename_as_its_stem(tmp_path):
    bundle = assess_document(DECK, name="PRIVATE_DECK.pdf", audience="public")
    assert [p.name for p in write_deliverables(bundle, tmp_path)] == ["company_impact_report.html"]


def test_invalid_audience_cannot_fall_back_to_an_internal_bundle(tmp_path, bundle):
    bundle.report_data["audience"] = "external"
    with pytest.raises(ValueError, match="audience"):
        write_deliverables(bundle, tmp_path)
    assert not list(tmp_path.iterdir())


def test_optional_office_fallback_keeps_reports_and_manifest(tmp_path, bundle, monkeypatch):
    from impact_vision.impact import ic_memo, report_templates

    def unavailable(*args, **kwargs):
        raise ImportError("no office extra")

    monkeypatch.setattr(ic_memo, "render_ic_memo", unavailable)
    monkeypatch.setattr(report_templates, "render_dd_questionnaire_docx", unavailable)
    files = write_deliverables(bundle, tmp_path)
    assert not any(p.suffix == ".docx" for p in files)
    assert any(p.name.endswith("_technical_report.html") for p in files)
    assert any(p.suffix == ".csv" for p in files)
    assert set(files) == set(tmp_path.iterdir())


def test_stored_technical_report_is_internal_and_refreshes_on_signoff(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.web.app import app
    from impact_vision.web.reports_api import create_report, sign_off_report

    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path / "web"))
    deck = tmp_path / "deck.md"
    deck.write_text(DECK, encoding="utf-8")
    report = create_report(deck, name="Solar Ltd")
    assert not any(name.endswith("_manifest.json") for name in report["files"])
    filename = next(n for n in report["files"] if n.endswith("_technical_report.html"))
    url = f"/api/v1/chat/reports/{report['id']}/files/{filename}"
    with TestClient(app, base_url="http://127.0.0.1:8787") as client:
        assert not marking_from_html(client.get(url).text)["human_reviewed"]
        for audience in ("public", "lp", "regulator"):
            assert client.get(url, params={"audience": audience}).status_code == 422
        sign_off_report(report["id"], "Test Reviewer")
        assert marking_from_html(client.get(url).text)["reviewer"] == "Test Reviewer"
