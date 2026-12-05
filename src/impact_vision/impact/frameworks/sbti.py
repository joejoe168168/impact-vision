"""SBTi — Science Based Targets initiative alignment checker.

Evaluates a company's emissions reduction commitments against the numerical
thresholds of the *SBTi Corporate Net-Zero Standard V1* and the near-term
criteria. The versions accepted for submissions on a given day (V1.3.1 until
2028-01-31, V2.0 from 2027-02-01) come from ``data/frameworks/updates.yaml``.
V2.0's own thresholds are not encoded (its text was not read): the check says
which thresholds it applied and, once V2.0 is accepted, that a V2.0 review is due.

References:
- https://sciencebasedtargets.org/resources/files/Net-Zero-Standard.pdf
- https://sciencebasedtargets.org/resources/files/SBTi-criteria.pdf
"""
from __future__ import annotations

from datetime import date
import re
from typing import Any, Literal

from pydantic import BaseModel, Field


SBTiStatus = Literal["committed", "near_term_validated", "net_zero_validated", "removed", "expired", "none"]


class SBTiClaim(BaseModel):
    """Claims provided by a company about its targets."""
    company_name: str
    base_year: int | None = None
    target_year_near_term: int | None = None
    near_term_pct_reduction: float | None = None
    target_year_net_zero: int | None = None
    net_zero_pct_reduction: float | None = None
    scope1_2_covered: bool = False
    scope3_covered: bool = False
    scope3_pct_of_inventory: float = 0.0
    sbti_status: SBTiStatus = "none"
    aligned_to_15c: bool | None = None
    sector: str = ""


class SBTiAlignmentCheck(BaseModel):
    company_name: str
    overall_alignment: Literal["aligned", "partially_aligned", "not_aligned", "insufficient_data"]
    near_term_pass: bool
    net_zero_pass: bool
    scope3_pass: bool
    thresholds_version: str = "CNZS_V1"
    standards_accepted: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


# Minimum cross-sector reduction rates (Scope 1+2) per SBTi:
# - 1.5°C pathway: 4.2% linear annual reduction
# - Well-below 2°C: 2.5%
# - 2°C: 1.23% (no longer accepted by SBTi for new targets since Jul 2022)
NEAR_TERM_MIN_PCT_15C = 42.0  # for 10-year target
SCOPE3_THRESHOLD_INVENTORY_PCT = 40.0
SCOPE3_TARGET_REQUIRED_COVERAGE = 67.0  # SBTi: must cover 2/3 of total Scope 3 if material
NET_ZERO_TARGET_LATEST_YEAR = 2050
NET_ZERO_MIN_REDUCTION_PCT = 90.0


def _versions_in_force(today: date) -> list[dict[str, Any]]:
    from impact_vision.impact.frameworks import pack_updates

    rows: list[dict[str, Any]] = pack_updates.sbti_standard_in_force(today)
    return rows


