"""Offline checks for the public impact assessment and scenario adapters."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from impact_vision.impact.models import Company
from impact_vision.impact.scenario_modeling import model_impact_scenario
from impact_vision.impact.sdk import ImpactVision


def test_sdk_assessment_has_a_serializable_utc_timestamp():
    sdk = ImpactVision(extractor_id="regex")
    before = datetime.now(timezone.utc)
    result = sdk.assess_company(Company(name="Test energy", sector="energy"))
    timestamp = datetime.fromisoformat(result.model_dump(mode="json")["timestamp"])
    assert timestamp.utcoffset() == timedelta(0)
    assert before <= timestamp <= datetime.now(timezone.utc)


def test_empty_scenario_matches_baseline_and_edits_never_mutate_company():
    company = Company(name="Test energy", sector="energy", reported_metrics={"OI4112": "80 tCO2e"})
    original = company.model_dump()
    baseline = ImpactVision(extractor_id="regex").assess_company(company).five_dimensions
    result = model_impact_scenario(company)
    assert result.baseline_score == result.projected_score == round(baseline.overall_score, 2)
    assert result.delta == result.pct_change == 0
    assert result.dimension_deltas == dict.fromkeys(("what", "who", "how_much", "contribution", "risk"), 0)
    modified = model_impact_scenario(
        company, add_metrics={"PI4060": "120"}, remove_metrics=["OI4112"], change_sector="agriculture",
    )
    assert modified.baseline_score == result.baseline_score
    assert company.model_dump() == original


def test_mcp_verification_routes_requested_target_instead_of_silent_fallback():
    from impact_vision.impact.mcp_server import verification_prep

    assert "Target verifier: ifc_opim" in asyncio.run(verification_prep("Example"))
    for framework, label in (("OPIM", "ifc_opim"), ("ifc_opim", "ifc_opim"), ("BlueMark", "bluemark"),
                             ("AA1000", "aa1000"), ("general", "general")):
        output = asyncio.run(verification_prep("Example", framework=framework))
        assert f"Target verifier: {label}" in output
        assert ("AA1000 ASSURANCE READINESS" in output) == (label == "aa1000")
    with pytest.raises(ValueError, match="Invalid verification framework"):
        asyncio.run(verification_prep("Example", framework="unsupported"))
