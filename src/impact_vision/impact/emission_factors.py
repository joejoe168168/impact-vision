"""Versioned emission-factor catalog (v3 Track 3.4, 3.8).

Builds on :mod:`impact_vision.impact.climate_accounting` by adding:

* a registry of named factor *revisions* with provenance metadata
  (publisher, vintage, geography, source URL),
* deterministic offline EPA / DEFRA / IEA snapshots so demos and tests
  work without network access,
* an uncertainty band (``low_kg_co2e_per_unit`` / ``high_kg_co2e_per_unit``)
  for sensitivity analysis,
* helpers to recompute an existing :class:`GHGInventory` against a
  specific catalog version and to flag scenarios where a meaningful
  share of the activity payload is unverified.

The module is intentionally pure-Python and dependency-light so it can
be embedded in CLI flows, FastAPI handlers, and MCP tool wrappers.
"""

from __future__ import annotations

from typing import Iterable, Literal

from pydantic import BaseModel, Field, field_validator

from impact_vision.impact.climate_accounting import (
    DEFAULT_EMISSION_FACTORS,
    ActivityData,
    EmissionFactor,
    GHGInventory,
    calculate_ghg_inventory,
)

# 100-year GWPs, IPCC AR6 as published in 2021, from the GHG Protocol table of
# August 2024 (opened 2026-12-22). Use the fossil methane value for fugitive and
# process emissions of fossil origin and the non-fossil value for everything
# else, including combustion. Plain "CH4" means fossil: the one calculator that
# uses it, the Scope 1 mass balance, covers industrial processes.
AR6_GWP = {
    "CO2": 1.0,
    "CH4": 29.8,
    "CH4_FOSSIL": 29.8,
    "CH4_NON_FOSSIL": 27.0,
    "N2O": 273.0,
    "SF6": 24300.0,
    "NF3": 17400.0,
    "HFC-23": 14600.0,
    "HFC-32": 771.0,
    "HFC-125": 3740.0,
    "HFC-134A": 1530.0,
    "HFC-143A": 5810.0,
    "HFC-152A": 164.0,
    "CF4": 7380.0,
    "C2F6": 12400.0,
}
# A separate revision, recorded and NOT used above. The IPCC WGI errata of
# 7 October 2025 correct Table 7.15 after a calculation error. The GHG Protocol
# table still lists the 2021 values. Never mix the two sets in one inventory.
AR6_GWP_OCT_2025_ERRATA = {
    "CH4_FOSSIL": 28.1,
    "CH4_NON_FOSSIL": 25.3,
    "N2O": 267.0,
    "HFC-32": 743.0,
    "HFC-134A": 1470.0,
    "source_url": "https://www.ipcc.ch/report/ar6/wg1/downloads/report/IPCC_AR6_WGI_Errata.pdf",
}
AR6_GWP_PROVENANCE = {
    "id": "ipcc-ar6-gwp100",
    "revision": "AR6-2021",
    "source": "IPCC Sixth Assessment Report",
    "source_url": (
        "https://ghgprotocol.org/sites/default/files/2024-08/"
        "Global-Warming-Potential-Values%20(August%202024).pdf"
    ),
    "note": "Values as published in 2021. The October 2025 IPCC errata (CH4 28.1/25.3, N2O 267) are not applied.",
}
# R-410A is 50% HFC-32 and 50% HFC-125 by mass:
# 0.5 * 771 + 0.5 * 3,740 = 385.5 + 1,870 = 2,255.5 (AR6).
# The same sum with AR5 values, 0.5 * 677 + 0.5 * 3,170, gives the 1,923.5 used before.
R410A_AR6_GWP = 0.5 * AR6_GWP["HFC-32"] + 0.5 * AR6_GWP["HFC-125"]
GBT_2589_NCV_KJ_PER_KG = {
    "raw_coal": 20934,
    "cleaned_coal": 26377,
    "coke": 28470,
    "crude_oil": 41868,
    "fuel_oil": 41868,
    "gasoline": 43124,
    "kerosene": 43124,
    "diesel": 42705,
    "lpg": 50179,
    "natural_gas": 38931,
    "coal_gas": 16747,
    "biomass": 14654,
    "electricity": 3600,
    "steam": 2676,
    "heat": 1000,
    "anthracite": 25120,
    "bituminous_coal": 23030,
    "lignite": 14650,
    "refinery_gas": 46055,
    "coke_oven_gas": 17981,
    "blast_furnace_gas": 3768,
    "producer_gas": 5234,
    "methanol": 19930,
    "ethanol": 26800,
    "hydrogen": 120000,
}
GBT_2589_PROVENANCE = {"id": "gbt-2589-ncv", "revision": "2020", "source": "GB/T 2589-2020"}
PURCHASED_HEAT_FACTOR = {
    "id": "purchased-heat",
    "revision": "2026-default",
    "value": 0.11,
    "unit": "tCO2e/GJ",
    "source": "MEE/industry default; replace with supplier factor",
}
TD_LOSS_PROVENANCE = {
    "id": "world-bank-td-loss-rate",
    "revision": "2026-default",
    "value": 0.03,
    "unit": "ratio",
    "source": "World Bank electric power transmission and distribution loss data; replace with regional data",
}
DEFAULT_TD_LOSS_RATE = float(TD_LOSS_PROVENANCE["value"])

