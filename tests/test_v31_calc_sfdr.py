"""SFDR: denied articles, placeholder PAI values, and the SFDR 2.0 provisional agreement.

SFDR 2.0 values are from Council document ST 16711/26 ADD 1 (2026-12-11), read 2026-12-22.
"""

from __future__ import annotations

import pytest

from impact_vision.impact.frameworks.sfdr_pai import (
    SFDR2_STATUS_NOTE,
    SFDR2Input,
    assess_sfdr_compliance,
    classify_sfdr2_category,
    classify_sfdr_article,
)
from impact_vision.impact.frameworks.sfdr_recast import (
    PortfolioHolding,
    SFDRv2Category,
    classify_sfdr_v2,
    sfdr2_facts,
)

S, T, B = SFDRv2Category.SUSTAINABLE, SFDRv2Category.TRANSITION, SFDRv2Category.ESG_BASICS


# ---------------------------------------------------------------- Article 6/8/9
@pytest.mark.parametrize(("text", "article"), [
    ("This fund is not an Article 9 product.", 6),
    ("The fund does not have a sustainable investment objective.", 6),
    ("The fund is neither an Article 8 nor an Article 9 product.", 6),
    ("Article 9 does not apply.", 6),
    ("See part 9 and article 90 of the rules.", 6),
    ("This is an Article 8 fund, not an Article 9 fund.", 8),
    ("The fund was downgraded from Article 9 to Article 8.", 8),
    ("It promotes environmental characteristics but does not have sustainable investment as its objective.", 8),
    ("Unlike Article 9 funds, this product promotes social characteristics.", 8),
    ("The fund is an Article 9 product.", 9),
    ("Art. 9 fund with a sustainable investment objective.", 9),
])
def test_denied_article_is_not_a_classification(text: str, article: int) -> None:
    assert classify_sfdr_article(description=text).article == article


# ---------------------------------------------------------------- PAI availability
@pytest.mark.parametrize("value", [
    None, "", "  ", "n/a", "N/A", "n.a.", "NA", "not reported", "Not available", "not disclosed", "TBD", "-", "unknown", "未披露",
])
def test_placeholder_is_missing_data(value: object) -> None:
    result = assess_sfdr_compliance(reported_data={"PAI 1": value})  # type: ignore[dict-item]
    assert result["available"] == 0 and result["indicators"][0]["status"] == "missing"


@pytest.mark.parametrize("value", [0, 0.0, "0", "0%", "12.5"])
def test_reported_zero_is_data(value: object) -> None:
    result = assess_sfdr_compliance(reported_data={"PAI 1": value})  # type: ignore[dict-item]
    assert result["available"] == 1 and result["indicators"][0]["status"] == "available"


# ---------------------------------------------------------------- SFDR 2.0 facts
def test_facts_follow_the_final_compromise_text() -> None:
    facts = sfdr2_facts()
    assert facts["default_position"] == "provisional_agreement"
    assert facts["taxonomy_alignment_floor"]["provisional_agreement"] == {"sustainable": 0.20, "transition": 0.15}
    assert facts["phase_in_max_years"] == 3
    assert facts["mandatory_pai_focus"]["sustainable"] == ["ghg_emissions", "biodiversity"]
    assert facts["mandatory_pai_focus"]["transition"] == ["ghg_emissions", "fossil_fuel_exposure"]
    assert "coal_1pct" in facts["categories"]["esg_basics"]["exclusions"]
    assert "coal_no_phase_out" in facts["categories"]["sustainable"]["exclusions"]


def test_output_says_readiness_preview() -> None:
    assert "READINESS PREVIEW" in SFDR2_STATUS_NOTE and "not yet in force" in SFDR2_STATUS_NOTE
    result = classify_sfdr_v2([PortfolioHolding(name="A", weight=1, follows_esg_strategy=True)], S)
    assert result.position == "provisional_agreement"
    assert result.legal_status == "proposal"
    assert "READINESS PREVIEW" in result.model_dump_json()
    preview = classify_sfdr2_category(SFDR2Input(current_article=9))
    assert preview.position == "provisional_agreement"
    assert "READINESS PREVIEW" in preview.model_dump_json()


def _one(category: SFDRv2Category, *flags: str, **kw: object):  # noqa: ANN202
    holding = PortfolioHolding(name="A", weight=1, follows_esg_strategy=True, sector_flags=list(flags), **kw)  # type: ignore[arg-type]
    return classify_sfdr_v2([holding], category)


