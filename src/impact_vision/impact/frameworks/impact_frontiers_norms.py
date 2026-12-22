"""Impact Frontiers — Impact Performance Reporting Norms (IPRN) screen.

Five local groups collect possible disclosures. The separate V1 reference
outline describes the official content sections, not the scoring denominator.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import yaml

from impact_vision.impact._paths import data_path
from impact_vision.impact.negation import asserted


@lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    doc: dict[str, Any] = yaml.safe_load(
        data_path("frameworks", "impact_frontiers_norms.yaml").read_text(encoding="utf-8")
    )
    for pillar in doc.get("pillars", []):
        for req in pillar.get("requirements", []):
            req["_cues"] = [re.compile(c, re.IGNORECASE) for c in req.get("cues", [])]
    return doc


def _sentences(text: str) -> list[str]:
    return [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", text or "")
        if len(s.strip()) > 3
    ]


def _reference(cfg: dict[str, Any]) -> dict[str, Any]:
    return {
        "standard": "Impact Frontiers — Impact Performance Reporting Norms (IPRN)",
        "assessment_basis": "local_screen",
        "version": cfg["version"],
        "published_date": cfg["published_date"],
        "source_url": cfg["source_url"],
        "sections_url": cfg["sections_url"],
        "consultation_url": cfg["consultation_url"],
        "scope_note": cfg["scope_note"],
        "reference_sections": [dict(row) for row in cfg["reference_sections"]],
    }


def reference_outline(meta: dict[str, Any]) -> str:
    sections = meta.get("reference_sections") or _config()["reference_sections"]
    return "V1 reference: " + "; ".join(
        f"{row['number']}. {row['title']}" + (" (optional)" if row.get("optional") else "")
        for row in sections
    )


def list_iprn_requirements() -> dict[str, Any]:
    cfg = _config()
    return {
        **_reference(cfg),
        "pillars": [
            {
                "id": p["id"],
                "title": p["title"],
                "requirements": [{"id": r["id"], "title": r["title"]} for r in p.get("requirements", [])],
            }
            for p in cfg.get("pillars", [])
        ],
    }


def assess_iprn_alignment(
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Count local disclosure cues and confirmations, not IPRN conformance."""
    cfg = _config()
    inputs = dict(structured_inputs or {})
    metrics = {str(k).upper(): v for k, v in (reported_metrics or {}).items() if v not in (None, "")}
    combined = f"{description}\n{document_text}".strip()
    sentences = _sentences(combined)

    pillar_results: list[dict[str, Any]] = []
    total_reqs = 0
    addressed_reqs = 0
    all_gaps: list[str] = []

    for pillar in cfg.get("pillars", []):
        req_rows: list[dict[str, Any]] = []
        for req in pillar.get("requirements", []):
            total_reqs += 1
            rid = req["id"]
            ev: list[str] = []
            for cue in req["_cues"]:
                for s in sentences:
                    m = cue.search(s)
                    if not m:
                        continue
                    # A local hit may mean no aggregation or no review. It does not verify assurance.
                    allow_negated = rid in {"iprn_3_3", "iprn_5_3"}
                    if allow_negated or asserted(s, m.start(), m.end()):
                        ev.append(s if len(s) <= 170 else s[:167] + "…")
                        break
            if rid == "iprn_1_3" and metrics:
                ev.append(f"{len(metrics)} IRIS+ metric(s) supplied")
            if inputs.get(rid) is True:
                ev.append(f"Confirmed ({rid})")

            addressed = bool(ev)
            if addressed:
                addressed_reqs += 1
            else:
                all_gaps.append(f"{rid.upper()}: {req['title']}")
            req_rows.append(
                {
                    "id": rid,
                    "title": req["title"],
                    "addressed": addressed,
                    "evidence": ev[:2],
                }
            )
        p_cov = round(100.0 * sum(1 for r in req_rows if r["addressed"]) / max(len(req_rows), 1), 1)
        pillar_results.append(
            {
                "id": pillar["id"],
                "title": pillar["title"],
                "coverage_pct": p_cov,
                "addressed": sum(1 for r in req_rows if r["addressed"]),
                "total": len(req_rows),
                "requirements": req_rows,
            }
        )

    overall_pct = round(100.0 * addressed_reqs / max(total_reqs, 1), 1)
    return {
        **_reference(cfg),
        "coverage_pct": overall_pct,
        "addressed_requirements": addressed_reqs,
        "total_requirements": total_reqs,
        "pillars": pillar_results,
        "gaps": all_gaps,
        "as_of": cfg.get("as_of", ""),
    }


def to_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['standard']}",
        "=" * 64,
        f"Local checklist coverage: {result['coverage_pct']}% "
        f"({result['addressed_requirements']}/{result['total_requirements']} checks)",
        result.get("scope_note") or _config()["scope_note"],
        reference_outline(result),
        "",
    ]
    for p in result["pillars"]:
        lines.append(f"  {p['title']} — {p['coverage_pct']}% ({p['addressed']}/{p['total']})")
        for r in p["requirements"]:
            icon = "[HIT]" if r["addressed"] else "[GAP]"
            lines.append(f"    {icon} {r['id']}: {r['title']}")
    lines.append(f"\nSource: {result['source_url']}")
    lines.append(f"V1 sections: {result.get('sections_url') or _config()['sections_url']}")
    return "\n".join(lines)


__all__ = ["assess_iprn_alignment", "list_iprn_requirements", "reference_outline", "to_text"]
