"""SFDR 2.0 holdings-based eligibility check (formerly ``sfdr_v2``).

Checks a portfolio against a *target* SFDR 2.0 category: the 70% binding-
strategy share and the category's mandatory exclusions. Its companion,
:func:`impact_vision.impact.frameworks.sfdr_pai.classify_sfdr2_category`,
previews which category a fund's signals point to. Both read the same facts
from ``data/regulatory/sfdr2.yaml``.

A readiness preview of a text that is not yet in force. Decision support, not
legal advice: every result carries ``legal_status="proposal"``, the status note
and the as-of date. The default is the 2026-11-19 provisional agreement.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


def sfdr2_facts() -> dict[str, Any]:
    """Shared SFDR 2.0 facts (categories, exclusions, threshold, positions)."""
    from impact_vision.impact.knowledge import load_knowledge

    return dict(load_knowledge("regulatory/sfdr2.yaml"))


class SFDRv2Category(str, Enum):
    SUSTAINABLE = "sustainable"
    TRANSITION = "transition"
    ESG_BASICS = "esg_basics"
    UNCATEGORISED = "uncategorised"


SFDR_V2_CATEGORY_LABELS: dict[str, str] = {
    **{key: row["label"] for key, row in sfdr2_facts()["categories"].items()},
    "uncategorised": "Unclassified",
}


class ExclusionBreach(BaseModel):
    exclusion_id: str
    category: SFDRv2Category
    holding_name: str
    detail: str
    flag: str = ""  # the holding flag that triggered it (may be a legacy alias)


class PortfolioHolding(BaseModel):
    name: str
    weight: float = Field(ge=0, le=1)
    follows_esg_strategy: bool = False
    sector_flags: list[str] = Field(default_factory=list)
    taxonomy_capex_share: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="Share of total CapEx aligned with the EU Taxonomy (0-1); >=0.20 required for any fossil-revenue holding in a Transition fund.",
    )
    taxonomy_capex_increasing: bool | None = Field(
        default=None, description="That share rises meaningfully year on year (Art 7(1)(c)(i)); None = not evidenced"
    )
    has_paris_phaseout_plan: bool | None = Field(
        default=None,
        description="Time-bound transition plan cutting Scope 1 and 2 in line with the Paris Agreement; None = not evidenced",
    )
    has_coal_phaseout_plan: bool | None = Field(
        default=None, description="Time-bound plan to exit coal, needed where coal or lignite generates power; None = not evidenced"
    )


class SFDRv2Result(BaseModel):
    category: SFDRv2Category
    eligible: bool
    strategy_share: float
    threshold: float = 0.70
    exclusion_breaches: list[ExclusionBreach] = Field(default_factory=list)
    migration_note: str = ""
    gaps: list[str] = Field(default_factory=list)
    mandatory_pai_focus: list[str] = Field(default_factory=list)
    naming_gate_compliant: bool = True
    professional_aif_opt_out_eligible: bool = False
    legal_status: str = "proposal"
    as_of: str = Field(default_factory=lambda: str(sfdr2_facts()["as_of"]))
    position: str = "provisional_agreement"
    threshold_route: Literal["strategy_share", "taxonomy_alignment", "not_met"] = "not_met"
    phase_in_max_years: int | None = None
    category_label: str = ""
    status_note: str = Field(default_factory=lambda: sfdr2_facts()["status_note"])
    citations: list[str] = Field(
        default_factory=lambda: [str(v) for v in sfdr2_facts()["positions"].values()]
    )


MANDATORY_EXCLUSIONS: dict[SFDRv2Category, set[str]] = {
    **{SFDRv2Category(key): set(row["exclusions"]) for key, row in sfdr2_facts()["categories"].items()},
    SFDRv2Category.UNCATEGORISED: set(),
}


Position = Literal["commission", "council", "parliament", "provisional_agreement"]


def exclusions_for(category: SFDRv2Category, position: str) -> set[str]:
    """Exclusion ids for a category under one legislative text."""
    if position == "provisional_agreement":
        return MANDATORY_EXCLUSIONS[category]
    return set(sfdr2_facts()["earlier_position_exclusions"].get(category.value, []))


def _unmet_fossil_conditions(holding: PortfolioHolding, capex_floor: float, coal_power: bool) -> list[tuple[str, str]]:
    """Art 7(1)(c) conditions a fossil-revenue holding does not evidence, as (id, detail)."""
    unmet: list[tuple[str, str]] = []
    share = holding.taxonomy_capex_share
    if share is None or share < capex_floor:
        stated = "is not stated" if share is None else f"{share:.0%} is below the floor"
        unmet.append(("fossil_taxonomy_capex_below_20pct", f"Taxonomy-aligned CapEx {stated}; at least {capex_floor:.0%} is required"))
    if holding.taxonomy_capex_increasing is not True:
        unmet.append(("fossil_taxonomy_capex_not_increasing", "no evidence that Taxonomy-aligned CapEx rises meaningfully each year"))
    if holding.has_paris_phaseout_plan is not True:
        unmet.append(("fossil_missing_paris_plan", "no evidence of a time-bound, Paris-aligned Scope 1 and 2 transition plan"))
    if coal_power and holding.has_coal_phaseout_plan is not True:
        unmet.append(("coal_no_phase_out", "coal or lignite power without evidence of a time-bound phase-out plan"))
    return unmet


def _expand_flag(flag: str) -> list[str]:
    """Holding flag → exclusion ids (legacy flags like ``fossil_fuel`` fan out)."""
    return list(sfdr2_facts().get("flag_aliases", {}).get(flag, [flag]))


_ESG_MARKETING_TERMS = ("sustainable", "sustainability", "esg", "green", "transition", "impact", "climate", "net-zero", "net zero")


def classify_sfdr_v2(
    holdings: list[PortfolioHolding],
    target_category: SFDRv2Category,
    threshold: float | None = None,
    *,
    position: Position = "provisional_agreement",
    fund_name: str = "",
    professional_investors_only: bool = False,
    taxonomy_aligned_share: float | None = None,
) -> SFDRv2Result:
    """Check holdings against a target category.

    ``taxonomy_aligned_share`` (0-1) opens the alternative route: a product at or
    above the category's Taxonomy floor is treated as meeting the 70% condition.
    """
    facts = sfdr2_facts()
    threshold = float(facts["threshold"]) if threshold is None else threshold
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    if taxonomy_aligned_share is not None and not 0 <= taxonomy_aligned_share <= 1:
        raise ValueError("taxonomy_aligned_share must be between 0 and 1")
    total_weight = sum(item.weight for item in holdings)
    aligned_weight = sum(item.weight for item in holdings if item.follows_esg_strategy)
    strategy_share = aligned_weight / total_weight if total_weight else 0.0
    descriptions = facts["exclusions"]
    capex_floor = float(facts.get("transition_fossil_taxonomy_capex_floor", 0.20))
    breaches: list[ExclusionBreach] = []
    active_exclusions = exclusions_for(target_category, position)
    fossil_flags = set(facts["fossil_revenue_flags"])
    coal_power_flags = set(facts["coal_power_flags"])

    for holding in holdings:
        hit: set[str] = set()
        for flag in holding.sector_flags:
            for exclusion_id in _expand_flag(flag):
                if exclusion_id in active_exclusions and exclusion_id not in hit:
                    hit.add(exclusion_id)
                    breaches.append(ExclusionBreach(
                        exclusion_id=exclusion_id,
                        category=target_category,
                        holding_name=holding.name,
                        flag=flag,
                        detail=f"{descriptions.get(exclusion_id, exclusion_id)}: excluded for the "
                               f"proposed {SFDR_V2_CATEGORY_LABELS[target_category.value]} category"
                               + ("" if flag == exclusion_id else f" (general flag '{flag}': confirm it applies)"),
                    ))
        # Transition: any fossil revenue excludes the company unless every condition
        # is evidenced. An unknown answer is not evidence.
        flags = set(holding.sector_flags)
        if "fossil_revenue_conditional" in active_exclusions and flags & fossil_flags:
            for exclusion_id, detail in _unmet_fossil_conditions(holding, capex_floor, bool(flags & coal_power_flags)):
                breaches.append(ExclusionBreach(
                    exclusion_id=exclusion_id,
                    category=target_category,
                    holding_name=holding.name,
                    flag=sorted(flags & fossil_flags)[0],
                    detail=f"Fossil revenue in a Transition fund (Art 7(1)(c)): {detail}",
                ))

    gaps: list[str] = []
    floor = (facts["taxonomy_alignment_floor"].get(position) or {}).get(target_category.value)
    route: Literal["strategy_share", "taxonomy_alignment", "not_met"] = "not_met"
    if strategy_share >= threshold:
        route = "strategy_share"
    elif floor is not None and taxonomy_aligned_share is not None and taxonomy_aligned_share >= float(floor):
        route = "taxonomy_alignment"
    if route == "not_met" and target_category is not SFDRv2Category.UNCATEGORISED:
        gaps.append(f"Binding-strategy share {strategy_share:.1%} is below {threshold:.0%}")
    if breaches:
        gaps.append(f"Resolve {len(breaches)} mandatory-exclusion breach(es)")
    eligible = not gaps and target_category is not SFDRv2Category.UNCATEGORISED
    final_category = target_category if eligible else SFDRv2Category.UNCATEGORISED

    uses_esg_name = any(term in fund_name.lower() for term in _ESG_MARKETING_TERMS) if fund_name else False
    naming_ok = True
    if uses_esg_name and final_category is SFDRv2Category.UNCATEGORISED and not professional_investors_only:
        naming_ok = False
        gaps.append(
            f"Fund name '{fund_name}' uses ESG/sustainability wording without qualifying for Sustainable, Transition, or ESG Basics"
        )

    pai_focus = list((facts.get("mandatory_pai_focus") or {}).get(final_category.value, []))
    return SFDRv2Result(
        position=position,
        category=final_category,
        eligible=eligible,
        strategy_share=round(strategy_share, 6),
        threshold_route=route,
        phase_in_max_years=int(facts["phase_in_max_years"]) if position == "provisional_agreement" else None,
        threshold=threshold,
        exclusion_breaches=breaches,
        gaps=gaps,
        mandatory_pai_focus=pai_focus,
        naming_gate_compliant=naming_ok,
        professional_aif_opt_out_eligible=bool(professional_investors_only),
        category_label=SFDR_V2_CATEGORY_LABELS[final_category.value],
    )


def migrate_from_v1(article: str, holdings: list[PortfolioHolding]) -> dict[str, Any]:
    article = str(article).strip().lower().removeprefix("article ").removeprefix("art ")
    suggested = {
        "9": SFDRv2Category.SUSTAINABLE,
        "8": SFDRv2Category.ESG_BASICS,
        "6": SFDRv2Category.UNCATEGORISED,
    }.get(article)
    if suggested is None:
        raise ValueError("article must be 6, 8, or 9")
    result = classify_sfdr_v2(holdings, suggested)
    result.migration_note = (
        f"Current Article {article} has no automatic equivalence; candidate "
        f"category is {suggested.value}. Re-paper binding strategy and exclusions."
    )
    return {
        "suggested_category": suggested.value,
        "rationale": result.migration_note,
        "gaps": result.gaps,
        "result": result,
        "legal_status": "proposal",
        "as_of": result.as_of,
    }


__all__ = [
    "ExclusionBreach",
    "MANDATORY_EXCLUSIONS",
    "PortfolioHolding",
    "SFDRv2Category",
    "SFDRv2Result",
    "SFDR_V2_CATEGORY_LABELS",
    "classify_sfdr_v2",
    "exclusions_for",
    "migrate_from_v1",
    "sfdr2_facts",
]