def _ids(result) -> set[str]:  # noqa: ANN001
    return {b.exclusion_id for b in result.exclusion_breaches}


def test_coal_rules_by_category() -> None:
    assert _ids(_one(B, "coal_1pct")) == {"coal_1pct"}
    assert _one(B, "gas_50pct").eligible                       # Basics excludes coal only
    assert _ids(_one(S, "coal_no_phase_out")) == {"coal_no_phase_out"}
    assert _ids(_one(S, "fossil_fuel_expansion")) == {"fossil_fuel_expansion"}


def test_transition_excludes_fossil_revenue_until_every_condition_is_evidenced() -> None:
    nothing = _one(T, "fossil_revenue")
    assert _ids(nothing) == {
        "fossil_taxonomy_capex_below_20pct", "fossil_taxonomy_capex_not_increasing", "fossil_missing_paris_plan",
    }
    met = dict(taxonomy_capex_share=0.20, taxonomy_capex_increasing=True, has_paris_phaseout_plan=True)
    assert _one(T, "fossil_revenue", **met).eligible           # 20% is "at least 20%"
    assert _ids(_one(T, "fossil_revenue", **{**met, "taxonomy_capex_share": 0.19})) == {"fossil_taxonomy_capex_below_20pct"}
    assert _ids(_one(T, "coal_power", **met)) == {"coal_no_phase_out"}
    assert _one(T, "coal_power", has_coal_phaseout_plan=True, **met).eligible


def test_human_rights_exclusion_uses_the_new_wording() -> None:
    result = _one(B, "ungc_violations")
    assert _ids(result) == {"oecd_ungp_severe_abuse"}
    assert "severe abuses of human rights" in result.exclusion_breaches[0].detail


@pytest.mark.parametrize(("category", "position", "share", "met"), [
    (S, "provisional_agreement", 0.19, False), (S, "provisional_agreement", 0.20, True),
    (S, "council", 0.15, True),
    (T, "provisional_agreement", 0.14, False), (T, "provisional_agreement", 0.15, True),
])
def test_taxonomy_route_floor(category: SFDRv2Category, position: str, share: float, met: bool) -> None:
    # Half the fund follows the strategy: 50% < 70%, so only the Taxonomy route can pass.
    holdings = [PortfolioHolding(name="A", weight=0.5, follows_esg_strategy=True),
                PortfolioHolding(name="B", weight=0.5, follows_esg_strategy=False)]
    result = classify_sfdr_v2(holdings, category, position=position, taxonomy_aligned_share=share)  # type: ignore[arg-type]
    assert result.strategy_share == 0.5
    assert result.eligible is met
    assert result.threshold_route == ("taxonomy_alignment" if met else "not_met")


# ---------------------------------------------------------------- category preview
def test_preview_flags_fossil_holdings_in_transition() -> None:
    kw = dict(has_transition_plan=True, pct_strategy_aligned=80, fossil_revenue_pct_max=0.5)
    flags = classify_sfdr2_category(SFDR2Input(**kw)).exclusion_flags  # type: ignore[arg-type]
    assert len(flags) == 3
    clean = classify_sfdr2_category(SFDR2Input(
        **kw, fossil_taxonomy_capex_pct_min=20, fossil_taxonomy_capex_increasing=True,  # type: ignore[arg-type]
        fossil_holdings_have_transition_plans=True))
    assert clean.exclusion_flags == []


def test_preview_basics_coal_and_phase_in() -> None:
    basics = classify_sfdr2_category(SFDR2Input(
        current_article=8, pct_strategy_aligned=80, coal_revenue_pct_max=1, fund_in_ramp_up=True))
    assert basics.category == "esg_basics"
    assert any("1%" in f for f in basics.exclusion_flags)
    assert any("at most 3 years" in c for c in basics.caveats)
    below = classify_sfdr2_category(SFDR2Input(current_article=8, pct_strategy_aligned=80, coal_revenue_pct_max=0.9))
    assert below.exclusion_flags == []


def test_preview_does_not_read_a_denied_transition_plan() -> None:
    assert classify_sfdr2_category(SFDR2Input(description="We have no transition plan.")).category == "unclassified"
    assert classify_sfdr2_category(SFDR2Input(description="We have a transition plan.")).category == "transition"
