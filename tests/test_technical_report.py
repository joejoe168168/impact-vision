"""Technical deliverables: audience safety, snapshot fidelity and local rendering."""
from copy import deepcopy

import pytest

from impact_vision.impact.pipeline import assess_file, sample_deck_path
from impact_vision.impact.report_templates.technical_report import render_technical_report


@pytest.mark.parametrize("flags", [
    {"audience": "public"}, {"audience": "  PuBLic "}, {"audience": "lp"},
    {"audience": "unexpected"}, {"audience": "ic", "report_type": "public"},
    {"report_type": "lp_ready"}, {"report_type": "lp"}, {"report_type": "regulator"},
])
def test_external_audiences_never_receive_technical_evidence(flags):
    with pytest.raises(ValueError, match="internal") as exc:
        render_technical_report({**flags, "source_label": "private-deck.pdf", "impact_claims": [{"text": "SECRET"}]})
    assert "SECRET" not in str(exc.value) and "private-deck.pdf" not in str(exc.value)


def test_saved_values_not_rescored_or_assumed_verified():
    quote = 'A real quote <img src=x onerror="alert(1)">'
    data = {
        "audience": "ic", "company": {"name": "R&D <Inc>"}, "source_label": "multi-file",
        "impact_claims": [{"text": quote, "source_file": "a<test>.pdf", "source_page": 8},
                          {"text": "NOT SELECTED", "source_page": 17}],
        "expected_impact": {
            "methodology": {"methodology_version": "9.4", "config_hash": "ec32", "status": "illustrative"},
            "evidence_quality": {"score": 0, "verified": True}, "data_completeness_pct": 0,
            "outcomes": [{"kind": "people", "source": quote, "unit": "households",
                          "p10": 0, "p50": 10, "p90": 28, "depth_measured": False,
                          "factors": [{"name": "Attribution", "median": 0.32, "sigma": 0.16}],
                          "drivers": [{"factor": "Attribution", "share": 0.61}]}],
            "evidence_plan": [{"action": "Check records", "why": "Different dates"}],
        },
        "negative_impacts": {"items": [{"impact": "Potential loss", "controlled": False}]},
        "figure_conflicts": [{"metric_id": "M1", "values": [10, 12]}],
    }
    before = deepcopy(data)
    html = render_technical_report(data)
    assert data == before
    for value in ("R&amp;D &lt;Inc&gt;", "9.4", "ec32", "0/100", "0%", "P10", "P50", "P90", ">0<",
                  ">10<", ">28<", "households", "32%", "61%", "0.16", "a&lt;test&gt;.pdf", "p. 8",
                  "Check records", "Different dates", "Potential loss", "10 / 12", "Provisional"):
        assert value in html
    for value in ("NOT SELECTED", "p. 17", "<img ", "third-party verified", "person-years", "<script src"):
        assert value not in html


def test_no_data_is_not_a_zero_result_and_ambiguous_pages_are_not_guessed():
    html = render_technical_report({})
    assert "No quantified outcome" in html and "0/100" not in html and "Ready for IC" not in html
    html = render_technical_report({
        "impact_claims": [{"text": "Same", "source_page": 7}, {"text": "Same", "source_page": 8}],
        "expected_impact": {"outcomes": [{"kind": "people", "source": "Same"}]},
    })
    assert "<blockquote>Same</blockquote>" in html and "p. 7" not in html and "p. 8" not in html


@pytest.mark.parametrize(("lang", "heading"), [
    ("en", "Technical impact report"), ("zh-HK", "影響力技術報告"), ("zh-CN", "影响力技术报告"),
])
def test_bundled_sample_is_offline_and_translated(lang, heading):
    data = assess_file(sample_deck_path("pig-farm")).report_data
    html = render_technical_report(data, lang=lang)
    assert f'lang="{lang}"' in html and heading in html
    assert html.count("<article>") == 2 and html.count('id="ai-marking"') == 1
    assert "23%" in html and "household food-security" in html
    assert "@media print" in html and "default-src 'none'" in html
    assert '<script src=' not in html and '<link rel="stylesheet"' not in html