Publisher = Literal["EPA", "DEFRA", "IEA", "IPCC", "CLP_POWER", "HK_ELECTRIC", "OFFLINE_DEMO"]


class EmissionFactorRevision(BaseModel):
    """One emission factor in one catalog at one publisher version."""

    revision_id: str = Field(description="Stable ID, e.g. defra-2025-electricity-grid-uk")
    publisher: Publisher
    catalog_version: str = Field(description="Publisher catalog vintage, e.g. defra-2025")
    factor: EmissionFactor
    low_kg_co2e_per_unit: float = Field(ge=0, description="Lower uncertainty bound (kgCO2e/unit)")
    high_kg_co2e_per_unit: float = Field(ge=0, description="Upper uncertainty bound (kgCO2e/unit)")
    source_url: str = ""
    notes: str = ""

    @field_validator("revision_id")
    @classmethod
    def normalize_revision_id(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("revision_id is required")
        return cleaned

    def model_post_init(self, __context: object) -> None:
        if self.low_kg_co2e_per_unit > self.factor.kg_co2e_per_unit:
            raise ValueError("low_kg_co2e_per_unit must be <= factor.kg_co2e_per_unit")
        if self.high_kg_co2e_per_unit < self.factor.kg_co2e_per_unit:
            raise ValueError("high_kg_co2e_per_unit must be >= factor.kg_co2e_per_unit")


class EmissionFactorCatalogV2(BaseModel):
    """Versioned registry of :class:`EmissionFactorRevision` entries."""

    revisions: list[EmissionFactorRevision] = Field(default_factory=list)

    def model_post_init(self, __context: object) -> None:
        ids = [r.revision_id for r in self.revisions]
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        if duplicates:
            raise ValueError(f"Duplicate revision_ids: {', '.join(duplicates)}")

    def list_publishers(self) -> list[Publisher]:
        return sorted({r.publisher for r in self.revisions})

    def list_catalog_versions(self) -> list[str]:
        return sorted({r.catalog_version for r in self.revisions})

    def by_publisher(self, publisher: Publisher) -> list[EmissionFactorRevision]:
        return [r for r in self.revisions if r.publisher == publisher]

    def get(self, revision_id: str) -> EmissionFactorRevision:
        normalized = revision_id.strip().lower()
        for revision in self.revisions:
            if revision.revision_id == normalized:
                return revision
        raise KeyError(f"Unknown emission-factor revision: {revision_id}")

    def factors_in_version(self, catalog_version: str) -> list[EmissionFactor]:
        target = catalog_version.strip().lower()
        return [r.factor for r in self.revisions if r.catalog_version.lower() == target]

    def add(self, revision: EmissionFactorRevision) -> None:
        if any(r.revision_id == revision.revision_id for r in self.revisions):
            raise ValueError(f"Revision already registered: {revision.revision_id}")
        self.revisions.append(revision)


# ---------------------------------------------------------------------------
# Offline catalog
# ---------------------------------------------------------------------------


def _r(
    revision_id: str,
    publisher: Publisher,
    catalog_version: str,
    base_factor_id: str,
    *,
    variant: str = "",
    factor_kwargs: dict[str, str | float | int] | None = None,
    band_pct: float = 10.0,
    source_url: str = "",
    notes: str = "",
) -> EmissionFactorRevision:
    """Build a revision off an existing :class:`EmissionFactor` template.

    ``variant`` keeps the factor id unique when one publication has two figures
    for the same template, such as gross and net calorific value.
    """
    base = next(f for f in DEFAULT_EMISSION_FACTORS if f.factor_id == base_factor_id)
    payload = base.model_dump()
    if factor_kwargs:
        payload.update(factor_kwargs)
    factor = EmissionFactor.model_validate(
        {
            **payload,
            "factor_id": f"{base.factor_id}::{catalog_version}" + (f"::{variant}" if variant else ""),
            "version": catalog_version,
            "source": f"{publisher} {catalog_version} offline snapshot",
        }
    )
    band = factor.kg_co2e_per_unit * band_pct / 100.0
    return EmissionFactorRevision(
        revision_id=revision_id,
        publisher=publisher,
        catalog_version=catalog_version,
        factor=factor,
        low_kg_co2e_per_unit=max(0.0, factor.kg_co2e_per_unit - band),
        high_kg_co2e_per_unit=factor.kg_co2e_per_unit + band,
        source_url=source_url,
        notes=notes or f"Deterministic {publisher} offline snapshot for {catalog_version}.",
    )


_UK_URL = "https://www.gov.uk/government/publications/greenhouse-gas-reporting-conversion-factors-{year}"

# UK Government GHG conversion factors for company reporting, flat-file
# spreadsheets, kgCO2e per unit (opened 2026-12-22). One row per year: use the
# year that matches the reporting period.
_UK_FACTORS: dict[int, dict[str, float]] = {
    2025: {"gas_gross": 0.18296, "gas_net": 0.2027, "diesel_blend": 2.57082, "diesel_mineral": 2.66155, "grid": 0.177},
    2026: {"gas_gross": 0.18231, "gas_net": 0.20199, "diesel_blend": 2.58354, "diesel_mineral": 2.66155, "grid": 0.13096},
}


def _uk_revisions(year: int) -> list[EmissionFactorRevision]:
    values = _UK_FACTORS[year]
    gas, diesel = "fuel:natural_gas:kwh:global:2025", "fuel:diesel:litre:global:2025"
    grid = "electricity:grid:kwh:global:2025"
    # suffix, template, value key, name, activity type (blank = template's), region, note
    rows = [
        ("natural-gas", gas, "gas_gross", "Natural gas, gross CV", "", "global",
         "Per kWh gross calorific value, the basis of UK gas bills."),
        ("natural-gas-net-cv", gas, "gas_net", "Natural gas, net CV", "natural_gas_net_cv", "global",
         "Per kWh net calorific value. Do not apply to gross-CV meter readings."),
        ("diesel", diesel, "diesel_blend", "Diesel, average biofuel blend", "", "global",
         "Forecourt diesel in the UK, average biofuel blend."),
        ("diesel-mineral", diesel, "diesel_mineral", "Diesel, 100% mineral", "diesel_mineral", "global",
         "100% mineral diesel, no biofuel."),
        ("electricity-grid-uk", grid, "grid", "UK grid electricity generated", "", "uk",
         "Location-based, generation only. Transmission and distribution losses are Scope 3."),
    ]
    return [
        _r(
            f"defra-{year}-{suffix}",
            "DEFRA",
            f"defra-{year}",
            template,
            variant=activity_type,
            factor_kwargs={
                "kg_co2e_per_unit": values[key],
                "source_year": year,
                "name": f"{name} (UK {year})",
                "region": region,
                **({"activity_type": activity_type} if activity_type else {}),
            },
            band_pct=8.0 if template == gas else 10.0,
            source_url=_UK_URL.format(year=year),
            notes=f"UK Government conversion factors {year}. {note}",
        )
        for suffix, template, key, name, activity_type, region, note in rows
    ]


def _hong_kong_revisions() -> list[EmissionFactorRevision]:
    """Hong Kong has two grids. Use the factor of the company that supplies the site."""
    template = "electricity:grid:kwh:global:2025"
    return [
        _r(
            "clp-power-2025-electricity-hk",
            "CLP_POWER",
            "clp-power-2025",
            template,
            factor_kwargs={"kg_co2e_per_unit": 0.34, "name": "CLP Power Hong Kong electricity sold (2025)", "region": "hk"},
            source_url=(
                "https://www.clpgroup.com/content/dam/clp-group/channels/sustainability/document/"
                "sustainability-report/2025/CLP_Independent_Assurance_Statement_2025.pdf.coredownload.pdf"
            ),
            notes=(
                "Electricity sold by CLP Power Hong Kong, before Renewable Energy Certificates; Kowloon, New "
                "Territories and most outlying islands. The 0.50 in the same statement is the CLP Group portfolio "
                "across several countries and does not describe Hong Kong supply."
            ),
        ),
        _r(
            "hk-electric-2025-electricity-hk",
            "HK_ELECTRIC",
            "hk-electric-2025",
            template,
            factor_kwargs={"kg_co2e_per_unit": 0.59, "name": "HK Electric electricity sold (2025)", "region": "hk"},
            source_url=(
                "https://www.hkelectric.com/documents/en/InvestorRelations/InvestorRelations_GLNCS/"
                "Documents/2026/ESR2025%20full%20version.pdf"
            ),
            notes="HK Electric Scope 1 and 2 emissions per unit sold; Hong Kong Island and Lamma Island.",
        ),
    ]


def default_factor_catalog() -> EmissionFactorCatalogV2:
    """Return the offline catalog: UK, Hong Kong and IPCC issuer figures, plus EPA- and IEA-style demo rows."""
    return EmissionFactorCatalogV2(
        revisions=[
            *_uk_revisions(2025),
            *_uk_revisions(2026),
            *_hong_kong_revisions(),
            _r(
                "epa-2025-natural-gas",
                "EPA",
                "epa-2025",
                "fuel:natural_gas:kwh:global:2025",
                factor_kwargs={"kg_co2e_per_unit": 0.181},
                band_pct=12.0,
                source_url="https://www.epa.gov/climateleadership/ghg-emission-factors-hub",
            ),
            _r(
                "ipcc-ar6-r410a",
                "IPCC",
                "ipcc-ar6",
                "refrigerant:r410a:kg:global:2025",
                factor_kwargs={"kg_co2e_per_unit": R410A_AR6_GWP},
                band_pct=15.0,
                source_url=AR6_GWP_PROVENANCE["source_url"],
                notes="AR6 GWP-100, 50% HFC-32 and 50% HFC-125 by mass: 0.5 * 771 + 0.5 * 3,740 = 2,255.5.",
            ),
            _r(
                "iea-2025-grid-global",
                "IEA",
                "iea-2025",
                "electricity:grid:kwh:global:2025",
                band_pct=10.0,
                source_url="https://www.iea.org/data-and-statistics",
            ),
            _r(
                "iea-2024-grid-global",
                "IEA",
                "iea-2024",
                "electricity:grid:kwh:global:2025",
                factor_kwargs={"kg_co2e_per_unit": 0.45, "source_year": 2024},
                band_pct=12.0,
                source_url="https://www.iea.org/data-and-statistics",
            ),
            _r(
                "iea-2025-renewable-market",
                "IEA",
                "iea-2025",
                "electricity:renewable:kwh:global:2025",
                band_pct=5.0,
                source_url="https://www.iea.org/data-and-statistics",
            ),
            _r(
                "offline-demo-2026-natural-gas",
                "OFFLINE_DEMO",
                "offline-demo-2026",
                "fuel:natural_gas:kwh:global:2025",
                band_pct=20.0,
            ),
        ]
    )


# ---------------------------------------------------------------------------
# Sensitivity analysis
# ---------------------------------------------------------------------------


class FactorSensitivityResult(BaseModel):
    """Sensitivity output for one activity row."""

    revision_id: str
    publisher: Publisher
    catalog_version: str
    activity_value: float
    activity_unit: str
    central_kg_co2e: float
    low_kg_co2e: float
    high_kg_co2e: float
    range_pct: float = Field(description="(high-low)/central * 100")
    flagged: bool = Field(description="True when the band exceeds 20% of central or unverified")


def factor_sensitivity(
    activity: ActivityData | dict,
    revision: EmissionFactorRevision,
    *,
    flag_threshold_pct: float = 20.0,
) -> FactorSensitivityResult:
    """Compute the ±band emissions and flag wide / unverified results."""
    row = activity if isinstance(activity, ActivityData) else ActivityData.model_validate(activity)
    central = row.value * revision.factor.kg_co2e_per_unit
    low = row.value * revision.low_kg_co2e_per_unit
    high = row.value * revision.high_kg_co2e_per_unit
    range_pct = 0.0 if central == 0 else round((high - low) / central * 100, 2)
    flagged = range_pct >= flag_threshold_pct or not row.verified
    return FactorSensitivityResult(
        revision_id=revision.revision_id,
        publisher=revision.publisher,
        catalog_version=revision.catalog_version,
        activity_value=row.value,
        activity_unit=row.unit,
        central_kg_co2e=round(central, 4),
        low_kg_co2e=round(low, 4),
        high_kg_co2e=round(high, 4),
        range_pct=range_pct,
        flagged=flagged,
    )


def apply_catalog_to_inventory(
    *,
    company_name: str,
    reporting_period: str,
    activities: Iterable[ActivityData | dict],
    catalog: EmissionFactorCatalogV2,
    catalog_version: str,
) -> GHGInventory:
    """Recompute a GHG inventory using all factors in a named catalog version."""
    factors = catalog.factors_in_version(catalog_version)
    if not factors:
        raise ValueError(f"No factors registered for catalog version: {catalog_version}")
    return calculate_ghg_inventory(
        company_name=company_name,
        reporting_period=reporting_period,
        activities=list(activities),
        factors=factors,
    )


class SensitivityCoverage(BaseModel):
    """Aggregate sensitivity coverage across an activity payload."""

    total_activities: int
    flagged_activities: int
    flagged_pct: float
    weighted_range_pct: float


def summarise_sensitivity(
    activities: Iterable[ActivityData | dict],
    revisions: Iterable[EmissionFactorRevision],
    *,
    flag_threshold_pct: float = 20.0,
) -> SensitivityCoverage:
    """Roll factor sensitivities up to a payload-level coverage view."""
    pairs = list(zip(list(activities), list(revisions), strict=True))
    if not pairs:
        return SensitivityCoverage(
            total_activities=0,
            flagged_activities=0,
            flagged_pct=0.0,
            weighted_range_pct=0.0,
        )
    results = [factor_sensitivity(a, r, flag_threshold_pct=flag_threshold_pct) for a, r in pairs]
    total = len(results)
    flagged = sum(1 for r in results if r.flagged)
    weight_sum = sum(r.central_kg_co2e for r in results)
    if weight_sum > 0:
        weighted = sum(r.range_pct * r.central_kg_co2e for r in results) / weight_sum
    else:
        weighted = sum(r.range_pct for r in results) / total
    return SensitivityCoverage(
        total_activities=total,
        flagged_activities=flagged,
        flagged_pct=round(100 * flagged / total, 2),
        weighted_range_pct=round(weighted, 2),
    )


__all__ = [
    "DEFAULT_TD_LOSS_RATE",
    "EmissionFactorCatalogV2",
    "EmissionFactorRevision",
    "FactorSensitivityResult",
    "Publisher",
    "SensitivityCoverage",
    "TD_LOSS_PROVENANCE",
    "apply_catalog_to_inventory",
    "default_factor_catalog",
    "factor_sensitivity",
    "summarise_sensitivity",
]
