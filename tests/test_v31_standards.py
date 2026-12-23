"""Source-checked corrections to the bundled standards data (checked 2026-12-22).

Two things are asserted: the corrected facts, and that nothing adopted-but-not-in-force
is offered as a default or binding rule.
"""

from __future__ import annotations

from datetime import date

import pytest

from impact_vision.impact.frameworks import pack_updates as pu
from impact_vision.impact.frameworks.b_corp_v2 import (
    SIZE_TIERS,
    assess_b_corp_v2,
    list_b_corp_v2_topics,
    size_tier_for,
)
from impact_vision.impact.knowledge import load_knowledge
from impact_vision.impact.regulatory_calendar import issb_status, regulatory_watchlist
from impact_vision.impact.regulatory_packs import ca_climate_scope, get_pack
from impact_vision.impact.standards_registry import default_standards_registry

CHECKED = date(2026, 12, 22)
REG = default_standards_registry()


def _active(on: date) -> set[str]:
    return {row.key for row in REG.active_rule_packs(as_of=on)}


def _obligation(oid: str) -> dict:
    return next(o for j in load_knowledge("regulatory/jurisdictions.yaml")["jurisdictions"]
                for o in j["obligations"] if o["obligation_id"] == oid)


def _milestones() -> list[tuple[str, str]]:
    rows = load_knowledge("regulatory/watchlist.yaml")["milestones"]
    return [(str(r["event_date"]), r["event"]) for r in rows]


def _has(day: str, text: str) -> bool:
    return any(d == day and text in e for d, e in _milestones())


# ---------------------------------------------------------------- not in force
NOT_IN_FORCE = {
    "ISSB_S2_AMENDMENTS": ("published", "2027-01-01"),
    "GHG_PROTOCOL_LSR": ("published", "2027-01-01"),
    "EU_FORCED_LABOUR": ("published", "2027-12-14"),
    "UK_ESG_RATINGS": ("published", "2028-06-29"),
    "EU_LIMITED_ASSURANCE": ("draft", ""),
    "EU_TAXONOMY_2026_REVIEW": ("draft", ""),
    "EU_TAXONOMY_2026_CLIMATE_REVIEW": ("draft", ""),
    "ISO_53002": ("draft", ""),
    "SBTN": ("published", "2026-10-13"),
    **{f"GRI_{n}": ("published", "2029-01-01") for n in (16, 17, 18, 104, 105, 106, 107, 109, 110)},
}


@pytest.mark.parametrize("sid", sorted(NOT_IN_FORCE))
def test_not_in_force_items_never_become_default_candidates(sid):
    status, effective = NOT_IN_FORCE[sid]
    row = REG.get(sid)
    assert (row.status, row.effective_date or "") == (status, effective)
    # Promotion is a reviewed data change: the date alone must not promote the row.
    for on in (CHECKED, date(2027, 1, 1), date(2030, 1, 1)):
        assert row.key not in _active(on)


def test_pending_versions_do_not_displace_the_version_in_force():
    assert REG.get("EU Taxonomy").version == "(EU) 2026/73"
    assert REG.get("SASB").version == "2023-12"
    assert REG.get("SASB", "2025-12").status == "published"
    assert "SASB@2025-12" not in _active(date(2030, 1, 1))
    assert REG.get("IFRS S2").key == "ISSB@S1-S2-2023"
    assert REG.get("IPRN").version == "1.0"
    assert REG.get("ISO 53001").version == "2026"
    methods = load_knowledge("methodology/ghg.yaml")["scope3"]
    assert list(methods["methods"]) == ["ghgp-2011"] and methods["default"] == "ghgp-2011"
    assert "Q4 2028" in methods["pending"][0]["expected"]


def test_rules_already_applying_are_active():
    active = _active(CHECKED)
    assert {"EU_ESG_RATINGS@2024", "IESSA@2025", "SINGAPORE_ASIA_TAXONOMY@2026-11", "ASEAN_TAXONOMY@4.0"} <= active
    assert REG.get("EU_ESG_RATINGS").effective_date == "2026-07-02"
    assert REG.get("IESSA").effective_date == "2026-12-15"


