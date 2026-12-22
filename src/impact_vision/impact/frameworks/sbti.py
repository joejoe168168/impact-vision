"""Local SBTi-related screens, not issuer validation or evidence of conformance.

Corporate V1 arithmetic and the FI checklist have different submission routes.
Application of the full standards, sector paths and evidence review are external.
"""
from __future__ import annotations

from datetime import date
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field


SBTiStatus = Literal["committed", "near_term_validated", "net_zero_validated", "removed", "expired", "none"]
ScreenStatus = Literal["screen_met", "screen_partial", "screen_failed", "insufficient_data", "unsupported_version"]
Percent = Annotated[float, Field(ge=0, le=100)]
CORPORATE_SCOPE = (
    "Local corporate V1 cross-sector numeric screen only; not SBTi validation. "
    "Sector pathways, recent inventory, forward ambition, long-term boundaries "
    "and residual neutralisation require separate assessment."
)


class SBTiClaim(BaseModel):
    """Structured claims only; 'today' in the check is the proposed submission date."""

    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid")
    company_name: str
    standard_version: Literal["CNZS_V1", "CNZS_V2"] | None = None
    base_year: int | None = None
    target_year_near_term: int | None = None
    near_term_pct_reduction: Percent | None = None
    target_year_net_zero: int | None = None
    net_zero_pct_reduction: Percent | None = None
    scope1_2_covered: bool | None = None
    scope1_2_target_coverage_pct: Percent | None = None
    scope3_covered: bool | None = None
    scope3_pct_of_inventory: Percent | None = None
    scope3_target_coverage_pct: Percent | None = None
    sbti_status: SBTiStatus = "none"
    aligned_to_15c: bool | None = None
    sector: str = ""


class SBTiAlignmentCheck(BaseModel):
    company_name: str
    overall_alignment: ScreenStatus
    scope_note: str = CORPORATE_SCOPE
    near_term_pass: bool
    net_zero_pass: bool
    scope3_pass: bool
    thresholds_version: str = "CNZS_V1"
    standards_accepted: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


NEAR_TERM_MIN_PCT_15C = 42.0
SCOPE3_THRESHOLD_INVENTORY_PCT = 40.0
SCOPE3_TARGET_REQUIRED_COVERAGE = 67.0
NET_ZERO_TARGET_LATEST_YEAR = 2050
NET_ZERO_MIN_REDUCTION_PCT = 90.0


def _net_zero_standard_v1_version(today: date) -> str:
    """V1.3.2 took effect on 2026-11-20 with editorial changes only; V1.3.1 applied before."""
    return "V1.3.2" if today >= date(2026, 11, 20) else "V1.3.1"


