"""Regulatory claim guards. Synthetic inputs only; no filing or certification."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from impact_vision.impact.frameworks import esrs
from impact_vision.impact.frameworks.eu_taxonomy import EconomicActivity, assess_taxonomy_alignment
from impact_vision.impact.frameworks.hk_taxonomy import screen_hk_taxonomy
from impact_vision.impact.frameworks.uk_sdr_impact import (
    assess_uk_sdr_impact,
    list_uk_sdr_impact_criteria,
    to_text,
)
from impact_vision.tools.base import ToolExecutionContext
from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool


def _screen(framework, inputs, text=""):
    args = FrameworkInput(
        framework=framework, action="assess", structured_inputs=inputs, document_text=text
    )
    return asyncio.run(FrameworkTool().execute(args, ToolExecutionContext(cwd=Path.cwd())))


_ACTIVITY = {
    "name": "Solar generation",
    "nace_code": "D35.11",
    "eligible": True,
    "substantial_contribution": True,
    "dnsh_pass": True,
    "revenue_share_pct": 8,
    "capex_share_pct": 7,
    "opex_share_pct": 5,
}


@pytest.mark.parametrize(
    "activity,corporate,aligned",
    [
        (None, None, False),
        (False, None, False),
        (False, True, False),
        (True, False, False),
        (True, None, True),
        (True, True, True),
        (None, True, True),
    ],
)
def test_taxonomy_requires_positive_safeguards_without_contradiction(activity, corporate, aligned):
    row = EconomicActivity(**_ACTIVITY, minimum_safeguards=activity)
    result = assess_taxonomy_alignment("Test", [row], minimum_safeguards_corporate=corporate)
    assert (result.revenue_eligible_pct, result.capex_eligible_pct, result.opex_eligible_pct) == (8, 7, 5)
    actual = result.revenue_aligned_pct, result.capex_aligned_pct, result.opex_aligned_pct
    assert actual == ((8, 7, 5) if aligned else (0, 0, 0))
    assert any("Minimum Safeguards" in gap for gap in result.findings) is not aligned


@pytest.mark.parametrize("framework", ["eu_taxonomy", "hk_taxonomy"])
def test_framework_tool_does_not_invent_taxonomy_attestation(framework):
    for inputs in (
        {"activities": [_ACTIVITY]},
        {"activities": [dict(_ACTIVITY, minimum_safeguards=True)], "minimum_safeguards_corporate": "false"},
    ):
        result = _screen(framework, inputs)
        assert not result.is_error
        alignment = result.metadata.get("alignment", result.metadata)
        assert alignment["revenue_aligned_pct"] == 0
        assert alignment["revenue_eligible_pct"] == 8


def test_hk_reuses_only_share_arithmetic_not_eu_rules():
    row = EconomicActivity(**_ACTIVITY, minimum_safeguards=True)
    hk = screen_hk_taxonomy("Test", activities=[row]).alignment
    eu = assess_taxonomy_alignment("Test", [row])
    assert hk.revenue_aligned_pct == eu.revenue_aligned_pct == 8
    assert hk.activities[0].primary_objective is None
    assert eu.activities[0].primary_objective == "climate_mitigation"
    assert "2026/73" not in hk.model_dump_json()
    assert any("2026/73" in note for note in eu.findings)


def _flags():
    return {req["id"]: True for req in list_uk_sdr_impact_criteria()["requirements"]}


@pytest.mark.parametrize("pct", [0, 10, 69.99, -1, 101, True, "NaN", "inf", "unknown", None])
def test_sdr_boolean_cannot_override_missing_invalid_or_low_percentage(pct):
    flags = _flags()
    if pct is not None:
        flags["pct_qualifying_assets"] = pct
    result = assess_uk_sdr_impact(fund_name="Test Impact Fund", structured_inputs=flags)
    assert result["label_eligible"] is False and result["naming_rule_violation"] is True
    threshold = next(r for r in result["requirements"] if r["id"] == "sdr_threshold_70")
    assert not threshold["met"] and not threshold["evidence"]
    assert result["threshold_gap"] and result["threshold_gap"] in to_text(result)
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("pct", [70, "82.5", 100])
def test_sdr_boundary_is_inclusive_and_only_a_screen(pct):
    flags = dict(_flags(), pct_qualifying_assets=pct)
    result = _screen("uk_sdr_impact", flags)
    assert result.metadata["label_eligible"] is True
    assert result.metadata["qualifying_assets_pct"] == float(pct)
    assert result.metadata["assessment_basis"] == "screening_only"
    assert "REVIEW REQUIRED" in result.output and "ELIGIBLE" not in result.output


@pytest.mark.parametrize(
    "text,expected",
    [
        ("80% qualifying assets.", True),
        ("Qualifying assets represent 70.5% of gross assets.", True),
        ("We plan to hold 80% qualifying assets.", False),
        ("Target: 80% qualifying assets.", False),
        ("69.99% qualifying assets.", False),
        ("170% qualifying assets.", False),
        ("10% qualifying assets. 80% qualifying assets.", False),
    ],
)
def test_sdr_text_cues_require_an_asserted_unambiguous_percentage(text, expected):
    result = assess_uk_sdr_impact(structured_inputs=_flags(), document_text=text)
    assert result["label_eligible"] is expected


def test_sdr_contradictory_narrative_is_a_gap():
    result = _screen(
        "uk_sdr_impact", dict(_flags(), pct_qualifying_assets=10), "80% qualifying assets."
    )
    assert not result.metadata["label_eligible"]
    assert "conflicting" in result.metadata["threshold_gap"]


def test_revised_esrs_does_not_assign_set1_keyword_hits_to_another_regime():
    titles = " ".join(d.name for topic in esrs.ESRS_STANDARDS for d in topic.disclosures)
    original = esrs.assess_double_materiality(description=titles)
    assert original["overall_coverage_pct"] == 100
    result = _screen("esrs", {"regime": "esrs_simplified_2026"}, titles)
    revised = result.metadata
    assert revised["legal_instrument"].endswith("2026/1563")
    assert revised["coverage_status"] == "withheld_incomplete_mapping"
    assert revised["overall_coverage_pct"] is None
    assert revised["total_disclosures"] is None and revised["disclosures_addressed"] is None
    assert all(t["coverage_pct"] is None and t["gaps"] == [] for t in revised["topics"])
    assert "withheld" in result.output.lower()
    assert "%" not in result.output and "89/89" not in revised["summary"]
    assert revised["material_topics"] == original["material_topics"]


def test_unrecognised_esrs_regime_does_not_fall_back_to_set1():
    assert _screen("esrs", {"regime": "unknown"}).is_error
    with pytest.raises(ValueError, match="regime"):
        esrs.assess_double_materiality(regime="unknown")


def test_revised_esrs_reference_subset_does_not_claim_set1_rows():
    from impact_vision.impact.engagements.reporting_studio import build_content_index, completeness_check

    rows = esrs.load_simplified_datapoints()
    revised = [r for r in rows if r.catalogue_basis == "revised_reference"]
    assert {r.datapoint_id for r in revised} == {"ESRS2-GOV-1", "E1-8-S1", "E1-8-S2", "E1-8-S3"}
    assert all(r.mandatory is None for r in revised)
    assert all("2023/2772" in r.source for r in rows if r.catalogue_basis == "legacy_set_1")
    args = FrameworkInput(framework="esrs", action="list", structured_inputs={"regime": "esrs_simplified_2026"})
    listing = asyncio.run(FrameworkTool().execute(args, ToolExecutionContext(cwd=Path.cwd())))
    assert "local reference examples" in listing.output
    assert "E1-8-S1" in listing.output and "E1-6-S1" not in listing.output
    index = build_content_index("esrs", {})
    assert "Set 1" in index["basis"]
    assert not {r["topic"] for r in index["rows"]} & {"E1-8-S1", "E1-6-S1"}
    check = completeness_check("esrs", {r["topic"]: "Chapter" for r in index["rows"]})
    assert check["checklist_rows_marked"] == check["checklist_rows_total"]
    assert check["complete_pct"] is None and check["mandatory_gaps"] is None