def check_sbti_alignment(claim: SBTiClaim, *, today: date | None = None) -> SBTiAlignmentCheck:
    today = today or date.today()
    findings: list[str] = []
    recommendations: list[str] = []
    from impact_vision.impact.frameworks import pack_updates

    thresholds = pack_updates.sbti_thresholds()
    applied = pack_updates.sbti_standard(str(thresholds.get("version", "CNZS_V1"))) or {}
    accepted = _versions_in_force(today)
    refs: list[str] = [f"Thresholds applied: {applied.get('title', thresholds.get('version'))}"
                       f" ({applied.get('source_url', '')})"]

    # Near-term target validation
    near_term_pass = False
    if claim.target_year_near_term and claim.near_term_pct_reduction is not None and claim.base_year:
        years = claim.target_year_near_term - claim.base_year
        if years <= 0 or years > 15:
            findings.append(
                f"Near-term target window ({years} years) outside SBTi 5-15 year range."
            )
        else:
            required = (NEAR_TERM_MIN_PCT_15C / 10) * years
            if claim.near_term_pct_reduction >= required:
                near_term_pass = True
                findings.append(
                    f"Near-term target meets 1.5°C pathway "
                    f"({claim.near_term_pct_reduction:.1f}% vs required {required:.1f}%)."
                )
            else:
                findings.append(
                    f"Near-term target below 1.5°C pathway "
                    f"({claim.near_term_pct_reduction:.1f}% vs required {required:.1f}%)."
                )
                recommendations.append(
                    f"Increase near-term target to ≥{required:.1f}% by {claim.target_year_near_term}."
                )
    else:
        findings.append("No quantified near-term target with base year provided.")
        recommendations.append("Set a 5-15 year near-term target with explicit base year and Scope 1+2 reduction %.")

    # Net-zero target validation
    net_zero_pass = False
    if claim.target_year_net_zero and claim.net_zero_pct_reduction is not None:
        if claim.target_year_net_zero > NET_ZERO_TARGET_LATEST_YEAR:
            findings.append(
                f"Net-zero target year {claim.target_year_net_zero} exceeds SBTi maximum {NET_ZERO_TARGET_LATEST_YEAR}."
            )
        elif claim.net_zero_pct_reduction < NET_ZERO_MIN_REDUCTION_PCT:
            findings.append(
                f"Net-zero reduction commitment ({claim.net_zero_pct_reduction:.1f}%) "
                f"below SBTi minimum ({NET_ZERO_MIN_REDUCTION_PCT:.0f}%)."
            )
            recommendations.append(
                f"Commit to ≥{NET_ZERO_MIN_REDUCTION_PCT:.0f}% absolute reduction by {claim.target_year_net_zero}; "
                "neutralise residuals with permanent removals."
            )
        else:
            net_zero_pass = True
            findings.append("Net-zero commitment meets SBTi Net-Zero Standard.")
    else:
        findings.append("No net-zero target submitted.")
        recommendations.append("Set a net-zero target ≤2050 with ≥90% absolute reduction.")

    # Scope 3
    scope3_pass = True
    if claim.scope3_pct_of_inventory >= SCOPE3_THRESHOLD_INVENTORY_PCT:
        if not claim.scope3_covered:
            scope3_pass = False
            findings.append(
                f"Scope 3 emissions are material ({claim.scope3_pct_of_inventory:.0f}% of inventory) "
                "but no Scope 3 target is set."
            )
            recommendations.append(
                f"Set a Scope 3 target covering ≥{SCOPE3_TARGET_REQUIRED_COVERAGE:.0f}% of category inventory."
            )

    # Status sanity checks
    if claim.sbti_status == "removed" or claim.sbti_status == "expired":
        findings.append(f"SBTi status flagged as {claim.sbti_status} — public commitments lapsed.")
        recommendations.append("Re-submit targets to SBTi for re-validation.")

    # Version window (R6): say which thresholds were used when a later version is accepted.
    accepted_ids = [row["id"] for row in accepted]
    if not thresholds.get("v2_thresholds_recorded") and "CNZS_V2" in accepted_ids:
        only_v2 = thresholds.get("version") not in accepted_ids
        findings.append(
            "Checked against the V1 numerical thresholds; Corporate Net-Zero Standard V2.0 "
            + ("is the only version accepted for new submissions" if only_v2 else "is also accepted")
            + f" on {today.isoformat()} and its criteria are not encoded here."
        )
        recommendations.append("Review the targets against the SBTi Corporate Net-Zero Standard V2.0 criteria.")

    # Aggregate
    has_data = bool(claim.target_year_near_term or claim.target_year_net_zero)
    if not has_data:
        overall: Literal["aligned", "partially_aligned", "not_aligned", "insufficient_data"] = "insufficient_data"
    elif near_term_pass and net_zero_pass and scope3_pass:
        overall = "aligned"
    elif near_term_pass or net_zero_pass:
        overall = "partially_aligned"
    else:
        overall = "not_aligned"

    return SBTiAlignmentCheck(
        company_name=claim.company_name,
        overall_alignment=overall,
        near_term_pass=near_term_pass,
        net_zero_pass=net_zero_pass,
        scope3_pass=scope3_pass,
        thresholds_version=str(thresholds.get("version", "CNZS_V1")),
        standards_accepted=accepted_ids,
        findings=findings,
        recommendations=recommendations,
        references=refs + [
            f"{row['title']} — accepted for target submissions on {today.isoformat()} ({row['source_url']})"
            for row in accepted
        ],
    )


# ---------------------------------------------------------------------------
# SBTi Financial Institutions Net-Zero (FINZ) Standard V1.0 (PE / Impact Funds)
# ---------------------------------------------------------------------------