def check_sbti_alignment(claim: SBTiClaim, *, today: date | None = None) -> SBTiAlignmentCheck:
    """Flag gaps against a small subset of V1 data checks; never infer issuer status."""
    from impact_vision.impact.frameworks import pack_updates

    today = today or date.today()
    accepted = pack_updates.sbti_standard_in_force(today)
    accepted_ids = [row["id"] for row in accepted]
    refs = [
        "Corporate Near-Term Criteria V5.3.1, C13: https://files.sciencebasedtargets.org/production/files/SBTi-criteria.pdf#page=11",
        f"Corporate Net-Zero Standard {_net_zero_standard_v1_version(today)}: https://files.sciencebasedtargets.org/production/files/Net-Zero-Standard.pdf#page=28",
        *[f"{row['title']} — accepted on {today.isoformat()} ({row['source_url']})" for row in accepted],
    ]
    if "CNZS_V1" not in accepted_ids or claim.standard_version == "CNZS_V2":
        note = ("V2.0 is the only version accepted for new submissions on this date."
                if accepted_ids == ["CNZS_V2"] else "Requested version not supported for this submission.")
        return SBTiAlignmentCheck(
            company_name=claim.company_name, overall_alignment="unsupported_version",
            thresholds_version="none", standards_accepted=accepted_ids, near_term_pass=False,
            net_zero_pass=False, scope3_pass=False, references=refs,
            findings=[note, "V2.0 checks are not implemented. No V1 result substituted."],
            recommendations=["Review the applicable criteria with SBTi."],
        )

    findings = []
    recs = []
    if "CNZS_V2" in accepted_ids:
        findings.append("V2.0 is also accepted. Only a local subset of V1 is screened here.")
    withdrawn = claim.sbti_status in {"removed", "expired"} or claim.aligned_to_15c is False
    if withdrawn:
        findings.append("Removed or expired status, or an explicit adverse pathway response. Recheck the claim.")
    scope12 = (claim.scope1_2_covered is True and claim.scope1_2_target_coverage_pct is not None
               and claim.scope1_2_target_coverage_pct >= 95)
    if not scope12:
        recs.append("Document Scope 1 and 2 coverage including the covered percentage (local check: at least 95%).")
    share = claim.scope3_pct_of_inventory
    scope3 = share is not None and (
        share < SCOPE3_THRESHOLD_INVENTORY_PCT or (
            claim.scope3_covered is True and claim.scope3_target_coverage_pct is not None
            and claim.scope3_target_coverage_pct >= SCOPE3_TARGET_REQUIRED_COVERAGE
        )
    )
    if not scope3:
        recs.append("Disclose the Scope 3 inventory share; at 40% or more, document at least 67% near-term coverage.")

    near = False
    year = claim.target_year_near_term
    base = claim.base_year
    reduction = claim.near_term_pct_reduction
    if year is None or base is None or reduction is None:
        recs.append("Provide base year, near-term year and absolute reduction percentage.")
    elif not (2015 <= base < today.year and today.year < year and
              (year == 2030 or 5 <= year - today.year <= 10)):
        findings.append("Outside local submission-year window: 2030 transition or 5–10 years from "
                        "submission and a prior base year from 2015.")
    else:
        required = round((NEAR_TERM_MIN_PCT_15C / 10) * (year - base), 6)
        near = reduction >= required and scope12 and not withdrawn
        findings.append(f"Local linear reduction check: {reduction:g}% stated vs {required:g}% comparator.")
    net = (claim.target_year_net_zero is not None and year is not None
           and today.year < year <= claim.target_year_net_zero <= NET_ZERO_TARGET_LATEST_YEAR
           and claim.net_zero_pct_reduction is not None and claim.net_zero_pct_reduction >= NET_ZERO_MIN_REDUCTION_PCT
           and scope12 and not withdrawn)
    if not net:
        recs.append("Check the long-term year and reduction (local comparator: at least 90% by 2050).")
    overall: ScreenStatus
    if withdrawn:
        overall = "screen_failed"
    elif year is None and claim.target_year_net_zero is None:
        overall = "insufficient_data"
    elif near and net and scope3:
        overall = "screen_met"
    elif near or net:
        overall = "screen_partial"
    else:
        overall = "screen_failed"
    return SBTiAlignmentCheck(
        company_name=claim.company_name, overall_alignment=overall, near_term_pass=near,
        net_zero_pass=net, scope3_pass=scope3, standards_accepted=accepted_ids,
        findings=findings, recommendations=recs, references=refs,
    )


FINZ_VERSION = "FINZ_V1.0"
FINZ_PE_OWNERSHIP_THRESHOLD_PCT = 25.0
FINZ_PE_GRACE_PERIOD_MONTHS = 24
FINZ_PORTFOLIO_COVERAGE_2030_MIN_PCT = 50.0
FINZ_PORTFOLIO_COVERAGE_2040_REQUIRED_PCT = 100.0
FINZ_WINDOW = (
    "SBTi's 8 October 2026 update keeps the FI Near-Term Criteria and FI Net-Zero "
    "Standard available without a specified end date. Select the route for the target type."
)
FINZ_SCOPE = (
    "Local five-point PE checklist, not SBTi validation. Numeric cutoffs are local comparators. "
    "Check the sector, sub-asset class, special exclusions and pathway separately. "
    "Narrative mentions and individual emissions metrics earn no credit."
)


class PEHoldingClimateInput(BaseModel):
    """Use one row per consolidated investee; exclusions require an explicit eligibility review."""

    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1)
    ownership_pct: Percent | None = None
    board_seat: bool | None = None
    months_since_acquisition: int | None = Field(default=None, ge=0)
    invested_value_usd: float | None = Field(default=None, ge=0)
    has_sbti_validated_target: bool | None = None
    onboarding_exclusion_eligible: bool = False
    fossil_fuel_expansion: bool = False
    deforestation_exposed_unmitigated: bool = False


