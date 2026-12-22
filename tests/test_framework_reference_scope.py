"""Ensure the local screens stay distinct from published norms and calculations."""

import asyncio
from pathlib import Path

from impact_vision.impact.frameworks import giin_compass as compass
from impact_vision.impact.frameworks import impact_frontiers_norms as iprn
from impact_vision.tools.base import ToolExecutionContext
from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool


def test_iprn_keeps_official_outline_separate_from_local_checks() -> None:
    meta = iprn.list_iprn_requirements()
    assert meta["published_date"] == "2024-04-12"
    assert meta["source_url"] == "https://impactfrontiers.org/work/impact-performance-reporting"
    assert meta["sections_url"] == "https://impactreporting.org/what-to-report/"
    assert [row["number"] for row in meta["reference_sections"]] == list(range(1, 7))
    assert [row["title"] for row in meta["reference_sections"][3:]] == [
        "Governance", "Case Studies", "Independent Review",
    ]
    assert meta["reference_sections"][-1]["optional"] is True
    assert len(meta["pillars"]) == 5
    assert all(row["title"].startswith("Local ") for row in meta["pillars"])
    result = iprn.assess_iprn_alignment(
        document_text="The report was not independently verified.",
        structured_inputs={"iprn_4_1": True},
    )
    assert result["assessment_basis"] == "local_screen"
    assert result["addressed_requirements"] == 2
    assert result["total_requirements"] == 15
    assert result["coverage_pct"] == 13.3
    assert result["reference_sections"] == meta["reference_sections"]
    text = iprn.to_text(result)
    assert "not conformance or assurance" in text
    assert "6. Independent Review (optional)" in text
    assert "2027 consultation draft is not applied" in text
    assert "[OK]" not in text


def test_compass_retains_legacy_numbers_with_scope_at_point_of_use() -> None:
    meta = compass.list_giin_compass_dimensions()
    assert meta["published_date"] == "2021-05-19"
    assert meta["source_url"].endswith("/compass-the-methodology-for-comparing-and-assessing-impact/")
    assert meta["guide_url"].endswith("compass-methodology-for-service-providers.pdf#page=21")
    row = {
        "metric_id": "local",
        "unit": "tonnes",
        "direction": "lower_is_better",
        "baseline_value": 240,
        "actual_value": 180,
        "elapsed_years": 3,
        "investor_attribution_share": 0.5,
        "capital_deployed_usd": 2_000_000,
    }
    result = compass.assess_giin_compass(structured_inputs={"indicators": [row]})
    indicator = result["indicators"][0]
    assert result["assessment_basis"] == "local_proxy"
    assert indicator["scale_net_change"] == -60
    assert indicator["pace_annualized_change"] == 20
    assert indicator["efficiency_per_1m_usd"] == 15
    text = compass.to_text(result)
    assert "not official COMPASS calculations" in text
    assert "default to 100%" in text
    assert "per USD 100,000" in text and "15.00 tonnes / $1M" in text
    assert "Local checklist coverage:" in text


def test_framework_lists_and_assessments_disclose_local_scope(tmp_path: Path) -> None:
    tool = FrameworkTool()
    ctx = ToolExecutionContext(cwd=tmp_path)
    for framework, warning in (
        ("impact_frontiers", "not official IPRN section numbers"),
        ("giin_compass", "not official COMPASS calculations"),
    ):
        for action in ("list", "assess"):
            args = FrameworkInput(framework=framework, action=action, document_text="Our impact thesis.")
            result = asyncio.run(tool.execute(args, ctx))
            assert not result.is_error
            assert warning in result.output
            assert result.metadata["source_url"] in result.output