FINZ_VERSION = "FINZ_V1.0"
FINZ_MANDATORY_FROM = date(2027, 1, 1)  # FINT V2 coexists with FINZ V1.0 until 2026-12-31
FINZ_PE_OWNERSHIP_THRESHOLD_PCT = 25.0
FINZ_PE_GRACE_PERIOD_MONTHS = 24
FINZ_PORTFOLIO_COVERAGE_2030_MIN_PCT = 50.0
FINZ_PORTFOLIO_COVERAGE_2040_REQUIRED_PCT = 100.0


class PEHoldingClimateInput(BaseModel):
    """Single private-equity / venture / private-credit holding for SBTi FINZ screening."""

    name: str
    ownership_pct: float = 0.0
    board_seat: bool = False
    months_since_acquisition: int = 0
    invested_value_usd: float = 1_000_000.0
    has_sbti_validated_target: bool = False
    fossil_fuel_expansion: bool = False
    deforestation_exposed_unmitigated: bool = False


class SBTiFINZInput(BaseModel):
    """Inputs for SBTi Financial Institutions Net-Zero (FINZ V1.0) assessment."""

    fund_name: str = "Impact Fund"
    near_term_portfolio_coverage_2030_pct: float | None = None
    portfolio_temperature_score_c: float | None = None
    portfolio_coverage_2040_pct: float | None = None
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
    overall_alignment: Literal["aligned", "partially_aligned", "not_aligned", "insufficient_data"]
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
    references: list[str] = Field(
        default_factory=lambda: [
            "SBTi Financial Institutions Net-Zero (FINZ) Standard V1.0 (https://sciencebasedtargets.org/financial-institutions)",
            "PCAF Global GHG Standard Part A — Scope 3 Category 15 Financed Emissions",
        ]
    )