class SBTiFINZInput(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False, extra="forbid")
    fund_name: str = "Impact Fund"
    near_term_portfolio_coverage_2030_pct: Percent | None = None
    portfolio_temperature_score_c: float | None = Field(default=None, gt=0)
    portfolio_coverage_2040_pct: Percent | None = None
    net_zero_target_year: int | None = None
    fossil_expansion_halt_policy: bool | None = None
    deforestation_flag_policy: bool | None = None
    pe_24m_onboarding_policy: bool | None = None
    pcaf_cat15_inventory_disclosed: bool | None = None
    gp_scope1_2_15c_aligned: bool | None = None
    holdings: list[PEHoldingClimateInput] = Field(default_factory=list)


class SBTiFINZResult(BaseModel):
    fund_name: str
    standard_version: str = FINZ_VERSION
    overall_alignment: ScreenStatus
    scope_note: str = FINZ_SCOPE
    readiness_pct: float
    pillars_passed: int
    pillars_total: int = 5
    in_scope_pe_holdings: int = 0
    grace_period_holdings: int = 0
    active_pe_alignment_pct: float | None = None
    fossil_policy_pass: bool
    near_term_2030_pass: bool
    net_zero_2050_pass: bool
    pe_boundary_pass: bool
    disclosure_and_ops_pass: bool
    transition_window_note: str
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=lambda: [
        "https://sciencebasedtargets.org/financial-institutions",
        "https://sciencebasedtargets.org/news/financial-institutions-near-term-criteria-to-continue-without-end-date",
        "https://files.sciencebasedtargets.org/production/files/Financial-Institutions-Net-Zero-Standard.pdf",
    ])


def _active_share(holdings: list[PEHoldingClimateInput]) -> float | None:
    """Observed investee share, never a substitute for a forward target."""
    total = 0.0
    tagged = 0.0
    for h in holdings:
        if h.invested_value_usd is None or h.has_sbti_validated_target is None:
            return None
        total += h.invested_value_usd
        if h.has_sbti_validated_target:
            tagged += h.invested_value_usd
    return round(100.0 * tagged / total, 1) if total else None


