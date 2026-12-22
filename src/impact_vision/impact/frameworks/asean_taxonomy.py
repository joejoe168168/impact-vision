"""ASEAN Taxonomy for Sustainable Finance Version 3 & MAS Singapore-Asia Taxonomy (SAT).

Screens economic activities across the **Green / Amber (Transition) / Red**
traffic-light system, evaluates the 3 ASEAN v3 Essential Criteria (DNSH,
Remedial Measures to Transition, and Social/Human-Rights Safeguards), and checks
**MAS TRACTION Transition Credits** integrity for managed early coal phase-out
transactions.
"""

from __future__ import annotations

import re
from typing import Any

from impact_vision.impact.knowledge import load_knowledge
from impact_vision.impact.negation import asserted


def _cfg() -> dict[str, Any]:
    return dict(load_knowledge("frameworks/asean_taxonomy.yaml"))


def list_asean_taxonomy_activities() -> dict[str, Any]:
    cfg = _cfg()
    return {
        "standard": cfg["standard"],
        "version": cfg["version"],
        "version_note": cfg.get("version_note", ""),
        "newer_reference_url": cfg.get("newer_reference_url", ""),
        "as_of": cfg["as_of"],
        "environmental_objectives": cfg["environmental_objectives"],
        "essential_criteria": [{"id": c["id"], "title": c["title"]} for c in cfg["essential_criteria"]],
        "activities": cfg["activities"],
        "traction_pillars": [{"id": p["id"], "title": p["title"]} for p in cfg["traction_transition_credits"]],
    }


def _sentences(text: str) -> list[str]:
    return [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", text)
        if len(s.strip()) > 3
    ]


def _find_evidence(sentences: list[str], patterns: list[str]) -> list[str]:
    hits: list[str] = []
    for pat in patterns:
        rx = re.compile(pat, re.IGNORECASE)
        for s in sentences:
            m = rx.search(s)
            if m and asserted(s, m.start(), m.end()):
                snippet = s if len(s) <= 170 else s[:167] + "…"
                if snippet not in hits:
                    hits.append(snippet)
                break
    return hits


