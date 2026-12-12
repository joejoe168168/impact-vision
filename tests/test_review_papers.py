"""Decision-first IC memo and source-linked DD information requests."""

from __future__ import annotations

import os
import re
from copy import deepcopy
from html import escape
from pathlib import Path

import pytest

from impact_vision.impact.dd_checklist import DDChecklistResult, DDQuestion, DDQuestionMatch
from impact_vision.impact.ic_memo import render_ic_memo_html
from impact_vision.impact.pipeline import assess_file, sample_deck_path
from impact_vision.impact.report_templates.dd_report_html import render_dd_report_html


@pytest.fixture(scope="module")
def solar():
    return assess_file(sample_deck_path("solar"))


def _memo(bundle, **kwargs):
    kwargs.setdefault("expected_impact", bundle.report_data["expected_impact"])
    return render_ic_memo_html(bundle.assessment, bundle.scorecard, bundle.thesis, **kwargs)


def test_dd_priority_actions_point_to_the_actual_request():
    # Financial gaps rank first here, but the full questionnaire follows DD order within each band.
    result = DDChecklistResult(total_questions=4, unanswered=[
        DDQuestion(id="F2", category="financial_sustainability", priority="high", question="Current margin?"),
        DDQuestion(id="R1", category="risk", priority="medium", question="What might go wrong?"),
        DDQuestion(id="T1", category="impact_thesis", priority="high", question="Who benefits?"),
        DDQuestion(id="F1", category="financial_sustainability", priority="high", question="Revenue?"),
    ])
    html = render_dd_report_html(result)
    follow_up, requests = html.split('id="follow-up"')[1].split('id="questionnaire"')
    assert re.findall(r'href="#request-(\d+)"', follow_up) == ["2", "1", "4"]
    assert 'href="#request-2">Revenue?</a>' in follow_up
    assert "Audited or management financial statements" in follow_up
    assert "Written response with a source reference" in follow_up
    assert re.findall(r'class="q-id">([^<]+)', requests) == ["T1", "F1", "F2", "R1"]
    assert requests.count('class="pill warn">Open') == 4
    assert "not an adverse finding" in html and "not verified answers" in html
    assert "HIGH RISK" not in html and "Print to retain your marks" in html


def test_no_checklist_or_no_open_questions_is_not_approval():
    blank = render_dd_report_html(DDChecklistResult(total_questions=0))
    assert "No applicable questions to assess." in blank
    assert "0.0%</b> of 0" not in blank
    answered = DDQuestionMatch(question=DDQuestion(id="A", category="risk", question="Who benefits?"))
    covered = render_dd_report_html(DDChecklistResult(
        total_questions=1, addressed=[answered], coverage_pct=100, avg_evidence_level=1,
    ))
    assert "Review the matched answers" in covered
    assert "No open questions in this checklist." in covered
    for html in (blank, covered):
        assert 'id="follow-up"' not in html and 'href="#follow-up"' not in html
        assert "Request supporting evidence" not in html and "ready for IC" not in html


def test_ic_first_page_distinguishes_estimates_and_evidence_from_a_committee_decision(solar):
    html = _memo(solar)
    assert html.index('id="rec"') < html.index('id="impact2"') < html.index('id="gate"')
    assert "does not authorize an investment" in html and "not measured results" in html
    block = solar.report_data["expected_impact"]
    brief, evidence = html.split('id="impact2"')
    assert escape(block["gate"]["label"]) in brief
    assert all(escape(reason) in brief for reason in block["gate"]["reasons"])
    plan = evidence.split('id="thesis-fit"')[0]
    for item in block["evidence_plan"]:
        assert escape(item["action"]) in plan and escape(item["why"]) in plan
    assert "No binding impact targets have been set yet" in html


def test_workpapers_keep_source_strings_as_text(solar):
    marker = '<b title="a & b">review</b>'
    question = DDQuestion(id=marker, category="risk", question=marker, follow_up=marker)
    result = DDChecklistResult(total_questions=1, unanswered=[question])
    dd = render_dd_report_html(result, company_name=marker, document_label=marker, reviewer=marker)
    assert marker not in dd and dd.count(escape(marker)) >= 6
    assert 'href="#request-1"' in dd and 'id="request-1"' in dd
    block = deepcopy(solar.report_data["expected_impact"])
    block["gate"].update(reasons=[marker], note=marker)
    block["evidence_plan"][0].update(action=marker, why=marker)
    memo = _memo(solar, expected_impact=block, greenwashing_classification=marker, greenwashing_score=35)
    assert marker not in memo and memo.count(escape(marker)) >= 6


@pytest.mark.parametrize(("lang", "follow_up", "caution", "estimate"), [
    ("zh-HK", "優先跟進事項", "並不構成投資批准", "並非實測成果"),
    ("zh-CN", "优先跟进事项", "并不构成投资批准", "并非实测成果"),
])
def test_review_labels_in_both_chinese_scripts(solar, lang, follow_up, caution, estimate):
    dd = render_dd_report_html(solar.dd, lang=lang)
    memo = _memo(solar, lang=lang)
    assert follow_up in dd and "Priority follow-up" not in dd
    assert caution in memo and estimate in memo
    for html in (dd, memo):
        assert re.findall(r'href="#([^"]+)"', html)
        for target in set(re.findall(r'href="#([^"]+)"', html)):
            assert html.count(f'id="{target}"') == 1


def test_responsive_and_print_layout_when_chromium_available(solar):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        executable = os.getenv("IMPACT_VISION_CHROMIUM") or pw.chromium.executable_path
        if not Path(executable).is_file():
            pytest.skip("Install Chromium or set IMPACT_VISION_CHROMIUM")
        browser = pw.chromium.launch(executable_path=executable)
        page = browser.new_page()
        page.route("**/*", lambda route: route.abort())
        for html in (_memo(solar), render_dd_report_html(solar.dd)):
            page.emulate_media(media="screen")
            page.set_content(html)
            for width in (390, 768, 1440):
                page.set_viewport_size({"width": width, "height": 900})
                # Dense tables scroll within the table, never the whole page.
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.locator(".review-strip").is_visible()
            page.emulate_media(media="print")
            assert page.locator("aside.toc").is_hidden()
            assert page.locator("thead").first.evaluate("el => getComputedStyle(el).display") == "table-header-group"
            assert page.pdf(prefer_css_page_size=True).startswith(b"%PDF")
        browser.close()