def assess_sbti_finz(
    finz: SBTiFINZInput | None = None,
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    structured_inputs: dict[str, Any] | None = None,
    today: date | None = None,
) -> SBTiFINZResult:
    """Assess a PE/VC or impact fund against SBTi FINZ V1.0."""
    today = today or date.today()
    raw = dict(structured_inputs or {})
    if finz is None:
        allowed = set(SBTiFINZInput.model_fields)
        filtered = {k: v for k, v in raw.items() if k in allowed}
        if "fund_name" not in filtered and raw.get("company_name"):
            filtered["fund_name"] = str(raw["company_name"])
        finz = SBTiFINZInput.model_validate(filtered)

    blob = " ".join([description or "", document_text or ""]).strip()
    lower = blob.lower()
    metrics = reported_metrics or {}

    findings: list[str] = []
    recs: list[str] = []

    # 1. Fossil-fuel expansion halt & deforestation / portfolio segmentation
    fossil_cue = bool(
        re.search(
            r"\b(?:no new coal|fossil[- ]fuel exclusion|coal phase[- ]out|halt.*fossil|unabated fossil|fossil expansion)\b",
            lower,
        )
    )
    deforest_cue = bool(
        re.search(r"\b(?:deforestation[- ]free|flag target|zero deforestation|eudr|forest risk)\b", lower)
    )
    holding_fossil_breach = any(h.fossil_fuel_expansion for h in finz.holdings)
    holding_deforest_breach = any(h.deforestation_exposed_unmitigated for h in finz.holdings)
    fossil_ok = (finz.fossil_expansion_halt_policy is True or (finz.fossil_expansion_halt_policy is None and fossil_cue)) and not holding_fossil_breach
    deforest_ok = (finz.deforestation_flag_policy is True or (finz.deforestation_flag_policy is None and deforest_cue)) and not holding_deforest_breach
    fossil_policy_pass = bool(fossil_ok and deforest_ok)
    if holding_fossil_breach:
        findings.append("Portfolio contains holding(s) engaged in unabated fossil-fuel expansion (breaches FINZ immediate halt rule).")
    if holding_deforest_breach:
        findings.append("Portfolio contains unmitigated deforestation-exposed holding(s) without FLAG transition plan.")
    if fossil_policy_pass:
        findings.append("Fossil-fuel expansion halt and deforestation/FLAG portfolio segmentation policies verified.")
    else:
        recs.append(
            "Adopt an immediate halt to new unabated coal/oil/gas expansion financing and segment deforestation-exposed (FLAG) holdings."
        )

    # 2. PE boundary (>=25% ownership + board seat) & 24-month post-investment grace period
    in_scope = [
        h for h in finz.holdings if h.ownership_pct >= FINZ_PE_OWNERSHIP_THRESHOLD_PCT and h.board_seat
    ]
    grace = [h for h in in_scope if h.months_since_acquisition <= FINZ_PE_GRACE_PERIOD_MONTHS and not h.fossil_fuel_expansion]
    mature = [h for h in in_scope if h not in grace]
    active_align_pct: float | None = None
    if mature:
        total_val = sum(max(h.invested_value_usd, 0.0) for h in mature) or float(len(mature))
        aligned_val = sum(
            (max(h.invested_value_usd, 0.0) if sum(max(x.invested_value_usd, 0.0) for x in mature) > 0 else 1.0)
            for h in mature
            if h.has_sbti_validated_target
        )
        active_align_pct = round(100.0 * aligned_val / total_val, 1)

    boundary_cue = bool(
        re.search(r"\b(?:25%\s*ownership|board seat|24[- ]month|post[- ]investmentonboarding|grace period|stewardship)\b", lower)
    )
    pe_boundary_pass = bool(
        finz.pe_24m_onboarding_policy is True
        or boundary_cue
        or (in_scope and (active_align_pct is None or active_align_pct >= FINZ_PORTFOLIO_COVERAGE_2030_MIN_PCT))
    )
    if in_scope:
        findings.append(
            f"PE active-ownership boundary (>=25% equity + board seat): {len(in_scope)} holding(s) in scope "
            f"({len(grace)} in 24-month post-acquisition grace window)."
        )
    if not pe_boundary_pass:
        recs.append(
            "Encode SBTi FINZ private-equity boundary rules (>=25% ownership + board seat in mandatory scope; 24-month onboarding grace window for new non-fossil deals)."
        )

    # 3. Near-term 2030 portfolio coverage / temperature alignment target
    cov_2030 = finz.near_term_portfolio_coverage_2030_pct
    if cov_2030 is None and active_align_pct is not None:
        cov_2030 = active_align_pct
    temp_ok = finz.portfolio_temperature_score_c is not None and finz.portfolio_temperature_score_c <= 1.75
    nt_cue = bool(
        re.search(r"\b(?:portfolio coverage|temperature rating|2030.*target|finz|fint|1\.5\s*°?c\s*portfolio)\b", lower)
    )
    near_term_2030_pass = bool(
        (cov_2030 is not None and cov_2030 >= FINZ_PORTFOLIO_COVERAGE_2030_MIN_PCT)
        or temp_ok
        or (cov_2030 is None and finz.portfolio_temperature_score_c is None and nt_cue)
    )
    if near_term_2030_pass:
        detail = (
            f"{cov_2030:.1f}% 2030 portfolio coverage"
            if cov_2030 is not None
            else f"{finz.portfolio_temperature_score_c:.2f}°C temperature rating"
            if finz.portfolio_temperature_score_c is not None
            else "documented 2030 portfolio alignment target"
        )
        findings.append(f"Near-term FI portfolio target meets FINZ pathway ({detail}).")
    else:
        recs.append(
            "Set a 2030 near-term portfolio alignment target (>=50% SBTi-validated investees on linear path to 100% by 2040, or <=1.75°C Scope 1+2+3 temperature score)."
        )

    # 4. Long-term Net-Zero <=2050 & 100% 2040 portfolio coverage
    nz_cue = bool(re.search(r"\b(?:net[- ]zero by 20(?:3\d|4\d|50)|2050 net[- ]zero|100%.*by 2040)\b", lower))
    cov_2040_ok = finz.portfolio_coverage_2040_pct is None or finz.portfolio_coverage_2040_pct >= FINZ_PORTFOLIO_COVERAGE_2040_REQUIRED_PCT
    net_zero_2050_pass = bool(
        ((finz.net_zero_target_year is not None and finz.net_zero_target_year <= NET_ZERO_TARGET_LATEST_YEAR) or nz_cue)
        and cov_2040_ok
    )
    if net_zero_2050_pass:
        findings.append("Long-term fund net-zero target (<=2050 with 100% portfolio alignment trajectory) verified.")
    else:
        recs.append("Commit to 100% SBTi-aligned portfolio coverage by 2040 and fund-level net-zero by <=2050.")

    # 5. PCAF Category 15 financed emissions & GP Scope 1+2 inventory
    pcaf_cue = bool(
        re.search(r"\b(?:pcaf|category 15|financed emissions|attribution factor|evic)\b", lower)
        or any(k in metrics for k in ("OI4112", "OI1479", "PCAF_TCO2E", "FINANCED_EMISSIONS"))
    )
    ops_cue = bool(re.search(r"\b(?:scope 1\s*(?:and|&|\+)\s*2|operational emissions)\b", lower))
    disclosure_and_ops_pass = bool(
        (finz.pcaf_cat15_inventory_disclosed is True or pcaf_cue)
        and (finz.gp_scope1_2_15c_aligned is not False)
        and (finz.gp_scope1_2_15c_aligned is True or finz.pcaf_cat15_inventory_disclosed is True or ops_cue or pcaf_cue)
    )
    if disclosure_and_ops_pass:
        findings.append("PCAF Scope 3 Category 15 financed-emissions disclosure and GP operational boundary addressed.")
    else:
        recs.append("Disclose annual Scope 3 Category 15 financed emissions (PCAF Part A) alongside GP Scope 1+2 1.5°C reductions.")

    pillars = [
        fossil_policy_pass,
        pe_boundary_pass,
        near_term_2030_pass,
        net_zero_2050_pass,
        disclosure_and_ops_pass,
    ]
    passed = sum(1 for p in pillars if p)
    readiness_pct = round(100.0 * passed / len(pillars), 1)

    has_signal = bool(
        blob
        or metrics
        or finz.holdings
        or finz.near_term_portfolio_coverage_2030_pct is not None
        or finz.net_zero_target_year is not None
        or finz.fossil_expansion_halt_policy is not None
    )
    if not has_signal:
        overall: Literal["aligned", "partially_aligned", "not_aligned", "insufficient_data"] = "insufficient_data"
    elif passed == 5 and not holding_fossil_breach:
        overall = "aligned"
    elif passed >= 3 and not holding_fossil_breach:
        overall = "partially_aligned"
    else:
        overall = "not_aligned"

    if today < FINZ_MANDATORY_FROM:
        window_note = (
            f"As of {today.isoformat()}, SBTi FINZ V1.0 coexists with FINT Criteria V2 through 2026-12-31; "
            "FINZ V1.0 becomes required for new FI target submissions from 2027-01-01."
        )
    else:
        window_note = (
            f"As of {today.isoformat()}, SBTi FINZ V1.0 is the mandatory standard for new financial-institution submissions."
        )

    return SBTiFINZResult(
        fund_name=finz.fund_name,
        overall_alignment=overall,
        readiness_pct=readiness_pct,
        pillars_passed=passed,
        in_scope_pe_holdings=len(in_scope),
        grace_period_holdings=len(grace),
        active_pe_alignment_pct=active_align_pct,
        fossil_policy_pass=fossil_policy_pass,
        near_term_2030_pass=near_term_2030_pass,
        net_zero_2050_pass=net_zero_2050_pass,
        pe_boundary_pass=pe_boundary_pass,
        disclosure_and_ops_pass=disclosure_and_ops_pass,
        transition_window_note=window_note,
        findings=findings,
        recommendations=recs,
    )


