"""Bounded PCAF Part A attribution estimates, not a verified emissions inventory.

See https://carbonaccountingfinancials.com/en/resources (Part A, third edition).
Part B covers facilitated emissions. Asset names in the reference list are not
an assertion that every method is supported by this calculator.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


AssetClass = Literal[
    "listed_equity",
    "corporate_bonds",
    "business_loans",
    "project_finance",
    "mortgages",
    "commercial_real_estate",
    "motor_vehicle_loans",
    "sovereign_bonds",
    # Added in the Part A update of 2025-12-02 (PCAF): ten asset classes in all.
    "use_of_proceeds",
    "securitised_products",
    "sub_sovereign_debt",
]
PCAF_VERSION = "pcaf-2025-12"  # Part A update, 2 Dec 2025
PCAF_2025_CLASSES = {"use_of_proceeds", "securitised_products", "sub_sovereign_debt"}


PCAF_SCOPE = (
    "Local Part A attribution screen, not PCAF conformance. Use listed_equity with EVIC "
    "(enterprise_value_eur); corporate_bonds or business_loans with issuer_is_listed "
    "and EVIC if listed, total_equity_and_debt_eur if private. For project_finance use "
    "project-level total_equity_and_debt_eur and project emissions. For mortgages or "
    "commercial_real_estate use property_value_at_origination_eur and building emissions. "
    "Other classes are reference only. Supply emissions in tCO2e for the same boundary "
    "and year. No independent check of scope, data quality, timing or currency."
)


class FinancedEmissionsInput(BaseModel):
    """A named, drawn EUR position. No issuer, exposure or denominator is inferred."""

    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid", str_strip_whitespace=True)
    company_name: str = Field(min_length=1)
    asset_class: AssetClass
    outstanding_investment_eur: float = Field(ge=0)
    enterprise_value_eur: float | None = Field(default=None, ge=0)
    issuer_is_listed: bool | None = None
    total_equity_and_debt_eur: float | None = Field(default=None, ge=0)
    property_value_at_origination_eur: float | None = Field(default=None, ge=0)
    company_revenue_eur: float | None = Field(default=None, ge=0)
    allow_revenue_proxy: bool = False
    reported_emissions_tco2e: float | None = Field(default=None, ge=0)
    sector: str = ""
    data_quality_score: int | None = Field(default=None, ge=1, le=5)
    undrawn_commitment_eur: float | None = Field(default=None, ge=0)
    avoided_emissions_tco2e: float | None = Field(default=None, ge=0)


class FinancedEmissionsResult(BaseModel):
    company_name: str
    asset_class: str
    attribution_factor: float | None = None
    financed_emissions_tco2e: float | None = None
    data_quality_score: int | None = None
    calculation_status: Literal["reported_input", "estimated", "zero_exposure", "insufficient_data", "unsupported"]
    methodology: str
    notes: str = ""


class PCAFRollup(BaseModel):
    portfolio_size_eur: float | None
    company_count: int
    total_financed_emissions_tco2e: float | None
    calculated_subtotal_tco2e: float | None
    calculated_count: int
    status: Literal["complete", "partial", "insufficient_data"]
    scope_note: str = PCAF_SCOPE
    by_asset_class: dict[str, float] = Field(default_factory=dict)
    undrawn_commitments_eur: float | None = None
    avoided_emissions_tco2e: float | None = None
    method_version: str = PCAF_VERSION
    by_sector: dict[str, float] = Field(default_factory=dict)
    weighted_data_quality_score: float | None
    coverage_pct: float
    entries: list[FinancedEmissionsResult] = Field(default_factory=list)


# Illustrative local factors in tCO2e / EUR million revenue. Never apply by default.
SECTOR_DEFAULT_INTENSITY: dict[str, float] = {
    "energy": 4500,
    "utilities": 3500,
    "mining": 2500,
    "extractives": 2500,
    "manufacturing": 600,
    "construction": 400,
    "agriculture": 800,
    "transport": 900,
    "logistics": 900,
    "real estate": 250,
    "retail": 150,
    "financial": 80,
    "fintech": 80,
    "technology": 90,
    "ict": 90,
    "healthcare": 110,
    "education": 80,
    "professional services": 60,
    "default": 200,
}


def _basis(entry: FinancedEmissionsInput) -> tuple[str, float | None]:
    """Only use class-specific bases; a supplied EVIC is not a property valuation."""
    if entry.asset_class == "listed_equity" and entry.issuer_is_listed is not False:
        return "EVIC (enterprise_value_eur)", entry.enterprise_value_eur
    if entry.asset_class in {"business_loans", "corporate_bonds"}:
        if entry.issuer_is_listed is None:
            return "issuer_is_listed and matching company denominator", None
        if entry.issuer_is_listed:
            return "EVIC (enterprise_value_eur)", entry.enterprise_value_eur
        return "private company total_equity_and_debt_eur", entry.total_equity_and_debt_eur
    if entry.asset_class == "project_finance":
        return "project total_equity_and_debt_eur", entry.total_equity_and_debt_eur
    if entry.asset_class in {"mortgages", "commercial_real_estate"}:
        return "property_value_at_origination_eur", entry.property_value_at_origination_eur
    return "", None


def calculate_financed_emissions(entry: FinancedEmissionsInput) -> FinancedEmissionsResult:
    """Compute only a supported, evidenced position or return an explicit gap."""
    basis, denominator = _basis(entry)

    def gap(reason: str, *, unsupported: bool = False) -> FinancedEmissionsResult:
        return FinancedEmissionsResult(
            company_name=entry.company_name, asset_class=entry.asset_class,
            calculation_status="unsupported" if unsupported else "insufficient_data",
            methodology="not calculated", notes=reason,
        )

    if not basis:
        return gap("Unsupported asset class or inconsistent issuer type; check the relevant "
                   "PCAF Part A (Dec 2025) method.", unsupported=True)
    if entry.outstanding_investment_eur == 0:
        return FinancedEmissionsResult(
            company_name=entry.company_name, asset_class=entry.asset_class,
            calculation_status="zero_exposure", attribution_factor=0.0, financed_emissions_tco2e=0.0,
            methodology="Zero drawn exposure; does not imply zero company emissions.",
        )
    if denominator is None or denominator <= 0:
        return gap(f"Provide a positive {basis}. No default attribution assumed.")
    attribution = min(1.0, entry.outstanding_investment_eur / denominator)
    notes = []
    if entry.outstanding_investment_eur > denominator:
        notes.append("Outstanding exceeds denominator; attribution capped at 100%. Check valuation and period.")

    emissions = entry.reported_emissions_tco2e
    score = entry.data_quality_score
    if emissions is None:
        factor = SECTOR_DEFAULT_INTENSITY.get(entry.sector.casefold())
        if (not entry.allow_revenue_proxy or not entry.company_revenue_eur or not factor
                or entry.sector.casefold() == "default"
                or entry.asset_class not in {"listed_equity", "corporate_bonds", "business_loans"}):
            return gap("Supply reported_emissions_tco2e for this boundary. Missing values are not zero.")
        emissions = (entry.company_revenue_eur / 1_000_000) * factor
        method = f"illustrative local revenue proxy × {factor} tCO2e/EUR M"
        score = max(score or 4, 4)
        notes.append("Opt-in sector estimate; not reported emissions. Local quality score, not verified.")
    else:
        method = "reported input, not independently verified"
    return FinancedEmissionsResult(
        company_name=entry.company_name, asset_class=entry.asset_class,
        calculation_status="estimated" if entry.reported_emissions_tco2e is None else "reported_input",
        attribution_factor=round(attribution, 8),
        financed_emissions_tco2e=round(attribution * emissions, 6),
        data_quality_score=score, methodology=f"attribution={basis}; emissions={method}",
        notes="; ".join(notes),
    )


def rollup_pcaf(entries: list[FinancedEmissionsInput]) -> PCAFRollup:
    """Do not publish a portfolio total when any attribution is unsupported or missing."""
    results = [calculate_financed_emissions(e) for e in entries]
    by_class: dict[str, float] = {}
    by_sector: dict[str, float] = {}
    emissions = []
    weighted = 0.0
    weight = 0.0
    dqs_complete = True
    for row, result in zip(entries, results, strict=True):
        value = result.financed_emissions_tco2e
        if value is None:
            continue
        emissions.append(value)
        by_class[row.asset_class] = by_class.get(row.asset_class, 0.0) + value
        sector = row.sector or "Uncategorised"
        by_sector[sector] = by_sector.get(sector, 0.0) + value
        if row.outstanding_investment_eur > 0:
            if result.data_quality_score is None:
                dqs_complete = False
            else:
                weighted += result.data_quality_score * row.outstanding_investment_eur
                weight += row.outstanding_investment_eur

    def known_sum(values: list[float | None]) -> float | None:
        supplied = [v for v in values if v is not None]
        return sum(supplied) if supplied else None

    total = round(sum(emissions), 6) if emissions else None
    complete = bool(entries) and len(emissions) == len(entries)
    reported = sum(e.reported_emissions_tco2e is not None for e in entries)
    return PCAFRollup(
        portfolio_size_eur=sum(e.outstanding_investment_eur for e in entries) if entries else None,
        company_count=len(entries),
        total_financed_emissions_tco2e=total if complete else None,
        calculated_subtotal_tco2e=total, calculated_count=len(emissions),
        status="complete" if complete else "partial" if emissions else "insufficient_data",
        by_asset_class={k: round(v, 6) for k, v in by_class.items()},
        undrawn_commitments_eur=known_sum([e.undrawn_commitment_eur for e in entries]),
        avoided_emissions_tco2e=known_sum([e.avoided_emissions_tco2e for e in entries]),
        by_sector={k: round(v, 6) for k, v in by_sector.items()},
        weighted_data_quality_score=round(weighted / weight, 2) if complete and weight and dqs_complete else None,
        coverage_pct=round(100 * reported / len(entries), 1) if entries else 0.0,
        entries=results,
    )


# ---------------------------------------------------------------------------
# Moved from roadmap_v2 (v7 W5.4)
# ---------------------------------------------------------------------------

class PCAFPosition(BaseModel):
    """Legacy USD listed-equity EVIC proxy only, not a multi-asset methodology."""

    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)

    company_name: str
    investment_value_usd: float = Field(ge=0)
    enterprise_value_usd: float = Field(gt=0)
    company_emissions_tco2e: float = Field(ge=0)
    data_quality_score: int = Field(ge=1, le=5)
    method_version: str = PCAF_VERSION


class PCAFResult(BaseModel):
    """Financed-emissions output for one position."""

    company_name: str
    attribution_factor: float
    financed_emissions_tco2e: float
    data_quality_score: int
    method_version: str


def calculate_pcaf_financed_emissions(position: PCAFPosition) -> PCAFResult:
    """Single listed-equity EVIC proxy; no class inference or replacement denominator."""
    attribution = min(1.0, position.investment_value_usd / position.enterprise_value_usd)
    return PCAFResult(
        company_name=position.company_name,
        attribution_factor=round(attribution, 6),
        financed_emissions_tco2e=round(attribution * position.company_emissions_tco2e, 4),
        data_quality_score=position.data_quality_score,
        method_version=position.method_version,
    )