def assess_asean_taxonomy(
    *,
    description: str = "",
    document_text: str = "",
    sector: str = "",
    reported_metrics: dict[str, str] | None = None,
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assess alignment with ASEAN Taxonomy v3 / Singapore-Asia Taxonomy + TRACTION credits."""
    cfg = _cfg()
    inputs = dict(structured_inputs or {})
    metrics = dict(reported_metrics or {})
    combined = f"{sector}\n{description}\n{document_text}".strip()
    sents = _sentences(combined)

    # 1. Red / ineligible check
    red_flags: list[dict[str, Any]] = []
    for rule in cfg.get("red_ineligible_triggers", []):
        ev = _find_evidence(sents, rule.get("cues", []))
        if ev:
            red_flags.append({"id": rule["id"], "title": rule["title"], "evidence": ev})

    # 2. Essential criteria (DNSH, RMT, Social)
    essential_rows: list[dict[str, Any]] = []
    for crit in cfg.get("essential_criteria", []):
        ev = _find_evidence(sents, crit.get("cues", []))
        if bool(inputs.get(f"{crit['id']}_pass")):
            ev.append(f"Structured input: {crit['id']}_pass=True")
        essential_rows.append(
            {
                "id": crit["id"],
                "title": crit["title"],
                "met": bool(ev),
                "evidence": ev,
            }
        )
    essential_met = sum(1 for r in essential_rows if r["met"])

    # 3. Candidate activities
    matched_activities: list[dict[str, Any]] = []
    explicit_activities = inputs.get("activities") or []
    if isinstance(explicit_activities, list) and explicit_activities:
        by_id = {a["activity_id"]: a for a in cfg.get("activities", [])}
        for item in explicit_activities:
            if not isinstance(item, dict):
                continue
            aid = str(item.get("activity_id") or "")
            spec = by_id.get(aid, {})
            tier = str(item.get("tier") or spec.get("default_tier") or "amber").lower()
            if red_flags:
                tier = "red"
            matched_activities.append(
                {
                    "activity_id": aid or "custom_activity",
                    "title": str(item.get("title") or spec.get("title") or aid or "Activity"),
                    "sector": str(item.get("sector") or spec.get("sector") or sector),
                    "tier": tier,
                    "revenue_share_pct": float(item.get("revenue_share_pct") or 0.0),
                    "capex_share_pct": float(item.get("capex_share_pct") or 0.0),
                    "threshold_note": spec.get("threshold_note", ""),
                }
            )
    else:
        for act in cfg.get("activities", []):
            ev = _find_evidence(sents, act.get("cues", []))
            if ev:
                tier = "red" if red_flags else act["default_tier"]
                if tier == "green" and essential_met < 2:
                    # Without DNSH + Social safeguards evidenced, classify conservatively as Amber candidate
                    tier = "amber"
                matched_activities.append(
                    {
                        "activity_id": act["activity_id"],
                        "title": act["title"],
                        "sector": act["sector"],
                        "tier": tier,
                        "evidence": ev,
                        "threshold_note": act["threshold_note"],
                    }
                )

    # 4. MAS TRACTION Transition Credits check (triggered for coal phase-out or transition-credit deals)
    involves_coal_or_tc = any(
        a["activity_id"] == "coal_early_phaseout" for a in matched_activities
    ) or bool(_find_evidence(sents, ["transition credit", "traction", "coal phase-out", "early retirement"]))

    traction_rows: list[dict[str, Any]] = []
    for pillar in cfg.get("traction_transition_credits", []):
        ev = _find_evidence(sents, pillar.get("cues", []))
        if bool(inputs.get(pillar["id"])):
            ev.append(f"Structured input: {pillar['id']}=True")
        traction_rows.append(
            {
                "id": pillar["id"],
                "title": pillar["title"],
                "met": bool(ev),
                "evidence": ev,
            }
        )
    traction_met = sum(1 for r in traction_rows if r["met"])
    traction_pct = round(100.0 * traction_met / max(1, len(traction_rows)), 1)

    if red_flags:
        traffic_light = "RED"
    elif any(a["tier"] == "green" for a in matched_activities) and essential_met == len(essential_rows):
        traffic_light = "GREEN"
    elif matched_activities:
        traffic_light = "AMBER"
    else:
        traffic_light = "UNCLASSIFIED"

    gaps: list[str] = []
    for r in red_flags:
        gaps.append(f"RED trigger: {r['title']}")
    for r in essential_rows:
        if not r["met"]:
            gaps.append(f"Missing Essential Criterion: {r['title']}")
    if involves_coal_or_tc:
        for r in traction_rows:
            if not r["met"]:
                gaps.append(f"TRACTION Transition Credit gap: {r['title']}")
    if not metrics and not any(k in combined.lower() for k in ("gco2", "tco2", "kwh", "mwh")):
        gaps.append("Quantify lifecycle GHG intensity (gCO2e/kWh or tCO2e) for Technical Screening Criteria verification.")

    return {
        "standard": cfg["standard"],
        "version": cfg["version"],
        "version_note": cfg.get("version_note", ""),
        "newer_reference_url": cfg.get("newer_reference_url", ""),
        "as_of": cfg["as_of"],
        "traffic_light": traffic_light,
        "matched_activities": matched_activities,
        "essential_criteria": essential_rows,
        "essential_criteria_met": essential_met,
        "essential_criteria_total": len(essential_rows),
        "red_ineligible_flags": red_flags,
        "transition_credits_applicable": involves_coal_or_tc,
        "transition_credits_integrity_pct": traction_pct if involves_coal_or_tc else None,
        "transition_credits_pillars": traction_rows if involves_coal_or_tc else [],
        "gaps": gaps,
    }


def to_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['standard']} (v{result['version']})",
        str(result.get("version_note", "")),
        "=" * 64,
        f"Traffic-Light Classification: {result['traffic_light']}",
        f"Essential Criteria (DNSH / RMT / Social): {result['essential_criteria_met']}/{result['essential_criteria_total']} met",
        "",
    ]
    if result["matched_activities"]:
        lines.append("Matched Taxonomy Activities:")
        for act in result["matched_activities"]:
            lines.append(f"  [{act['tier'].upper()}] {act['title']} ({act['sector']})")
            if act.get("threshold_note"):
                lines.append(f"          TSC: {act['threshold_note']}")
    else:
        lines.append("Matched Taxonomy Activities: none detected in text")

    lines.append("\nEssential Criteria:")
    for c in result["essential_criteria"]:
        lines.append(f"  {'[OK] ' if c['met'] else '[GAP]'} {c['title']}")

    if result.get("transition_credits_applicable"):
        lines.append(
            f"\nMAS TRACTION Transition Credits Integrity: {result['transition_credits_integrity_pct']}%"
        )
        for p in result["transition_credits_pillars"]:
            lines.append(f"  {'[OK] ' if p['met'] else '[GAP]'} {p['title']}")

    if result["gaps"]:
        lines.append("\nKey Gaps & Next Steps:")
        for g in result["gaps"][:8]:
            lines.append(f"  - {g}")
    return "\n".join(lines)


__all__ = ["assess_asean_taxonomy", "list_asean_taxonomy_activities", "to_text"]
