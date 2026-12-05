"""ICMA Harmonised Framework for Impact Reporting (2025/2026) & GSS+ / SLB Principles.

Evaluates Use-of-Proceeds debt/fund structures (Green, Social, Sustainability,
and Green Enabling Projects) against the 4 ICMA Principles + Harmonised Impact
Reporting rules (pro-rata attribution, ex-ante vs ex-post clarity, core sector
KPIs) and Sustainability-Linked Bond/Loan (SLBP / SLLP) 5-component integrity.
"""

from __future__ import annotations

import re
from typing import Any

from impact_vision.impact.knowledge import load_knowledge
from impact_vision.impact.negation import asserted


def _cfg() -> dict[str, Any]:
    return dict(load_knowledge("frameworks/icma_impact.yaml"))


def list_icma_criteria() -> dict[str, Any]:
    cfg = _cfg()
    return {
        "standard": cfg["standard"],
        "version": cfg["version"],
        "as_of": cfg["as_of"],
        "use_of_proceeds_pillars": [{"id": r["id"], "title": r["title"]} for r in cfg["use_of_proceeds_pillars"]],
        "harmonised_impact_rules": [{"id": r["id"], "title": r["title"]} for r in cfg["harmonised_impact_rules"]],
        "sustainability_linked_components": [
            {"id": r["id"], "title": r["title"]} for r in cfg["sustainability_linked_components"]
        ],
    }


def _sentences(text: str) -> list[str]:
    return [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", text)
        if len(s.strip()) > 3
    ]


def _match_rows(sentences: list[str], rows: list[dict[str, Any]], inputs: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        ev: list[str] = []
        for pat in row.get("cues", []):
            rx = re.compile(pat, re.IGNORECASE)
            for s in sentences:
                m = rx.search(s)
                if m and asserted(s, m.start(), m.end()):
                    ev.append(s if len(s) <= 170 else s[:167] + "…")
                    break
        if bool(inputs.get(row["id"])):
            ev.append(f"Structured input: {row['id']}=True")
        out.append({"id": row["id"], "title": row["title"], "met": bool(ev), "evidence": ev})
    return out


def assess_icma_impact(
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, str] | None = None,
    instrument_mode: str = "auto",
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assess alignment with ICMA Use-of-Proceeds, Harmonised Impact Reporting, and SLBP/SLLP."""
    cfg = _cfg()
    inputs = dict(structured_inputs or {})
    metrics = dict(reported_metrics or {})
    combined = f"{description}\n{document_text}".strip()
    sents = _sentences(combined)

    uop = _match_rows(sents, cfg["use_of_proceeds_pillars"], inputs)
    hir = _match_rows(sents, cfg["harmonised_impact_rules"], inputs)
    sl = _match_rows(sents, cfg["sustainability_linked_components"], inputs)

    if metrics:
        for r in hir:
            if r["id"] == "hir_core_sector_kpis" and not r["met"]:
                r["met"] = True
                r["evidence"].append(f"{len(metrics)} IRIS+/sector quantitative metric(s) supplied")

    mode = str(inputs.get("instrument_mode") or instrument_mode or "auto").lower()
    if mode == "auto":
        sl_hits = sum(1 for r in sl if r["met"])
        uop_hits = sum(1 for r in uop if r["met"])
        if sl_hits > uop_hits and any(
            k in combined.lower() for k in ("sustainability-linked", "slb", "sll", "coupon step", "margin ratchet", "spt")
        ):
            mode = "sustainability_linked"
        else:
            mode = "use_of_proceeds"

    uop_pct = round(100.0 * sum(1 for r in uop if r["met"]) / len(uop), 1)
    hir_pct = round(100.0 * sum(1 for r in hir if r["met"]) / len(hir), 1)
    sl_pct = round(100.0 * sum(1 for r in sl if r["met"]) / len(sl), 1)

    overall_pct = sl_pct if mode == "sustainability_linked" else round(0.55 * uop_pct + 0.45 * hir_pct, 1)

    gaps: list[str] = []
    if mode == "sustainability_linked":
        for r in sl:
            if not r["met"]:
                gaps.append(f"SLBP/SLLP gap: {r['title']}")
    else:
        for r in [*uop, *hir[:3]]:
            if not r["met"]:
                gaps.append(f"ICMA GSS+ / Harmonised Reporting gap: {r['title']}")
        if "green enabling" in combined.lower() and not hir[3]["met"]:
            gaps.append(f"Green Enabling safeguard gap: {hir[3]['title']}")

    return {
        "standard": cfg["standard"],
        "version": cfg["version"],
        "as_of": cfg["as_of"],
        "instrument_mode": mode,
        "overall_readiness_pct": overall_pct,
        "use_of_proceeds_pct": uop_pct,
        "harmonised_reporting_pct": hir_pct,
        "sustainability_linked_pct": sl_pct,
        "use_of_proceeds_pillars": uop,
        "harmonised_impact_rules": hir,
        "sustainability_linked_components": sl,
        "gaps": gaps,
    }


def to_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['standard']} ({result['version']})",
        "=" * 64,
        f"Detected Structure: {result['instrument_mode'].replace('_', ' ').title()} · "
        f"Overall Readiness: {result['overall_readiness_pct']}%",
        f"  Use-of-Proceeds Pillars: {result['use_of_proceeds_pct']}% | "
        f"Harmonised Impact Reporting: {result['harmonised_reporting_pct']}% | "
        f"SLBP/SLLP: {result['sustainability_linked_pct']}%",
        "",
    ]
    if result["instrument_mode"] == "sustainability_linked":
        lines.append("Sustainability-Linked Bond / Loan Components (SLBP / SLLP):")
        for r in result["sustainability_linked_components"]:
            lines.append(f"  {'[OK] ' if r['met'] else '[GAP]'} {r['title']}")
    else:
        lines.append("ICMA GSS+ Use-of-Proceeds Pillars:")
        for r in result["use_of_proceeds_pillars"]:
            lines.append(f"  {'[OK] ' if r['met'] else '[GAP]'} {r['title']}")
        lines.append("\nICMA Harmonised Framework for Impact Reporting:")
        for r in result["harmonised_impact_rules"]:
            lines.append(f"  {'[OK] ' if r['met'] else '[GAP]'} {r['title']}")
    if result["gaps"]:
        lines.append("\nPriority Gaps:")
        for g in result["gaps"][:6]:
            lines.append(f"  - {g}")
    return "\n".join(lines)


__all__ = ["assess_icma_impact", "list_icma_criteria", "to_text"]
