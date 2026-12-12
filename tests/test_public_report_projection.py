"""Synthetic publication checks, including share links and document metadata."""

import copy
import json

import pytest

from impact_vision.impact.ai_provenance import marking_from_html
from impact_vision.impact.pipeline import assess_document
from impact_vision.impact.report_templates.decision_report import build_view, render_decision_report


@pytest.fixture
def data():
    bundle = assess_document(
        "Orchard Energy Ltd supplies PRIVATE_CLIENT with solar power. "
        "We connected 87,654 households in 2024.\n"
        "The ask\nThe fund gets a board seat and PRIVATE_TERMS first-loss capital.",
        name="Orchard Energy Ltd", source_label="PRIVATE_FILE.pdf",
    )
    report = bundle.report_data
    report["company"]["reported_metrics"]["PI7954"] = "PRIVATE_VALUE"
    report["impact_claims"].append({"text": "PRIVATE_QUOTE", "source_file": "PRIVATE_SLIDE.pptx",
                                    "source_page": 2, "extracted_by": "llm"})
    report["beneficiary_feedback"] = {"quotes": ["PRIVATE_PERSON"]}
    report["five_dimensions"]["what"]["notes"] = "PRIVATE_NOTES"
    report["sdg_alignments"] = [{
        "goal": 7, "score": 81.0, "goal_name": "PRIVATE_LABEL", "matched_metrics": ["PRIVATE_ID"],
    }]
    report["ai_usage"].update(human_reviewed=True, reviewer="PRIVATE_REVIEWER", model="PRIVATE_MODEL")
    return report


@pytest.mark.parametrize(("lang", "notice"), [
    ("en", "aggregate scores only"), ("zh-HK", "匯總評分"), ("zh-CN", "汇总评分"),
])
def test_public_report_keeps_scores_not_source_text_or_personal_metadata(data, lang, notice):
    before = copy.deepcopy(data)
    html = render_decision_report(data, audience="public", lang=lang,
                                  branding={"footer_text": "PRIVATE_FOOTER"})
    assert "Orchard Energy Ltd" in html and notice in html
    assert "SDG 7" in html and "81/100" in html
    assert f"{data['five_dimensions']['overall_score']:.1f}/5" in html
    assert "PRIVATE_" not in html and "87,654" not in html and "board seat" not in html
    assert 'id="sec-evidence"' not in html and 'id="sec-feedback"' not in html
    marking = marking_from_html(html)
    assert marking["human_reviewed"] and "reviewer" not in marking
    assert "compositeWithTrainedAlgorithmicMedia" in marking["digital_source_type"]
    assert data == before
    internal = render_decision_report(data, audience="ic")
    assert "PRIVATE_QUOTE" in internal and "PRIVATE_TERMS" in internal and "PRIVATE_REVIEWER" in internal


def test_public_view_does_not_pass_unpublished_fields_to_the_template(data):
    data["audience"] = "public"
    data["company"]["name"] = "PRIVATE_TITLE.docx"
    view = build_view(data)
    assert "PRIVATE_" not in repr(view)
    assert not view["source"] and not view["contribution"] and not view["evidence"]["claims"]


@pytest.fixture
def web(tmp_path, monkeypatch, data):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.web.app import app
    from impact_vision.web.reports_api import reports_dir

    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path))
    monkeypatch.setenv("IMPACT_VISION_SHARE_HMAC_KEY", "dummy-test-only-key")
    rid = "abcd1234abcd1234"
    folder = reports_dir() / rid
    folder.mkdir()
    record = {"id": rid, "company": "PRIVATE_RECORD", "report_data": data,
              "files": ["data.xlsx", "data.csv", "summary.json", "memo.docx"]}
    (folder / "report.json").write_text(json.dumps(record, default=str), encoding="utf-8")
    for name in record["files"]:
        (folder / name).write_bytes(b"PRIVATE_STORED_FILE")
    return TestClient(app, base_url="http://127.0.0.1:8787"), f"/api/v1/chat/reports/{rid}"


def test_public_preview_export_and_share_have_the_same_boundary(web):
    client, url = web
    share = client.post(f"{url}/share", json={"audience": "public"})
    assert share.status_code == 200, share.text
    for path in (f"{url}/view?audience=public", f"{url}/export?audience=public", share.json()["path"]):
        result = client.get(path)
        assert result.status_code == 200 and "Orchard Energy Ltd" in result.text
        assert "PRIVATE_" not in result.text
        assert "private_record" not in result.headers.get("content-disposition", "").lower()


def test_public_pdf_uses_projected_body_and_metadata(web, monkeypatch):
    import pymupdf

    from impact_vision.impact.report_templates import pdf

    # Stand in for the optional print engine only. Exercise the real PDF tagging pass.
    rendered = []

    def print_page(html, out):
        rendered.append(html)
        with pymupdf.open() as doc:
            doc.new_page()
            doc.save(out)

    monkeypatch.setattr(pdf, "_chromium", print_page)
    client, url = web
    result = client.get(f"{url}/export?audience=public&format=pdf")
    assert result.status_code == 200, result.content[:100]
    assert "PRIVATE_" not in rendered[0] and "Orchard Energy Ltd" in rendered[0]
    with pymupdf.open(stream=result.content, filetype="pdf") as doc:
        assert "PRIVATE_" not in str(doc.metadata) + doc.get_xml_metadata()
        assert "compositeWithTrainedAlgorithmicMedia" in doc.get_xml_metadata()


def test_unscoped_files_and_ic_onepager_cannot_masquerade_as_public_exports(web):
    client, url = web
    for name in ("data.xlsx", "data.csv", "summary.json", "memo.docx"):
        fmt = name.rsplit(".", 1)[1]
        assert client.get(f"{url}/export?audience=public&format={fmt}").status_code == 422
        assert client.get(f"{url}/files/{name}?audience=public").status_code == 422
        assert client.get(f"{url}/files/{name}").content == b"PRIVATE_STORED_FILE"
    for audience in ("public", "lp", "regulator", "full"):
        assert client.get(f"{url}/export?audience={audience}&format=onepager").status_code == 422
    assert client.get(f"{url}/export?audience=ic&format=onepager").status_code == 200