def finz_to_text(res: SBTiFINZResult) -> str:
    lines = [
        f"SBTi FINANCIAL INSTITUTIONS NET-ZERO ({res.standard_version}) — {res.fund_name}",
        "=" * 64,
        f"Overall Alignment: {res.overall_alignment.upper()} ({res.readiness_pct:.1f}% · {res.pillars_passed}/{res.pillars_total} pillars)",
        f"Submission Window: {res.transition_window_note}",
        "",
        f"  [{'OK' if res.fossil_policy_pass else 'GAP'}] 1. Immediate Fossil Expansion Halt & FLAG Deforestation Policy",
        f"  [{'OK' if res.pe_boundary_pass else 'GAP'}] 2. PE Active-Ownership Boundary (>=25% + Board Seat) & 24m Grace Period",
        f"  [{'OK' if res.near_term_2030_pass else 'GAP'}] 3. Near-Term 2030 Portfolio Coverage (>=50%) / Temperature Target",
        f"  [{'OK' if res.net_zero_2050_pass else 'GAP'}] 4. Long-Term Net-Zero (<=2050) & 100% Coverage by 2040",
        f"  [{'OK' if res.disclosure_and_ops_pass else 'GAP'}] 5. PCAF Category 15 Financed Emissions & GP Scope 1+2 Alignment",
    ]
    if res.findings:
        lines += ["", "Findings:"] + [f"  - {f}" for f in res.findings]
    if res.recommendations:
        lines += ["", "Recommendations:"] + [f"  - {r}" for r in res.recommendations]
    return "\n".join(lines)