# ---------------------------------------------------------------- registry facts
def test_registry_corrections():
    assert REG.get("EDCI").version == "2027" and "2027-04-30" in REG.get("EDCI").notes
    ca = REG.get("CA_SB253")
    assert ca.effective_date == "2026-11-10" and "not being enforced" in ca.notes
    assert "2026-08-10" not in ca.notes and "Scope 3 in 2027" not in ca.notes
    assert REG.get("SBTI_CNZS").version == "V1.3.2"
    assert REG.get("TWO_X").effective_date == "2024-01"
    assert "2026/1563" in REG.get("ESRS", "2025-exposure-draft").notes
    assert "closed 2026-11-11" in REG.get("ESRS_SIMPLIFIED_2026").notes
    assert REG.get("VSME").source_url == "https://eur-lex.europa.eu/eli/reg_del/2026/1560/oj"
    assert "14 recommended disclosures" in REG.get("TNFD").notes
    assert "Q4 2028" in REG.get("GHG_PROTOCOL").notes
    assert "GIIN" in REG.get("OPIM").notes and not REG.get("OPIM").name.startswith("IFC")
    for sid in ("HKFRS_S1", "HKFRS_S2"):
        assert "20241212" in REG.get(sid).source_url
    assert "2027-01-01" in REG.get("HKFRS_S2").notes
    assert REG.get("Singapore-Asia Taxonomy").standard_id == "SINGAPORE_ASIA_TAXONOMY"


# ---------------------------------------------------------------- packs, obligations
def test_california_scope_3_and_sb261_have_no_date():
    out = ca_climate_scope(2_000_000_000, True)
    due = {(d["law"], d["scope"]): d["due"] for d in out["deadlines"]}
    assert due[("SB 253", "Scope 1 and 2")] == "2026-11-10"
    assert due[("SB 253", "Scope 3")] == due[("SB 261", "Biennial climate-risk report")] == "not enforced; no date"
    assert "2026-11-09" in out["enforcement_notes"]
    pack = get_pack("US-CA-CLIMATE")
    assert "scope3_ghg" not in pack.required_metrics and pack.filings[1].mandatory_for.startswith("none")
    assert not any("Scope 3 reporting phase begins" in e for _, e in _milestones())


def test_sec_pack_has_no_climate_filing():
    pack = get_pack("US-SEC-ESG")
    assert not any("climate" in f.name.lower() for f in pack.filings) and pack.required_metrics == []
    assert "never took effect" in pack.in_scope_summary and "2026-05-29" in pack.in_scope_summary


def test_uk_eu_and_australia_scopes():
    uk = get_pack("UK-FCA-SDR")
    assert "5bn" not in uk.in_scope_summary and "every FCA-authorised firm" in uk.in_scope_summary
    assert "unverified" in uk.notes  # the size test for entity reports was only seen in an excerpt
    eu = get_pack("EU-CSRD").in_scope_summary
    assert "each of the last two financial years" in eu and eu.count("€200M") == 2
    au = get_pack("AU-AASB-S2")
    assert "A$100m revenue, A$50m assets, 100 employees" in au.in_scope_summary and "disallowance" in au.notes


def test_eudr_and_singapore_obligations():
    eudr = _obligation("eudr_due_diligence_statement")["summary"]
    assert "Downstream operators and traders file no statement" in eudr and "2027-12-30" in eudr
    assert "one-time simplified declaration" in eudr
    sgx = _obligation("sgx_climate")["summary"]
    assert "mandatory only for STI constituents" in sgx and "voluntary for others" in sgx
    assert "paused" in _obligation("cssb_climate")["summary"]


def test_issb_adoption_rows():
    canada, india = issb_status("Canada"), issb_status("India")
    assert canada["status"] == "voluntary" and "paused" in canada["scope"] and "unverified" in canada["scope"]
    assert india["status"] == "not_adopted" and not india["effective"]
    assert issb_status("Philippines")["status"] == "adopted" and issb_status("Philippines")["effective"] == "2026-01-01"
    bd = issb_status("Bangladesh")
    assert bd["status"] == "adopted" and bd["effective"] == "2024-01-01" and bd["source"] == "Bangladesh Bank"
    assert "KRW10tn" in issb_status("South Korea")["scope"] and issb_status("South Korea")["status"] == "announced"
    assert "A$100m" in issb_status("Australia")["scope"]
    assert "Scope 3 mandatory for STI constituents only" in issb_status("Singapore")["scope"]


