"""Capital-weighted portfolio roll-up.

Replaces the legacy arithmetic-mean roll-up of 5D scores (which is
mathematically meaningless across heterogeneous companies — see Phase-11
finding #11) with a $-deployed-weighted version.

Inputs:
  - A list of `(Assessment, capital_eur_m, ownership_pct)` tuples
  - A `FundThesis` (used for SDG / 5D weights — optional)

Outputs:
  - PortfolioRollup with weighted 5D, weighted SDG scores per goal,
    sector exposure tables, and an unweighted-vs-weighted comparison so the
    reader can see how concentration changes the headline number.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from datetime import date
from typing import Any, Iterable

from pydantic import BaseModel, Field

from impact_vision.impact.fund_thesis import FundThesis, weighted_5d_overall
from impact_vision.impact.models import Assessment
from impact_vision.impact.models import Company, MetricRecord


class PortfolioCompanyEntry(BaseModel):
    company_name: str
    sector: str = ""
    capital_eur_m: float = 0.0
    ownership_pct: float = 0.0
    five_d_overall: float = 0.0
    weighted_five_d_overall: float = 0.0
    sdg_alignments: dict[int, float] = Field(default_factory=dict)


class PortfolioRollup(BaseModel):
    fund_name: str
    company_count: int
    total_deployed_eur_m: float
    weighted_5d_overall: float
    unweighted_5d_overall: float
    weighted_sdg_scores: dict[int, float] = Field(default_factory=dict)
    sector_exposure_eur_m: dict[str, float] = Field(default_factory=dict)
    companies: list[PortfolioCompanyEntry] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _five_d_overall(a: Assessment) -> float:
    if a.five_dimensions is None:
        return 0.0
    return float(a.five_dimensions.overall_score)


def rollup_portfolio(
    entries: Iterable[tuple[Assessment, float, float]],
    thesis: FundThesis | None = None,
) -> PortfolioRollup:
    """Roll up a portfolio.

    `entries` is an iterable of `(assessment, capital_eur_m, ownership_pct)`.

    `ownership_pct` is on a 0-100 scale; if 0 it is ignored and the rollup
    uses pure $-deployed weighting.
    """
    items = list(entries)
    if not items:
        return PortfolioRollup(
            fund_name=thesis.name if thesis else "Portfolio",
            company_count=0,
            total_deployed_eur_m=0.0,
            weighted_5d_overall=0.0,
            unweighted_5d_overall=0.0,
        )

    thesis = thesis or FundThesis()  # default equal-weight
    total_capital = sum(max(0.0, c) for _, c, _ in items) or 1.0

    weighted_sum = 0.0
    unweighted_sum = 0.0
    company_rows: list[PortfolioCompanyEntry] = []
    sector_exposure: dict[str, float] = defaultdict(float)
    sdg_weighted_acc: dict[int, float] = defaultdict(float)

    for assessment, capital, ownership in items:
        weight = max(0.0, capital) / total_capital
        co_5d = _five_d_overall(assessment)
        w5d = (
            weighted_5d_overall(assessment.five_dimensions, thesis)
            if assessment.five_dimensions
            else 0.0
        )

        sector = assessment.company.sector or "Uncategorised"
        sector_exposure[sector] += capital

        unweighted_sum += co_5d
        weighted_sum += co_5d * weight

        per_company_sdg: dict[int, float] = {}
        for a in assessment.sdg_alignments:
            per_company_sdg[a.goal] = a.score
            sdg_weighted_acc[a.goal] += a.score * weight

        company_rows.append(
            PortfolioCompanyEntry(
                company_name=assessment.company.name or "Unnamed",
                sector=sector,
                capital_eur_m=capital,
                ownership_pct=ownership,
                five_d_overall=round(co_5d, 2),
                weighted_five_d_overall=round(w5d, 2),
                sdg_alignments=per_company_sdg,
            )
        )

    notes: list[str] = []
    if total_capital == 1.0 and not any(c > 0 for _, c, _ in items):
        notes.append("All capital_eur_m values are 0 — using equal-weight roll-up.")
    if thesis.is_default:
        notes.append(
            "Using default equal-weight fund thesis. Provide one for fund-specific weighting."
        )

    return PortfolioRollup(
        fund_name=thesis.name,
        company_count=len(items),
        total_deployed_eur_m=round(sum(c for _, c, _ in items), 2),
        weighted_5d_overall=round(weighted_sum, 2),
        unweighted_5d_overall=round(unweighted_sum / len(items), 2),
        weighted_sdg_scores={g: round(s, 1) for g, s in sorted(sdg_weighted_acc.items())},
        sector_exposure_eur_m={s: round(v, 2) for s, v in sorted(sector_exposure.items())},
        companies=company_rows,
        notes=notes,
    )


# ---------------------------------------------------------------- investor share
# A pro-rata of the investee's own total. It is never called attribution: owning
# 60% of a company does not mean having caused 60% of what it achieved.

SHARE_KIND = "investment_terms"


def investor_factor(terms: dict[str, Any] | None) -> dict[str, Any] | None:
    """``{"factor", "method", "as_of"}`` or None when nothing supports a share.

    Either the ownership percentage, or investment / (equity + debt) for lenders
    and mixed instruments. One basis at a time: two could disagree silently.
    """
    if not terms:
        return None
    ownership = terms.get("ownership_pct")
    parts = [terms.get(k) for k in ("investment", "equity", "debt")]
    if ownership is not None and any(p is not None for p in parts):
        raise ValueError("Give the ownership percentage or the investment, equity and debt, not both")
    if ownership is not None:
        if not math.isfinite(ownership) or not 0 <= ownership <= 100:
            raise ValueError("Ownership must be between 0 and 100%")
        if ownership == 0:
            return None
        factor, method = ownership / 100, "ownership"
    elif parts[0] is not None:
        investment, equity, debt = parts[0], parts[1], parts[2] or 0.0
        if equity is None or not all(math.isfinite(x) for x in (investment, equity, debt)):
            raise ValueError("The investment method needs the investment, the total equity and the total debt")
        if investment <= 0 or debt < 0 or equity + debt <= 0:
            raise ValueError("Investment and equity plus debt must be above zero")
        factor, method = investment / (equity + debt), "capital"
        if factor > 1:
            raise ValueError("The investment is larger than equity plus debt. Check the currency and the units")
    else:
        return None
    return {"factor": factor, "method": method, "as_of": str(terms.get("as_of") or "")}


def investor_share(total: float | None, terms: dict[str, Any] | None) -> dict[str, Any] | None:
    """The investee total and, after it, the investor's pro-rata share. No basis, no share."""
    basis = investor_factor(terms)
    if basis is None or total is None or not math.isfinite(total):
        return None
    return {"investee_total": total, "investor_share": total * basis["factor"], **basis}


