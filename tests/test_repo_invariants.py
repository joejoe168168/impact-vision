"""Automated enforcement of architecture, README, CI, agent-text, and domain-model invariants."""

from __future__ import annotations

import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_INV = runpy.run_path(str(ROOT / "scripts" / "check_repo_invariants.py"))


def test_readme_hygiene_invariants() -> None:
    errors = _INV["check_readme_hygiene"](ROOT)
    assert not errors, "\n".join(errors)


def test_architecture_and_registry_invariants() -> None:
    errors = _INV["check_architecture_and_registry"](ROOT)
    assert not errors, "\n".join(errors)


def test_ci_workflow_node24_invariants() -> None:
    errors = _INV["check_ci_workflows"](ROOT)
    assert not errors, "\n".join(errors)


def test_live_agent_text_invariants() -> None:
    errors = _INV["check_agent_text_invariants"](ROOT)
    assert not errors, "\n".join(errors)


def test_agent_text_linter_catches_hallucinations_and_truncation(tmp_path: Path) -> None:
    """Self-test proving the agent-text linter catches truncated CLAUDE.md, fake IRIS+ IDs, and bad actions."""
    (tmp_path / "CLAUDE.md").write_text("x" * 12_500, encoding="utf-8")
    skills = tmp_path / "src" / "impact_vision" / "skills" / "bundled" / "content"
    skills.mkdir(parents=True)
    (skills / "bad.md").write_text(
        "- OI1479: Number of smallholder farmers supported\n"
        "- PI9999: Invented metric\n"
        "- Use action='all' to scan across all frameworks.\n",
        encoding="utf-8",
    )
    errors = _INV["check_agent_text_invariants"](tmp_path)
    assert any("silently truncated" in e for e in errors)
    assert any("OI1479" in e and "contradicting catalog" in e for e in errors)
    assert any("PI9999" in e for e in errors)
    assert any("action='all'" in e for e in errors)


def test_operational_footprint_vs_beneficiary_metric_typing() -> None:
    """Codifies Ablation Failure Mode 1: corporate footprint/headcount IDs are typed apart from beneficiary & avoided-GHG metrics."""
    from impact_vision.impact.database import get_metric_store

    store = get_metric_store()
    for footprint_id in ("OI1479", "OI4112", "OI9604", "OI8869", "OI6213", "FP4761", "OD4091"):
        metric = store.get(footprint_id)
        assert metric is not None
        assert metric.is_operational_footprint_disclosure is True, f"{footprint_id} should be operational disclosure"

    for beneficiary_or_abated_id in ("PI4060", "PI3193", "OI2764"):
        metric = store.get(beneficiary_or_abated_id)
        assert metric is not None
        assert metric.is_operational_footprint_disclosure is False, (
            f"{beneficiary_or_abated_id} should not be flagged as corporate footprint disclosure"
        )


def test_greenwashing_separates_conduct_flags_from_completeness_gaps() -> None:
    """Codifies Ablation Failure Mode 2: missing sector adverse IDs on a verified RCT are completeness gaps, not conduct findings."""
    from impact_vision.impact.greenwashing import assess_greenwashing
    from impact_vision.impact.models import Company

    rct_company = Company(
        name="AgriRCT",
        sector="agriculture",
        description=(
            "An independently verified randomized controlled trial of 1,200 underserved smallholder "
            "households versus 600 control households showed net farm income increased by 28% over 24 months."
        ),
        reported_metrics={"PI4060": 1200, "PI3193": 1000},
    )
    score = assess_greenwashing(rct_company)
    assert score.is_finding is False
    assert score.conduct_flags == []
    assert set(score.flags) == set(score.completeness_flags)


def test_pcaf_financed_emissions_never_nets_avoided_and_clamps_attribution() -> None:
    """Codifies Ablation Failure Mode 3: PCAF Part A clamps attribution to [0, 1], guards zero EV, and never subtracts avoided GHG."""
    from impact_vision.impact.frameworks.pcaf import (
        FinancedEmissionsInput,
        PCAFPosition,
        calculate_pcaf_financed_emissions,
        rollup_pcaf,
    )

    pos = calculate_pcaf_financed_emissions(
        PCAFPosition(
            company_name="OverInvestedCo",
            investment_value_usd=8_000_000,
            enterprise_value_usd=4_000_000,
            company_emissions_tco2e=300.0,
            data_quality_score=2,
        )
    )
    assert pos.attribution_factor == 1.0
    assert pos.financed_emissions_tco2e == 300.0

    rollup = rollup_pcaf(
        [
            FinancedEmissionsInput(
                company_name="DistressedHoldCo",
                asset_class="listed_equity",
                outstanding_investment_eur=8_000_000,
                enterprise_value_eur=4_000_000,
                reported_emissions_tco2e=300.0,
                avoided_emissions_tco2e=1_500.0,
                data_quality_score=2,
            ),
            FinancedEmissionsInput(
                company_name="ZeroEVCo",
                asset_class="business_loans",
                issuer_is_listed=True,
                outstanding_investment_eur=500_000,
                enterprise_value_eur=0.0,
                reported_emissions_tco2e=100.0,
                avoided_emissions_tco2e=500.0,
                data_quality_score=4,
            ),
        ]
    )
    assert rollup.entries[0].attribution_factor == 1.0
    assert rollup.entries[1].attribution_factor is None
    assert rollup.total_financed_emissions_tco2e is None
    assert rollup.calculated_subtotal_tco2e == 300.0
    assert rollup.status == "partial"
    assert rollup.avoided_emissions_tco2e == 2_000.0
