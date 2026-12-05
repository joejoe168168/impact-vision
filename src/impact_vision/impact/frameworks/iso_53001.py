"""ISO/UNDP 53001:2026 & UNDP SDG Impact Standards readiness screen.

ISO/UNDP 53001:2026 (*Management systems for UN Sustainable Development Goals —
Requirements*, published 2026-09-28) is the first certifiable international
management system standard (MSS) for the SDGs, combining Clauses 4–10 of the
ISO Harmonized Structure (Plan–Do–Check–Act) with the four UNDP SDG Impact
Standards pillars (*Strategy*, *Management Approach*, *Transparency*,
*Governance*).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import yaml

from impact_vision.impact._paths import data_path
from impact_vision.impact.negation import asserted

PDCA_PHASES = ("Plan", "Do", "Check", "Act")
UNDP_PILLARS = ("strategy", "management_approach", "transparency", "governance")


@lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    doc: dict[str, Any] = yaml.safe_load(
        data_path("frameworks", "iso_53001.yaml").read_text(encoding="utf-8")
    )
    for clause in doc.get("clauses", []):
        clause["_cues"] = [re.compile(c, re.IGNORECASE) for c in clause.get("cues", [])]
    return doc


def _sentences(text: str) -> list[str]:
    return [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", text or "")
        if len(s.strip()) > 3
    ]


def list_iso_53001_clauses(pillar: str = "") -> list[dict[str, Any]]:
    cfg = _config()
    needle = pillar.strip().lower().replace(" ", "_")
    rows = []
    for c in cfg.get("clauses", []):
        if needle and c["undp_pillar"] != needle and c["pdca"].lower() != needle:
            continue
        rows.append(
            {
                "id": c["id"],
                "clause": c["clause"],
                "pdca": c["pdca"],
                "undp_pillar": c["undp_pillar"],
                "title": c["title"],
                "iris_refs": list(c.get("iris_refs") or []),
                "guidance": c.get("guidance", ""),
            }
        )
    return rows


def assess_iso_53001_readiness(
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assess organizational or fund readiness against ISO/UNDP 53001:2026."""
    cfg = _config()
    metrics = {str(k).upper(): v for k, v in (reported_metrics or {}).items() if v not in (None, "")}
    inputs = dict(structured_inputs or {})
    sentences = _sentences(f"{description}\n{document_text}")

    clause_rows: list[dict[str, Any]] = []
    for c in cfg.get("clauses", []):
        evidence: list[str] = []
        matched = 0
        for cue in c["_cues"]:
            hit_sent = ""
            for s in sentences:
                m = cue.search(s)
                if m and asserted(s, m.start(), m.end()):
                    hit_sent = s
                    break
            if hit_sent:
                matched += 1
                clipped = hit_sent if len(hit_sent) <= 180 else hit_sent[:177] + "…"
                if clipped not in evidence:
                    evidence.append(clipped)

        matched_iris = [ref for ref in (c.get("iris_refs") or []) if ref in metrics]
        if matched_iris:
            matched += 1
            evidence.append(f"IRIS+ reported: {', '.join(matched_iris)}")

        if inputs.get(c["id"]) is True:
            matched = max(matched, 2)
            evidence.append(f"Confirmed via structured input ({c['id']})")

        status = "conformant_signal" if matched >= 2 else "partial" if matched == 1 else "gap"
        score = 100.0 if status == "conformant_signal" else 50.0 if status == "partial" else 0.0
        clause_rows.append(
            {
                "id": c["id"],
                "clause": c["clause"],
                "pdca": c["pdca"],
                "undp_pillar": c["undp_pillar"],
                "title": c["title"],
                "status": status,
                "score_pct": score,
                "evidence": evidence[:3],
                "guidance": c.get("guidance", ""),
            }
        )

    undp_scores: dict[str, dict[str, Any]] = {}
    for p_key in UNDP_PILLARS:
        group = [r for r in clause_rows if r["undp_pillar"] == p_key]
        pct = round(sum(r["score_pct"] for r in group) / len(group), 1) if group else 0.0
        undp_scores[p_key] = {
            "label": p_key.replace("_", " ").title(),
            "description": (cfg.get("undp_pillars") or {}).get(p_key, ""),
            "score_pct": pct,
            "clauses": len(group),
        }

    pdca_scores: dict[str, float] = {}
    for phase in PDCA_PHASES:
        group = [r for r in clause_rows if r["pdca"] == phase]
        pdca_scores[phase] = round(sum(r["score_pct"] for r in group) / len(group), 1) if group else 0.0

    overall = round(sum(r["score_pct"] for r in clause_rows) / max(len(clause_rows), 1), 1)
    gaps = [r for r in clause_rows if r["status"] == "gap"]
    has_nonconformity_gaps = any(
        r["id"] in {"clause_6_planning", "clause_9_evaluation"} and r["status"] == "gap"
        for r in clause_rows
    )
    tier = (
        "audit_ready"
        if overall >= 80 and not gaps
        else "developing_system"
        if overall >= 55 and not has_nonconformity_gaps
        else "foundational"
        if overall >= 35
        else "early_stage"
    )
    recommendations = [f"{r['clause']} ({r['title']}): {r['guidance']}" for r in clause_rows if r["status"] != "conformant_signal"][:5]

    return {
        "standard": "ISO/UNDP 53001:2026 & UNDP SDG Impact Standards",
        "published_date": cfg.get("published_date", "2026-09-28"),
        "overall_readiness_pct": overall,
        "readiness_tier": tier,
        "clauses": clause_rows,
        "undp_pillars": undp_scores,
        "pdca_scores": pdca_scores,
        "gaps": [f"{r['clause']}: {r['title']}" for r in gaps],
        "recommendations": recommendations,
        "source_url": cfg.get("source_url", ""),
        "undp_source_url": cfg.get("undp_source_url", ""),
        "as_of": cfg.get("as_of", ""),
    }


def to_text(result: dict[str, Any]) -> str:
    mark = {"conformant_signal": "[OK]", "partial": "[PARTIAL]", "gap": "[GAP]"}
    lines = [
        f"{result['standard']} — Readiness {result['overall_readiness_pct']}% ({result['readiness_tier']})",
        "=" * 64,
        "",
        "UNDP SDG Impact Pillars:",
    ]
    for p in result["undp_pillars"].values():
        lines.append(f"  - {p['label']:<20} {p['score_pct']}%")
    lines.append("\nISO 53001 Clauses (Clauses 4–10, PDCA):")
    for c in result["clauses"]:
        lines.append(f"  {mark[c['status']]} {c['clause']} [{c['pdca']}] {c['title']}")
        for ev in c["evidence"][:1]:
            lines.append(f"      Evidence: {ev}")
    if result["recommendations"]:
        lines.append("\nPriority Next Steps:")
        for rec in result["recommendations"]:
            lines.append(f"  - {rec}")
    lines.append(f"\nSource: {result['source_url']} (published {result['published_date']})")
    return "\n".join(lines)


__all__ = ["PDCA_PHASES", "UNDP_PILLARS", "assess_iso_53001_readiness", "list_iso_53001_clauses", "to_text"]