@pytest.mark.parametrize(("day", "text"), [
    ("2026-12-15", "IESSA"), ("2027-01-01", "Land Sector and Removals"), ("2027-01-18", "limited assurance"),
    ("2027-02-01", "V2.0 opens"), ("2027-03-31", "Impact Performance Reporting Norms"), ("2027-04-30", "EDCI"),
    ("2027-06-24", "gateway"), ("2027-06-30", "public consultation expected"), ("2027-07-01", "Australia"),
    ("2027-12-14", "Forced Labour"), ("2027-12-30", "2026/2102"), ("2028-01-01", "South Korea"),
    ("2028-01-01", "NOT in force"), ("2028-02-01", "only version"), ("2028-06-29", "UK ESG ratings"),
    ("2028-12-31", "final expected"), ("2029-01-01", "GRI labor"),
])
def test_watchlist_milestones(day, text):
    assert _has(day, text)


def test_quarter_targets_say_they_are_estimates_and_calendar_loads():
    assert all("estimated" in e for _, e in _milestones() if "end-of-quarter" in e)
    assert regulatory_watchlist(today=CHECKED)


# ---------------------------------------------------------------- GRI, SBTi, taxonomy
def test_gri_labor_standards_apply_from_2029_only():
    for old, new in (("GRI 401", "GRI 104"), ("GRI 405", "GRI 109"), ("GRI 406", "GRI 110")):
        assert pu.gri_successor(old, date(2028, 12, 31)) is None
        assert pu.gri_upcoming(old, CHECKED)["id"] == new
        assert pu.gri_successor(old, date(2029, 1, 1))["id"] == new


def test_gri_financial_sector_standards_are_approved_not_published():
    sector = pu.load_updates()["gri"]["sector_standards"]
    assert [r["id"] for r in sector["approved"]] == ["GRI 16", "GRI 17", "GRI 18"]
    assert {r["effective_date"] for r in sector["approved"]} == {"2029-01-01"}
    assert not {"GRI 16", "GRI 17", "GRI 18"} & {r["id"] for r in pu.gri_sector_standards()}
    assert not any("Banking" in x for x in sector["in_development"])


def test_sbti_title_and_pending_taxonomy_acts():
    assert pu.sbti_standard("CNZS_V1")["title"].endswith("V1.3.2")
    tax = pu.load_updates()["eu_taxonomy"]
    assert [a["id"] for a in tax["delegated_acts"]] == ["(EU) 2026/73"]
    assert {a["status"] for a in tax["pending_acts"]} == {"under_scrutiny"}


# ---------------------------------------------------------------- B Corp, OPIM, Green Claims
def test_b_corp_edition_and_size_tiers():
    meta = list_b_corp_v2_topics()
    assert meta["version"] == REG.get("B_CORP_V2").version == "2.3"
    assert tuple(meta["size_tiers"]) == SIZE_TIERS
    cfg = load_knowledge("frameworks/b_corp_v2.yaml")
    assert all(tuple(t["required_tiers"]) == SIZE_TIERS for t in cfg["topics"])
    assert "Version 7" not in cfg["source"]


@pytest.mark.parametrize(("workers", "revenue", "tier"), [
    (9, None, "micro"), (10, None, "small"), (50, None, "medium"), (250, None, "large"),
    (1000, None, "x_large"), (10_000, None, "xx_large"),
    (None, 1_999_999, "micro"), (None, 75_000_000, "large"), (None, 1_500_000_000, "xx_large"),
    (300, 5_000_000, "small"),        # the lower tier wins
    (20, 400_000_000, "small"),
])
def test_b_corp_size_is_the_lower_of_workers_and_revenue(workers, revenue, tier):
    assert size_tier_for(workers=workers, revenue_usd=revenue) == tier


def test_b_corp_size_rejects_unusable_input():
    for kwargs in ({}, {"workers": 0}, {"revenue_usd": -1}):
        with pytest.raises(ValueError):
            size_tier_for(**kwargs)


def test_b_corp_legacy_tier_names_still_work():
    assert assess_b_corp_v2(description="x", size_tier="enterprise")["size_tier"] == "x_large"
    default = assess_b_corp_v2(description="x")
    assert default["size_tier"] == "micro_small" and "Micro / Small" in default["size_tier_label"]
    for tier in ("large", "X Large", "xx_large"):
        topics = assess_b_corp_v2(description="We measure scope 1 emissions.", size_tier=tier)["topics"]
        climate = next(t for t in topics if t["id"] == "climate_action")
        assert climate["signals_required"] == 2 and "Scope 3" in climate["guidance"]


def test_opim_name_and_green_claims_status():
    from impact_vision.impact.frameworks.ifc_opim import get_opim_framework
    from impact_vision.impact.greenwashing import GCD_STATUS

    assert get_opim_framework().name == "Operating Principles for Impact Management"
    assert all(x in GCD_STATUS for x in ("shelved", "blocked", "2027 work programme", "no formal withdrawal"))