def is_additive(unit: str) -> bool:
    """Only amounts can be pro-rated: 60% of a rate, score or percentage means nothing."""
    return not re.search(r"%|percent|ratio|score|index|average|\bper\b|/|\brate\b", unit, re.IGNORECASE)


def set_investment_terms(company: str, *, ownership_pct: float | None = None, investment: float | None = None,
                         equity: float | None = None, debt: float | None = None, as_of: str = "",
                         source: str = "") -> dict[str, Any]:
    from impact_vision.impact.company_record import require_company
    from impact_vision.impact.state_store import get_state_store

    require_company(company)
    if as_of:
        date.fromisoformat(as_of)
    terms = {"company": company, "ownership_pct": ownership_pct, "investment": investment, "equity": equity,
             "debt": debt, "as_of": as_of, "source": source.strip()}
    if investor_factor(terms) is None and ownership_pct != 0:
        raise ValueError("Give --ownership-pct, or --investment with --equity and --debt")
    get_state_store().put("default", SHARE_KIND, company, terms)
    return terms


def investment_terms(company: str) -> dict[str, Any] | None:
    from impact_vision.impact.state_store import get_state_store

    return get_state_store().get("default", SHARE_KIND, company)


def build_portfolio_report(
    companies: list[Company], records_by_company: dict[str, list[MetricRecord]], benchmarks=None
) -> dict:
    from impact_vision.impact.concordance import load_concordance
    from impact_vision.impact.metric_records import portfolio_comparability_index
    from impact_vision.impact.sdg_taxonomy import sdg_need_context

    concordance = load_concordance()
    comparison = portfolio_comparability_index(records_by_company, concordance)
    shared = set(comparison["shared_concepts"])
    table = []
    for concept in sorted(shared):
        row = {"concept_id": concept}
        for company in companies:
            values = []
            for record in records_by_company.get(company.name, []):
                entry = concordance.lookup("iris", record.metric_id)
                if entry and entry.concept_id == concept:
                    values.append(
                        {"value": record.value, "unit": record.unit, "period": record.period}
                    )
            row[company.name] = values
        table.append(row)
    return {
        "sections": {
            "portfolio_kpis": {
                "company_count": len(companies),
                "record_count": sum(map(len, records_by_company.values())),
            },
            "comparability": comparison,
            "shared_concept_comparison": table,
            "company_heatmap": [
                {"company": c.name, "sdgs": c.sdg_claims, "sector": c.sector} for c in companies
            ],
            "sdg_need_context": [
                {
                    "company": company.name,
                    **sdg_need_context(company.geography, company.sdg_claims),
                }
                for company in companies
            ],
            "benchmarks": benchmarks or {},
            "gaps": {
                name: concordance.coverage_report(records, "esrs")["gaps"]
                for name, records in records_by_company.items()
            },
        },
        "self_contained": True,
    }
