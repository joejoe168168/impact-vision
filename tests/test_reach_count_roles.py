"""Adverse events, money and activity volumes must not become beneficiaries."""
from __future__ import annotations

import pytest

from impact_vision.impact.claim_metric_mapper import map_claim_metrics
from impact_vision.impact.expected_impact import read_outcomes
from impact_vision.impact.pipeline import assess_document
from impact_vision.impact.report_templates.decision_report import render_decision_report


@pytest.mark.parametrize("text", [
    "There were 37 complaints from clients last year.",
    "There were 930 grievances by farmers in the last quarter.",
    "We closed 730 support tickets from users.",
    "Our records include 26 reported injuries to customers.",
    "There were 23 deaths among patients at our clinics.",
    "12 clients sustained serious injuries.",
    "200 customers lodged formal complaints.",
    "50 residents were killed in the incident.",
    "The accident injured 18 customers.",
    "Complaints were filed by 70 clients.",
    "We recorded 19 injuries involving 14 clients.",
    "37 households were displaced.",
    "有 37 名用戶投訴收費過高。",
    "We provided 530 loans to clients.",
    "The programme distributed 530 kits for students.",
    "We recorded 5,200 active service accounts in FY2025.",
    "We counted 5,200 active household accounts.",
    "We created 5,200 client accounts.",
    "We recorded 5,200 accounts for clients.",
    "We disbursed USD 12,000 to customers.",
    "We provided $850 per household.",
    "Our spending totaled KES 2 million for households.",
    "In 2025 clients discussed access barriers.",
    "We recorded 18,000 registered users.",
])
def test_non_reach_counts_do_not_feed_either_reach_or_client_metrics(text):
    result = read_outcomes([], text)
    assert result.reach is None and not result.other_reach
    assert not ({"PI4060", "PI7954", "PI6372"} & {m.metric_id for m in map_claim_metrics(text)})


@pytest.mark.parametrize("text", [
    "We supported 90 clients and received 9,000 complaints from clients.",
    "We logged 2,000 tickets from clients but served 90 clients.",
    "There were 340 complaints by clients. Our service reached 90 clients.",
    "The company served 90 clients; 1,400 clients filed complaints.",
    "235 clients suffered injuries and we served 90 clients.",
    "We transferred $300 to 90 clients.",
])
def test_guard_is_local_to_the_count_not_the_whole_sentence(text):
    result = read_outcomes([], text)
    assert result.reach and result.reach.value == 90 and not result.other_reach
    assert [(m.metric_id, m.value) for m in map_claim_metrics(text)] == [("PI4060", 90)]


@pytest.mark.parametrize("text", [
    "We helped 500 low-income customers.",
    "We treated 500 injured patients.",
    "Our platform has 500 customers.",
    "We connected 500 rural households to power.",
    "We enrolled 500 new female students.",
])
def test_genuine_beneficiaries_still_count(text):
    result = read_outcomes([], text)
    assert result.reach and result.reach.value == 500


@pytest.mark.parametrize("text", [
    "The company aims to reach 8,500 clients.",
    "Projected reach: 8,500 clients.",
    "We are targeting 8,500 clients.",
    "Next year's forecast is 8,500 clients.",
    "We are raising capital to serve 8,500 clients.",
])
def test_targets_are_not_reported_reach(text):
    result = read_outcomes([], text)
    assert result.reach is None and result.targets == [text]
    assert not map_claim_metrics(text)


def test_adverse_evidence_is_visible_for_review_not_monetized_or_published():
    adverse = "There were 2 nonfatal occupational injuries, 0 fatalities and 37 complaints from clients in 2025."
    text = "We recorded 5,200 active service accounts. Accounts are not unique customers.\n" + adverse
    bundle = assess_document(text, name="Cold Storage", sector="agriculture")
    block = bundle.report_data["expected_impact"]
    assert not block["outcomes"] and block["gate"]["state"] != "ready"
    assert "PI4060" not in bundle.company.reported_metrics
    note, = block["plausibility"]
    assert (note["kind"], note["severity"], note["sentence"]) == ("not_reach", "note", adverse)
    for lang, label in (("en", "Not counted as reach"), ("zh-HK", "未計入覆蓋"), ("zh-CN", "未计入覆盖")):
        html = render_decision_report(bundle.report_data, lang=lang)
        assert adverse in html and label in html
    assert "Not counted as reach" in render_decision_report(bundle.report_data, audience="ic")
    for audience in ("public", "lp", "regulator"):
        external = render_decision_report(bundle.report_data, audience=audience)
        assert "Not counted as reach" not in external
        if audience == "public":
            assert adverse not in external


def test_higher_complaint_volume_is_not_improved_welfare():
    result = read_outcomes([], "We served 500 clients. Complaints from clients rose by 40%.")
    assert result.reach and result.reach.value == 500
    assert result.depth is None and result.depth_basis == "assumed_unlinked"


def test_planned_maintenance_is_not_an_impact_target():
    result = read_outcomes([], "Capacity excludes planned maintenance. Planned reach: 500 clients.")
    assert result.reach is None and result.targets == ["Planned reach: 500 clients."]
