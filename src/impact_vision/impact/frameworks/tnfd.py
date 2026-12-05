"""TNFD v1 — Taskforce on Nature-related Financial Disclosures.

Implements the *LEAP* approach (Locate, Evaluate, Assess, Prepare) and the
14 TNFD recommended disclosures across Governance, Strategy, Risk &
Impact Management, and Metrics & Targets.

Reference: https://tnfd.global/recommendations-of-the-tnfd/ (v1.0, Sep 2023)

Status (2026-10-06): TNFD is pausing new technical work and now *feeds the
ISSB*. The ISSB is building an IFRS Practice Statement on nature-related
disclosures on the TNFD recommendations (exposure draft targeted for October
2026). The LEAP / 14-disclosure structure below remains the best screening
proxy until that text is final; see ``TNFD_STATUS``.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

TNFD_STATUS = (
    "TNFD recommendations v1.0 — feeding the ISSB: the ISSB nature-related Practice "
    "Statement (exposure draft, Oct 2026) builds on them; TNFD has paused new technical work."
)


TNFDPillar = Literal["governance", "strategy", "risk_management", "metrics_targets"]


class TNFDDisclosure(BaseModel):
    code: str
    pillar: TNFDPillar
    title: str
    description: str
    iris_cross_refs: list[str] = Field(default_factory=list)


# All 14 recommended disclosures (TNFD v1, mapped to closest IRIS+ proxies
# where they exist; many are governance-only and have no IRIS+ analog).
TNFD_DISCLOSURES: list[TNFDDisclosure] = [
    # Governance
    TNFDDisclosure(code="G.A", pillar="governance",
                   title="Board oversight of nature-related issues",
                   description="Describe board oversight of nature-related dependencies, impacts, risks and opportunities."),
    TNFDDisclosure(code="G.B", pillar="governance",
                   title="Management role in nature-related issues",
                   description="Describe management's role in assessing and managing nature-related dependencies, impacts, risks and opportunities."),
    TNFDDisclosure(code="G.C", pillar="governance",
                   title="Indigenous Peoples & local communities",
                   description="Describe organisation's human rights policies and engagement with affected stakeholders."),
    # Strategy
    TNFDDisclosure(code="S.A", pillar="strategy",
                   title="Material nature-related issues",
                   description="Describe nature-related dependencies, impacts, risks and opportunities identified over short, medium and long term."),
    TNFDDisclosure(code="S.B", pillar="strategy",
                   title="Effects on business model & strategy",
                   description="Describe effects of material nature issues on business model, value chain, strategy and financial planning."),
    TNFDDisclosure(code="S.C", pillar="strategy",
                   title="Resilience & scenario analysis",
                   description="Describe resilience of strategy considering different nature-related scenarios."),
    TNFDDisclosure(code="S.D", pillar="strategy",
                   title="Priority locations",
                   description="Disclose locations of assets / activities meeting TNFD priority-location criteria.",
                   iris_cross_refs=["PD6424", "PD1676", "PD2854"]),
    # Risk & Impact Management
    TNFDDisclosure(code="R.A1", pillar="risk_management",
                   title="Direct operations risk processes",
                   description="Describe processes for identifying, assessing and prioritising nature risks in direct operations."),
    TNFDDisclosure(code="R.A2", pillar="risk_management",
                   title="Upstream / downstream value chain processes",
                   description="Describe processes for identifying nature risks in upstream and downstream value chain."),
    TNFDDisclosure(code="R.B", pillar="risk_management",
                   title="Risk management",
                   description="Describe processes for managing nature-related dependencies, impacts, risks and opportunities."),
    TNFDDisclosure(code="R.C", pillar="risk_management",
                   title="Integration into overall risk",
                   description="Describe how nature processes are integrated into overall risk management."),
    # Metrics & Targets
    TNFDDisclosure(code="M.A", pillar="metrics_targets",
                   title="Metrics for material risks & opportunities",
                   description="Disclose metrics used to assess and manage material nature-related risks and opportunities.",
                   iris_cross_refs=["PI6887", "OI5929", "PD6363"]),
    TNFDDisclosure(code="M.B", pillar="metrics_targets",
                   title="Metrics for impacts & dependencies",
                   description="Disclose metrics used to assess impacts and dependencies on nature.",
                   iris_cross_refs=["PI6887", "OI5408", "PD8494"]),
    TNFDDisclosure(code="M.C", pillar="metrics_targets",
                   title="Targets & performance",
                   description="Describe targets and goals used to manage nature-related issues and performance against them."),
]


class TNFDAssessmentResult(BaseModel):
    company_name: str
    disclosure_count_total: int
    disclosure_count_addressed: int
    coverage_pct: float
    by_pillar: dict[str, dict[str, int]]
    addressed_codes: list[str]
    missing_codes: list[str]
    leap_progress: dict[str, str]
    findings: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    status: str = TNFD_STATUS


class TNFDInput(BaseModel):
    """Inputs for a TNFD self-assessment."""
    company_name: str
    addressed_disclosure_codes: list[str] = Field(default_factory=list)
    leap_locate_done: bool = False
    leap_evaluate_done: bool = False
    leap_assess_done: bool = False
    leap_prepare_done: bool = False
    sector: str = ""


def assess_tnfd(input_data: TNFDInput) -> TNFDAssessmentResult:
    addressed = set(input_data.addressed_disclosure_codes)
    by_pillar: dict[str, dict[str, int]] = {}
    addressed_codes: list[str] = []
    missing_codes: list[str] = []

    for d in TNFD_DISCLOSURES:
        bucket = by_pillar.setdefault(d.pillar, {"total": 0, "addressed": 0})
        bucket["total"] += 1
        if d.code in addressed:
            bucket["addressed"] += 1
            addressed_codes.append(d.code)
        else:
            missing_codes.append(d.code)

    total = len(TNFD_DISCLOSURES)
    coverage = (len(addressed_codes) / total * 100) if total else 0.0

    leap = {
        "Locate": "complete" if input_data.leap_locate_done else "todo",
        "Evaluate": "complete" if input_data.leap_evaluate_done else "todo",
        "Assess": "complete" if input_data.leap_assess_done else "todo",
        "Prepare": "complete" if input_data.leap_prepare_done else "todo",
    }

    findings: list[str] = []
    recs: list[str] = []
    if coverage < 50:
        findings.append(f"TNFD coverage {coverage:.0f}% — below recommended baseline (50%) for first-year reporters.")
        recs.append("Address governance disclosures (G.A, G.B) first; they're the lowest-effort entry point.")
    if not input_data.leap_locate_done:
        recs.append("Complete LEAP-Locate using ENCORE / WWF Risk Filter before next reporting cycle.")
    if "S.D" not in addressed:
        recs.append("Disclose priority locations (S.D) — required for v1 'core' alignment.")

    return TNFDAssessmentResult(
        company_name=input_data.company_name,
        disclosure_count_total=total,
        disclosure_count_addressed=len(addressed_codes),
        coverage_pct=round(coverage, 1),
        by_pillar=by_pillar,
        addressed_codes=addressed_codes,
        missing_codes=missing_codes,
        leap_progress=leap,
        findings=findings,
        recommendations=recs,
    )


def assess_nature_disclosures(
    *,
    company_name: str = "Company",
    description: str = "",
    document_text: str = "",
    sector: str = "",
    reported_metrics: dict[str, str] | None = None,
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Screen free-text & metrics against TNFD v1.0 LEAP + ISSB Oct 2026 Nature Exposure Draft."""
    import re

    from impact_vision.impact.knowledge import load_knowledge
    from impact_vision.impact.negation import asserted

    cfg = dict(load_knowledge("frameworks/tnfd_issb_nature.yaml"))
    inputs = dict(structured_inputs or {})
    metrics = {str(k).upper(): str(v) for k, v in (reported_metrics or {}).items()}
    combined = f"{description}\n{document_text}".strip()
    sentences = [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", combined)
        if len(s.strip()) > 3
    ]

    raw_codes = inputs.get("addressed_disclosure_codes")
    explicit_codes = set(raw_codes) if isinstance(raw_codes, list) else set()
    cue_map: dict[str, list[str]] = cfg.get("disclosure_cues") or {}
    evidence_by_code: dict[str, list[str]] = {}
    for d in TNFD_DISCLOSURES:
        ev: list[str] = []
        if d.code in explicit_codes:
            ev.append(f"Explicitly marked addressed ({d.code})")
        for ref in d.iris_cross_refs:
            if ref.upper() in metrics:
                ev.append(f"IRIS+ metric {ref} reported ({metrics[ref.upper()]})")
        for pat in cue_map.get(d.code, []):
            rx = re.compile(pat, re.IGNORECASE)
            for s in sentences:
                m = rx.search(s)
                if m and asserted(s, m.start(), m.end()):
                    ev.append(s if len(s) <= 165 else s[:162] + "…")
                    break
        if ev:
            evidence_by_code[d.code] = ev

    leap_evidence: dict[str, list[str]] = {}
    leap_done: dict[str, bool] = {}
    for phase, pinfo in (cfg.get("leap_phases") or {}).items():
        ev = []
        flag_key = f"leap_{phase.lower()}_done"
        if bool(inputs.get(flag_key)):
            ev.append(f"Structured input: {flag_key}=True")
        for pat in pinfo.get("cues", []):
            rx = re.compile(pat, re.IGNORECASE)
            for s in sentences:
                m = rx.search(s)
                if m and asserted(s, m.start(), m.end()):
                    ev.append(s if len(s) <= 165 else s[:162] + "…")
                    break
        leap_evidence[phase] = ev
        leap_done[phase] = bool(ev)

    core = assess_tnfd(
        TNFDInput(
            company_name=str(inputs.get("company_name") or company_name or "Company"),
            addressed_disclosure_codes=list(evidence_by_code.keys()),
            leap_locate_done=leap_done.get("Locate", False),
            leap_evaluate_done=leap_done.get("Evaluate", False),
            leap_assess_done=leap_done.get("Assess", False),
            leap_prepare_done=leap_done.get("Prepare", False),
            sector=sector,
        )
    )
    fpic_addressed = "G.C" in evidence_by_code
    gbf_target15_ready = core.coverage_pct >= 70.0 and all(leap_done.values())
    if not fpic_addressed:
        core.recommendations.append(
            "Document Indigenous Peoples & Local Communities / FPIC engagement (G.C) — emphasized in ISSB Practice Statement 1 ED."
        )

    return {
        **core.model_dump(mode="json"),
        "standard": cfg["standard"],
        "version": cfg["version"],
        "as_of": cfg["as_of"],
        "evidence_by_code": evidence_by_code,
        "leap_evidence": leap_evidence,
        "fpic_iplc_addressed": fpic_addressed,
        "gbf_target_15_ready": gbf_target15_ready,
    }


