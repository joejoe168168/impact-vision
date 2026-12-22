"""CCP approval is per methodology version (ICVCM assessment status, tables of 2026-10-27 and 2026-12-15)."""

from __future__ import annotations

import pytest

from impact_vision.impact.carbon_credit_integrity import (
    CCP_APPROVED_METHODOLOGIES,
    CCP_ELIGIBLE_PROGRAMS,
    CarbonCredit,
    check_methodology,
    normalize_program,
    screen_credits,
)


def _credit(program: str, method: str, **kw) -> CarbonCredit:
    return CarbonCredit(program=program, methodology_id=method, vintage=2023, volume_tco2e=100, **kw)


@pytest.mark.parametrize(("program", "method"), [
    ("verra", "VM0007"), ("Gold Standard", "gs-reforestation"), ("CAR", "car-us-forest"), ("puro", "puro-biochar"),
])
def test_methodologies_icvcm_has_not_approved(program: str, method: str) -> None:
    assert method.lower() not in CCP_APPROVED_METHODOLOGIES
    result = screen_credits([_credit(program, method, methodology_version="1.0")])
    assert result.methodology_checks[0].status == "not_approved"
    assert any("not CCP-approved" in f for f in result.flags)
    assert result.vcmi_claim_tier != "compliant" and result.credit_score == 45


@pytest.mark.parametrize(("method", "version", "status"), [
    ("VM0042", "2.2", "approved"), ("VM0042", "v2.1", "not_approved"), ("VM0042", "", "check_version"),
    ("VM0047", "1.0", "approved"), ("VM0047", "1", "approved"), ("VM0047 v1.1", "", "approved"),
    ("VM0048", "1.0", "approved"), ("VM0048", "", "check_version"),
    ("isometric-biochar", "1.0", "approved"), ("isometric-biochar", "1.2", "not_approved"),
    ("ACR IFM", "1.3", "approved"), ("ACR IFM", "2.0", "approved"), ("ACR IFM 2.1", "", "approved"),
    ("ACR IFM", "1.2", "not_approved"), ("gs-methane", "", "check_version"),
    ("ACM0002", "", "rejected"), ("AMS-I.D. v18.0", "", "rejected"), ("VM9999", "1.0", "unlisted"),
])
def test_version_decides(method: str, version: str, status: str) -> None:
    assert check_methodology(_credit("verra", method, methodology_version=version)).status == status


@pytest.mark.parametrize(("crediting", "status"), [
    (None, "check_version"), ("non_hfld", "approved"), ("hfld", "not_approved"), ("removals", "not_approved"),
])
def test_trees_2_0_is_approved_for_non_hfld_only(crediting: str | None, status: str) -> None:
    credit = _credit("ART", "ART TREES", methodology_version="2.0", trees_crediting=crediting)
    assert check_methodology(credit).status == status


@pytest.mark.parametrize("labelled", [None, True])
def test_a_missing_version_comes_back_check_version_not_approved(labelled: bool | None) -> None:
    result = screen_credits([_credit("verra", "VM0042", ccp_labelled=labelled)])
    assert result.ccp_status == "check_version"
    assert result.vcmi_claim_tier == "at_risk"
    assert any("check version" in f and "v2.2" in f for f in result.flags)


def test_a_label_claim_that_contradicts_the_table_is_flagged() -> None:
    result = screen_credits([_credit("verra", "VM0042 v2.0", ccp_labelled=True)])
    assert result.ccp_status == "unknown"
    assert any("contradicts" in f for f in result.flags)


def test_program_list_matches_icvcm() -> None:
    assert len(CCP_ELIGIBLE_PROGRAMS) == 13
    assert CCP_ELIGIBLE_PROGRAMS["biocarbon_standard"]["label"] == "BioCarbon Standard"
    for name in ("Cercarbono", "Equitable Earth", "Global Carbon Council", "Plan Vivo", "Rainbow", "BioCarbon Standard"):
        assert normalize_program(name) in CCP_ELIGIBLE_PROGRAMS, name
    assert normalize_program("BioCarbon Fund") not in CCP_ELIGIBLE_PROGRAMS     # a World Bank fund, not a standard


def test_article_6_4_units_are_not_presented_as_ccp_eligible() -> None:
    assert normalize_program("PACM") not in CCP_ELIGIBLE_PROGRAMS
    result = screen_credits([_credit("PACM", "PACM-METH-001", corresponding_adjustment=True, host_country_loa=True)])
    assert result.ccp_status == "not_eligible"
    assert any("not an ICVCM CCP-eligible programme" in f for f in result.flags)
