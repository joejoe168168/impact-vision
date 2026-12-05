"""Impact Frontiers — Impact Performance Reporting Norms (IPRN) screen.

Checks a fund or GP-to-LP impact report against the five pillars of the Impact
Performance Reporting Norms for Investing for Positive Impact in Private Markets.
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


def list_iprn_requirements() -> dict[str, Any]:
    cfg = _config()
    return {
        "standard": "Impact Frontiers — Impact Performance Reporting Norms (IPRN)",
        "version": cfg.get("version", "1.0"),
        "pillars": [
            {
                "id": p["id"],
                "title": p["title"],
                "requirements": [{"id": r["id"], "title": r["title"]} for r in p.get("requirements", [])],
            }
            for p in cfg.get("pillars", [])
        ],
        "source_url": cfg.get("source_url", ""),
    }


def assess_iprn_alignment(
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assess GP/LP impact report alignment with the 5 IPRN pillars."""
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
                    # IPRN 5.3 explicitly permits stating that the report is "not independently verified"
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
        "standard": "Impact Frontiers — Impact Performance Reporting Norms (IPRN)",
        "coverage_pct": overall_pct,
        "addressed_requirements": addressed_reqs,
        "total_requirements": total_reqs,
        "pillars": pillar_results,
        "gaps": all_gaps,
        "source_url": cfg.get("source_url", ""),
        "as_of": cfg.get("as_of", ""),
    }


def to_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['standard']}",
        "=" * 64,
        f"Overall coverage: {result['coverage_pct']}% ({result['addressed_requirements']}/{result['total_requirements']} requirements)",
        "",
    ]
    for p in result["pillars"]:
        lines.append(f"  {p['title']} — {p['coverage_pct']}% ({p['addressed']}/{p['total']})")
        for r in p["requirements"]:
            icon = "[OK] " if r["addressed"] else "[GAP]"
            lines.append(f"    {icon} {r['id']}: {r['title']}")
    lines.append(f"\nSource: {result['source_url']}")
    return "\n".join(lines)


__all__ = ["assess_iprn_alignment", "list_iprn_requirements", "to_text"]