def assess_sbti_finz(
    finz: SBTiFINZInput | None = None,
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    structured_inputs: dict[str, Any] | None = None,
    today: date | None = None,
) -> SBTiFINZResult:
    """Check distinct structured signals; never grant credit just for a mention."""
    today = today or date.today()
    if finz is None:
        raw = dict(structured_inputs or {})
        alias = raw.pop("company_name", None)
        if alias and "fund_name" not in raw:
            raw["fund_name"] = alias
        finz = SBTiFINZInput.model_validate(raw)
    elif structured_inputs:
        raise ValueError("Provide one FI input set, not both finz and structured_inputs.")

    findings: list[str] = []
    text = f"{description} {document_text}".strip()
    if text or reported_metrics:
        findings.append("Text and metric mentions are context only. Supply structured FI evidence for each check.")

    # Do not turn negative claims into evidence or ignore an explicit contradiction.
    def denied(subject: str) -> bool:
        return bool(re.search(
            rf"\b(?:no|not|never|without|lack(?:s|ing)?)\b[^.!?;\n]{{0,45}}?\b(?:{subject})\b",
            text, re.IGNORECASE,
        ))

    adverse = any(h.fossil_fuel_expansion or h.deforestation_exposed_unmitigated for h in finz.holdings)
    if adverse:
        findings.append("A holding reports fossil expansion or unmitigated deforestation exposure. Resolve before review.")
    fossil_ok = (finz.fossil_expansion_halt_policy is True and finz.deforestation_flag_policy is True
                 and not adverse and not denied(r"fossil expansion policy|deforestation policy|forest risk screening"))

    keys = [" ".join(h.name.casefold().split()) for h in finz.holdings]
    duplicate = len(set(keys)) != len(keys)
    if duplicate:
        findings.append("Duplicate investee names: consolidate or disambiguate holdings before calculating coverage.")
    complete = not duplicate and all(h.ownership_pct is not None and h.board_seat is not None for h in finz.holdings)
    in_scope = [
        h for h in finz.holdings
        if h.ownership_pct is not None and h.ownership_pct >= FINZ_PE_OWNERSHIP_THRESHOLD_PCT and h.board_seat
    ] if complete else []
    grace = [
        h for h in in_scope
        if finz.pe_24m_onboarding_policy is True and h.onboarding_exclusion_eligible
        and h.months_since_acquisition is not None and h.months_since_acquisition <= FINZ_PE_GRACE_PERIOD_MONTHS
        and not h.fossil_fuel_expansion and not h.deforestation_exposed_unmitigated
        and h.has_sbti_validated_target is False
    ]
    active = [h for h in in_scope if h not in grace]
    active_pct = _active_share(active)
    boundary_ok = (bool(active) and active_pct is not None and finz.pe_24m_onboarding_policy is True
                   and not denied(r"board seat|onboarding policy"))
    coverage = finz.near_term_portfolio_coverage_2030_pct
    temp = finz.portfolio_temperature_score_c
    near_ok = (coverage is not None and coverage >= FINZ_PORTFOLIO_COVERAGE_2030_MIN_PCT
               and (temp is None or temp <= 1.75) and not denied(r"finz commitment|portfolio target"))
    net_ok = (finz.net_zero_target_year is not None and today.year <= finz.net_zero_target_year <= NET_ZERO_TARGET_LATEST_YEAR
              and finz.portfolio_coverage_2040_pct == FINZ_PORTFOLIO_COVERAGE_2040_REQUIRED_PCT
              and not denied(r"net[- ]zero"))
    ops_ok = (finz.pcaf_cat15_inventory_disclosed is True and finz.gp_scope1_2_15c_aligned is True
              and not denied(r"pcaf|financed emissions|operational emissions"))

    checks = [
        (fossil_ok, "Obtain both policies and resolve any adverse holdings."),
        (boundary_ok, "Supply the onboarding policy and distinct holdings with known boundary, exposure and target status."),
        (near_ok, "Document the 2030 coverage target and investigate any contradictory temperature indicator."),
        (net_ok, "Provide both the fund target year and explicit 2040 coverage."),
        (ops_ok, "Provide separate Category 15 and GP operational evidence."),
    ]
    recs = [message for ok, message in checks if not ok]
    passed = sum(1 for ok, _ in checks if ok)
    has_data = any(getattr(finz, k) is not None for k in finz.model_fields_set if k not in {"holdings", "fund_name"})
    overall: ScreenStatus
    if adverse or duplicate:
        overall = "screen_failed"
    elif not has_data and not finz.holdings:
        overall = "insufficient_data"
    elif passed == len(checks):
        overall = "screen_met"
    else:
        overall = "screen_partial" if passed else "screen_failed"
    return SBTiFINZResult(
        fund_name=finz.fund_name, overall_alignment=overall,
        readiness_pct=round(100 * passed / len(checks), 1), pillars_passed=passed,
        in_scope_pe_holdings=len(in_scope), grace_period_holdings=len(grace),
        active_pe_alignment_pct=active_pct, fossil_policy_pass=fossil_ok,
        near_term_2030_pass=near_ok, net_zero_2050_pass=net_ok,
        pe_boundary_pass=boundary_ok, disclosure_and_ops_pass=ops_ok,
        transition_window_note=FINZ_WINDOW, findings=findings, recommendations=recs,
    )


def finz_to_text(res: SBTiFINZResult) -> str:
    lines = [
        f"SBTi FINANCIAL INSTITUTIONS NET-ZERO ({res.standard_version}) — {res.fund_name}",
        "=" * 64,
        res.scope_note,
        f"Local checklist: {res.overall_alignment} ({res.readiness_pct:.1f}% · {res.pillars_passed}/{res.pillars_total} checks)",
        f"Submission routes: {res.transition_window_note}",
        "",
        f"  [{'INPUT' if res.fossil_policy_pass else 'GAP'}] 1. Fossil expansion and deforestation policies",
        f"  [{'INPUT' if res.pe_boundary_pass else 'GAP'}] 2. PE boundary and onboarding evidence",
        f"  [{'INPUT' if res.near_term_2030_pass else 'GAP'}] 3. 2030 coverage target (local comparator: 50%)",
        f"  [{'INPUT' if res.net_zero_2050_pass else 'GAP'}] 4. Net-zero year and 2040 coverage (local comparator: 100%)",
        f"  [{'INPUT' if res.disclosure_and_ops_pass else 'GAP'}] 5. Category 15 inventory and GP operations",
    ]
    if res.findings:
        lines += ["", "Findings:"] + [f"  - {f}" for f in res.findings]
    if res.recommendations:
        lines += ["", "Recommendations:"] + [f"  - {r}" for r in res.recommendations]
    return "\n".join(lines)
