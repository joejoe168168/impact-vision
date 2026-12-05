"""Unified Hong Kong Sustainability Pack (HKEX Appendix C2 + HKFRS S1 + HKFRS S2 + HK Taxonomy).

Runs Hong Kong's four linked sustainability regimes in one pass so listed
issuers, PAEs preparing for the 2028 HKFRS mandate, and HK-domiciled funds see
consolidated coverage, deduplicated priority gaps, taxonomy eligibility
candidates, and HKSSA 5000 assurance guidance.
"""

from __future__ import annotations

from typing import Any

from impact_vision.impact.assurance import recommended_assurance_standard
from impact_vision.impact.frameworks.hk_taxonomy import screen_hk_taxonomy
from impact_vision.impact.frameworks.hkex_esg import ISSUERS, hkex_esg_gap
from impact_vision.impact.frameworks.hkfrs_s1 import hkfrs_s1_gap
from impact_vision.impact.frameworks.hkfrs_s2 import hkfrs_s2_gap


def assess_hk_pack(
    text: str,
    *,
    company_name: str = "Issuer",
    issuer: str = "main_board",
    lang: str = "en",
    activities: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run HKEX Appendix C2, HKFRS S1, HKFRS S2, and HKMA Taxonomy together."""
    issuer_key = issuer if issuer in ISSUERS else "main_board"
    hkex = hkex_esg_gap(text, lang=lang, issuer=issuer_key)
    s1 = hkfrs_s1_gap(text, lang=lang)
    s2 = hkfrs_s2_gap(text, lang=lang)
    tax = screen_hk_taxonomy(company_name, text=text, activities=activities)
    assurance_std = recommended_assurance_standard(jurisdiction="HK")

    hkex_pct = float(hkex["coverage_pct"])
    composite = round((hkex_pct + float(s1["coverage_pct"]) + float(s2["coverage_pct"])) / 3.0, 1)

    priority_gaps: list[str] = []
    for g in [*(hkex.get("mandatory_gaps") or []), *(s1.get("gaps") or [])[:4], *(s2.get("gaps") or [])[:4]]:
        label = g["title"] if isinstance(g, dict) else str(g)
        if label not in priority_gaps:
            priority_gaps.append(label)

    warnings = [*(hkex.get("warnings") or []), *(s1.get("warnings") or []), *(s2.get("warnings") or [])]

    return {
        "pack": "Hong Kong Unified Sustainability Pack (HKEX C2 + HKFRS S1/S2 + HK Taxonomy)",
        "company_name": company_name,
        "issuer": issuer_key,
        "lang": lang,
        "composite_disclosure_pct": composite,
        "assurance_standard": assurance_std,
        "hkex_esg": {
            "coverage_pct": hkex_pct,
            "parts": hkex["parts"],
            "mandatory_gaps": hkex.get("mandatory_gaps", []),
        },
        "hkfrs_s1": {
            "coverage_pct": s1["coverage_pct"],
            "pillars": s1["pillars"],
            "gaps": s1["gaps"],
        },
        "hkfrs_s2": {
            "coverage_pct": s2["coverage_pct"],
            "pillars": s2["pillars"],
            "gaps": s2["gaps"],
        },
        "hk_taxonomy": tax.model_dump(mode="json"),
        "priority_gaps": priority_gaps[:12],
        "warnings": warnings,
    }


def to_text(result: dict[str, Any]) -> str:
    parts = result["hkex_esg"]["parts"]
    part_b = parts.get("B", {}).get("coverage_pct", 0)
    part_c = parts.get("C", {}).get("coverage_pct", 0)
    part_d = parts.get("D", {}).get("coverage_pct", 0)
    cands = result["hk_taxonomy"].get("candidates") or []
    lines = [
        f"{result['pack']} — {result['company_name']} (issuer={result['issuer']})",
        "=" * 70,
        f"Composite disclosure coverage: {result['composite_disclosure_pct']}% · Assurance standard: {result['assurance_standard']}",
        "",
        f"  1. HKEX Appendix C2 : {result['hkex_esg']['coverage_pct']}% "
        f"(Part B {part_b}% · Part C {part_c}% · Part D {part_d}%)",
        f"  2. HKFRS S1 (Gen.)  : {result['hkfrs_s1']['coverage_pct']}% ({len(result['hkfrs_s1']['gaps'])} gaps)",
        f"  3. HKFRS S2 (Clim.) : {result['hkfrs_s2']['coverage_pct']}% ({len(result['hkfrs_s2']['gaps'])} gaps)",
        f"  4. HKMA Taxonomy    : {len(cands)} eligibility candidate(s)"
        + (f" ({', '.join(c['activity_id'] for c in cands[:5])})" if cands else ""),
    ]
    if result["warnings"]:
        lines.append("\nWarnings:")
        for w in result["warnings"]:
            lines.append(f"  ! {w}")
    if result["priority_gaps"]:
        lines.append("\nConsolidated Priority Gaps:")
        for g in result["priority_gaps"][:10]:
            lines.append(f"  - {g}")
    return "\n".join(lines)


__all__ = ["assess_hk_pack", "to_text"]