def to_text(result: dict[str, Any]) -> str:
    leap = result.get("leap_progress") or {}
    leap_str = " | ".join(f"{k}: {v}" for k, v in leap.items()) if isinstance(leap, dict) else ""
    lines = [
        f"{result.get('standard', 'TNFD / ISSB Nature Disclosures')} ({result.get('version', '')})",
        "=" * 64,
        f"Coverage: {result['coverage_pct']}% ({result['disclosure_count_addressed']}/{result['disclosure_count_total']} disclosures) · "
        f"GBF Target 15 Ready: {'YES' if result.get('gbf_target_15_ready') else 'NO'}",
        f"LEAP Progress: {leap_str}",
        f"Indigenous Peoples / FPIC (G.C): {'Addressed' if result.get('fpic_iplc_addressed') else 'Gap'}",
        "",
        "Disclosures by Pillar:",
    ]
    by_pillar = result.get("by_pillar") or {}
    if isinstance(by_pillar, dict):
        for pillar, counts in by_pillar.items():
            lines.append(f"  - {pillar}: {counts['addressed']}/{counts['total']} addressed")
    recs = result.get("recommendations") or []
    if isinstance(recs, list) and recs:
        lines.append("\nPriority Recommendations:")
        for r in recs[:6]:
            lines.append(f"  - {r}")
    return "\n".join(lines)
