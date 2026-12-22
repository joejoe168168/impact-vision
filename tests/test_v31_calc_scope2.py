"""Market-based Scope 2 gives every MWh exactly one factor. Arithmetic worked by hand."""

from __future__ import annotations

import pytest

from impact_vision.impact.climate_accounting import (
    DEFAULT_EMISSION_FACTORS,
    EmissionFactor,
    calculate_ghg_inventory,
)

# Grid average 0.42 t/MWh (offline default); supplier 0.30 t/MWh.
SUPPLIER = EmissionFactor(
    factor_id="supplier", name="Supplier", scope="scope2", activity_type="electricity", unit="kwh",
    kg_co2e_per_unit=0.30, source="supplier", source_year=2025, method="market_based",
)


def _row(mwh: float, method: str, **kw) -> dict:
    row = {"activity_type": "electricity", "value": mwh * 1000, "unit": "kwh", "scope": "scope2", "method": method}
    return {**row, **({"factor_id": "supplier"} if method == "market_based" else {}), **kw}


def _inventory(*rows: dict, cert_mwh: float = 0, status: str = "valid", **kw):
    certs = [{"certificate_type": "i-rec", "quantity_mwh": cert_mwh, "verification_status": status}] if cert_mwh else []
    return calculate_ghg_inventory(company_name="X", reporting_period="2025", activities=list(rows),
                                   factors=[*DEFAULT_EMISSION_FACTORS, SUPPLIER], certificates=certs, **kw)


def test_location_supplier_and_certificate_rows_are_not_added_up() -> None:
    inv = _inventory(_row(1000, "location_based"), _row(1000, "market_based"), cert_mwh=200)
    assert inv.scope2_location_based_tco2e == pytest.approx(420)          # 1,000 * 0.42, untouched
    # 200 MWh certified at zero + 800 MWh * 0.30 = 240 (was 636; the supplier row alone is 300)
    assert inv.scope2_market_based_tco2e == pytest.approx(240)
    assert inv.scope2_market_based_mwh == {"certificates": 200, "contract_or_supplier": 800, "grid_average": 0}
    assert any("same certificates" in note for note in inv.scope2_market_based_notes)


def test_certificates_go_first_to_mwh_without_a_supplier_factor() -> None:
    inv = _inventory(_row(1000, "location_based"), _row(400, "market_based"), cert_mwh=200)
    # 200 certified; 400 * 0.30 = 120; the other 400 * 0.42 = 168
    assert inv.scope2_market_based_tco2e == pytest.approx(288)
    assert inv.scope2_market_based_mwh["grid_average"] == 400


def test_mwh_not_covered_by_the_supplier_row_are_not_dropped() -> None:
    inv = _inventory(_row(1000, "location_based"), _row(400, "market_based"))
    assert inv.scope2_market_based_tco2e == pytest.approx(120 + 600 * 0.42)   # 372, was 120
    residual = _inventory(_row(1000, "location_based"), _row(400, "market_based"), residual_mix_tco2e_per_mwh=0.5)
    assert residual.scope2_market_based_tco2e == pytest.approx(120 + 600 * 0.5)
    assert residual.scope2_market_based_mwh["residual_mix"] == 600
    assert not residual.scope2_market_based_notes


def test_certificates_apply_when_only_a_supplier_row_is_given() -> None:
    inv = _inventory(_row(1000, "market_based"), cert_mwh=200)
    assert inv.scope2_location_based_tco2e == 0
    assert inv.scope2_market_based_tco2e == pytest.approx(240)


def test_unverified_or_excess_certificates_do_not_reduce_more_than_consumption() -> None:
    rows = (_row(1000, "location_based"), _row(1000, "market_based"))
    assert _inventory(*rows, cert_mwh=200, status="pending").scope2_market_based_tco2e == pytest.approx(300)
    over = _inventory(*rows, cert_mwh=5000)
    assert over.scope2_market_based_tco2e == 0 and over.valid_certificate_coverage_mwh == 1000


def test_rows_for_different_facilities_are_different_consumption() -> None:
    inv = _inventory(_row(100, "location_based", facility="A"), _row(50, "market_based", facility="B"))
    assert inv.scope2_market_based_tco2e == pytest.approx(100 * 0.42 + 50 * 0.30)   # 57


def test_purchased_steam_is_not_counted_twice_either() -> None:
    def steam(factor_id: str, kg: float, method: str) -> EmissionFactor:
        return EmissionFactor(factor_id=factor_id, name=factor_id, scope="scope2", activity_type="steam", unit="gj",
                              kg_co2e_per_unit=kg, source="s", source_year=2025, method=method)

    rows = [{"activity_type": "steam", "value": 1000, "unit": "gj", "scope": "scope2", "factor_id": f, "method": m}
            for f, m in (("steam-l", "location_based"), ("steam-m", "market_based"))]
    inv = calculate_ghg_inventory(company_name="X", reporting_period="2025", activities=rows, factors=[
        steam("steam-l", 110, "location_based"), steam("steam-m", 80, "market_based")])
    assert inv.scope2_location_based_tco2e == pytest.approx(110)
    assert inv.scope2_market_based_tco2e == pytest.approx(80)             # was 190


def test_categories_keep_the_two_methods_apart() -> None:
    inv = _inventory(_row(1000, "location_based"), _row(1000, "market_based"))
    assert inv.scope2_by_category == {"electricity": 420}                 # was 720
    assert inv.scope2_market_based_by_category == {"electricity": 300}
