"""Calendar and catalogue labels are not reported workforce or reach quantities."""
from __future__ import annotations

import pytest

from impact_vision.impact.claim_metric_mapper import map_claim_metrics
from impact_vision.impact.expected_impact import read_outcomes
from impact_vision.impact.extractors.regex_extractor import RegexExtractor
from impact_vision.impact.pipeline import assess_document


@pytest.mark.parametrize("text", [
    "The 2025 employee safety return records zero occupational fatalities.",
    "A 2024 worker safety audit recorded no incidents.",
    "The 2025 permanent employee training register is available.",
    "The 2025 staff training records are in the appendix.",
    "The 2025 employee engagement survey closed last week.",
    "FY 2025 employee disclosures are due.",
    "FY2025 clients and households",
    "The 2025 customer satisfaction report lists no figures.",
    "2025 clients report",
    "The 2025 clients report has been approved.",
    "Our 2025 households survey is incomplete.",
    "The February 2025 employee permit was renewed.",
    "The 30 June 2025 staff permit was renewed.",
    "The 2025-06-12 employee permit has expired.",
    "The 31/12/2025 clients register was archived.",
    "The IRIS+ catalogue lists OI8869 Permanent Employees: Total.",
    "See PI4060 Client Individuals: Total.",
    "IRIS reference PI 4060 clients served.",
    "The PY2025 clients register is not a measurement.",
])
def test_document_dates_and_identifier_tails_are_not_counts(text):
    assert not map_claim_metrics(text)
    assert not RegexExtractor().extract(text)
    assert read_outcomes([], text).reach is None


@pytest.mark.parametrize("text,value", [
    ("We have 2,025 employees.", 2025),
    ("We employ 2025 employees.", 2025),
    ("We employed 2025 permanent employees.", 2025),
    ("2025 employees worked here.", 2025),
    ("In 2025 we employed 80 staff.", 80),
    ("The 2025 employee safety return lists 65 employees.", 65),
    ("The June 30, 2025 employee permit covers 76 employees.", 76),
    ("The OI8869 permanent employees entry records 142 employees.", 142),
])
def test_document_labels_do_not_hide_real_workforce_counts(text, value):
    mapping, = map_claim_metrics(text)
    assert (mapping.metric_id, mapping.value) == ("OI8869", value)
    claim, = RegexExtractor().extract(text)
    assert claim.metric_value == value


@pytest.mark.parametrize("text,value", [
    ("We served 2025 clients in Kenya.", 2025),
    ("2025 clients were served by our team.", 2025),
    ("2,025 clients report a rise in income.", 2025),
    ("2025 clients report that their incomes increased.", 2025),
    ("The 2025 clients report shows we served 325 clients.", 325),
    ("The PI4060 clients line shows 308 clients.", 308),
])
def test_genuine_reach_survives_a_year_shaped_count_or_header(text, value):
    mapping, = map_claim_metrics(text)
    assert (mapping.metric_id, mapping.value) == ("PI4060", value)
    result = read_outcomes([], text)
    assert result.reach and result.reach.value == value


def test_safety_return_does_not_fabricate_a_workforce_or_infer_a_zero():
    text = "The 2025 employee safety return records zero occupational fatalities."
    bundle = assess_document(text, name="Example")
    assert not {"OI8869", "OI6525"}.intersection(bundle.company.reported_metrics)
    assert not bundle.report_data["expected_impact"]["outcomes"]
    assert text in bundle.company.assessment_text
