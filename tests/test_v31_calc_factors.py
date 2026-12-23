"""Emission factors and GWPs against the issuers' published tables (opened 2026-12-22)."""

from __future__ import annotations

import pytest

from impact_vision.impact.climate_accounting import scope1_mass_balance
from impact_vision.impact.emission_factors import (
    AR6_GWP,
    AR6_GWP_OCT_2025_ERRATA,
    AR6_GWP_PROVENANCE,
    apply_catalog_to_inventory,
    default_factor_catalog,
)


def _value(revision_id: str) -> float:
    return default_factor_catalog().get(revision_id).factor.kg_co2e_per_unit


def test_ar6_gwps_are_the_ar6_values() -> None:
    assert AR6_GWP["CH4_FOSSIL"] == AR6_GWP["CH4"] == 29.8       # was 28, the AR5 value
    assert AR6_GWP["CH4_NON_FOSSIL"] == 27.0
    assert AR6_GWP["N2O"] == 273
    assert AR6_GWP["SF6"] == 24_300                               # was 23,500, the AR5 value
    assert (AR6_GWP["NF3"], AR6_GWP["HFC-134A"]) == (17_400, 1_530)


def test_the_2025_errata_are_recorded_but_not_mixed_in() -> None:
    assert (AR6_GWP_OCT_2025_ERRATA["CH4_FOSSIL"], AR6_GWP_OCT_2025_ERRATA["CH4_NON_FOSSIL"]) == (28.1, 25.3)
    assert AR6_GWP_OCT_2025_ERRATA["N2O"] == 267
    assert AR6_GWP["N2O"] != AR6_GWP_OCT_2025_ERRATA["N2O"]
    assert "errata" in AR6_GWP_PROVENANCE["note"]


def test_r410a_is_the_ar6_blend_of_its_components() -> None:
    # 0.5 * 771 + 0.5 * 3,740 = 385.5 + 1,870 = 2,255.5 (was 1,923, AR5)
    assert _value("ipcc-ar6-r410a") == pytest.approx(2255.5)


def test_mass_balance_separates_fossil_and_non_fossil_methane() -> None:
    def tonnes(gas: str) -> float:
        return scope1_mass_balance([{"mass": 12, "carbon_content": 1, "gas": gas}], [])["emissions_tco2e"]

    assert tonnes("CH4") == tonnes("CH4_FOSSIL") == pytest.approx(16 * 29.8)      # 12 t C = 16 t CH4; 476.8
    assert tonnes("CH4_NON_FOSSIL") == pytest.approx(16 * 27.0)                   # 432


@pytest.mark.parametrize(("revision_id", "value"), [
    ("defra-2025-natural-gas", 0.18296),
    ("defra-2025-natural-gas-net-cv", 0.2027),
    ("defra-2025-diesel", 2.57082),
    ("defra-2025-diesel-mineral", 2.66155),
    ("defra-2025-electricity-grid-uk", 0.177),
    ("defra-2026-natural-gas", 0.18231),
    ("defra-2026-natural-gas-net-cv", 0.20199),
    ("defra-2026-diesel", 2.58354),
    ("defra-2026-diesel-mineral", 2.66155),
    ("defra-2026-electricity-grid-uk", 0.13096),
    ("clp-power-2025-electricity-hk", 0.34),
    ("hk-electric-2025-electricity-hk", 0.59),
])
def test_issuer_values(revision_id: str, value: float) -> None:
    assert _value(revision_id) == pytest.approx(value)


def test_uk_rows_state_the_year_and_the_calorific_basis() -> None:
    catalog = default_factor_catalog()
    for year in (2025, 2026):
        gross, net = catalog.get(f"defra-{year}-natural-gas"), catalog.get(f"defra-{year}-natural-gas-net-cv")
        assert gross.factor.source_year == net.factor.source_year == year
        assert "gross CV" in gross.factor.name and "net CV" in net.factor.name
        assert str(year) in gross.source_url


def test_uk_inventory_uses_the_named_year_and_the_default_basis() -> None:
    rows = [{"activity_type": "natural_gas", "value": 100_000, "unit": "kwh", "scope": "scope1"},
            {"activity_type": "diesel", "value": 1_000, "unit": "litre", "scope": "scope1"},
            {"activity_type": "electricity", "value": 100_000, "unit": "kwh", "scope": "scope2", "region": "UK"}]

    def run(version: str):
        return apply_catalog_to_inventory(company_name="X", reporting_period="2026", activities=rows,
                                          catalog=default_factor_catalog(), catalog_version=version)

    assert run("defra-2026").scope1_tco2e == pytest.approx(18.231 + 2.5835, abs=1e-3)
    assert run("defra-2026").scope2_location_based_tco2e == pytest.approx(13.096)
    assert run("defra-2025").scope2_location_based_tco2e == pytest.approx(17.7)


def test_every_factor_id_names_one_factor() -> None:
    ids = [r.factor.factor_id for r in default_factor_catalog().revisions]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("suffix, activity, unit, expected", [
    ("natural-gas", "natural_gas", "kwh", 18.231), ("natural-gas-net-cv", "natural_gas_net_cv", "kwh", 20.199),
    ("diesel", "diesel", "litre", 258.354), ("diesel-mineral", "diesel_mineral", "litre", 266.155)])
def test_choosing_a_factor_by_id_keeps_its_basis(suffix: str, activity: str, unit: str, expected: float) -> None:
    catalog = default_factor_catalog()
    row = {"activity_type": activity, "value": 100_000, "unit": unit, "scope": "scope1",
           "factor_id": catalog.get(f"defra-2026-{suffix}").factor.factor_id}
    result = apply_catalog_to_inventory(company_name="X", reporting_period="2026", activities=[row], catalog=catalog,
                                        catalog_version="defra-2026")
    assert result.scope1_tco2e == pytest.approx(expected, abs=1e-3)


def test_clp_group_portfolio_intensity_is_not_offered_as_a_hong_kong_factor() -> None:
    hong_kong = [r.factor.kg_co2e_per_unit for r in default_factor_catalog().revisions if r.factor.region == "hk"]
    assert sorted(hong_kong) == [0.34, 0.59]
