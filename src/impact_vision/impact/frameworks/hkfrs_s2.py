"""HKFRS S2 Climate-related Disclosures gap tool (bilingual EN / Traditional Chinese).

Reads a sustainability, climate, or annual report (English or Traditional
Chinese) and checks it against the HKFRS S2 requirements in
``data/regulatory/hkfrs_s2.yaml`` (HKICPA, effective 2025-08-01; word-for-word
aligned with IFRS S2). Mirrors :mod:`impact_vision.impact.frameworks.hkfrs_s1`.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import yaml

from impact_vision.impact._paths import data_path
from impact_vision.impact.negation import asserted

PILLARS = ("governance", "strategy", "risk_management", "metrics_targets", "general")
PILLAR_ZH = {
    "governance": "管治",
    "strategy": "策略",
    "risk_management": "風險管理",
    "metrics_targets": "指標及目標",
    "general": "一般規定",
}


@lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    doc: dict[str, Any] = yaml.safe_load(
        data_path("regulatory", "hkfrs_s2.yaml").read_text(encoding="utf-8")
    )
    for req in doc["requirements"]:
        req["_cues"] = [re.compile(c, re.IGNORECASE) for c in req["cues"]]
    return doc


def _sentences(text: str) -> list[str]:
    return [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", text or "")
        if len(s.strip()) > 3
    ]


def hkfrs_s2_gap(text: str, *, lang: str = "en") -> dict[str, Any]:
    """Requirement-by-requirement HKFRS S2 climate gap list for one report."""
    cfg = _config()
    sentences = _sentences(text)
    rows = []
    for req in cfg["requirements"]:
        hits: list[str] = []
        matched = 0
        for cue in req["_cues"]:
            found = ""
            for s in sentences:
                m = cue.search(s)
                if m and asserted(s, m.start(), m.end()):
                    found = s
                    break
            if found:
                matched += 1
                clipped = found if len(found) <= 200 else found[:197] + "…"
                if clipped not in hits:
                    hits.append(clipped)
        status = "addressed" if matched >= 2 else "partly" if matched == 1 else "gap"
        if req["id"] == "s2_compliance_statement":
            status = "stated" if matched else "not stated"
        rows.append(
            {
                "id": req["id"],
                "pillar": req["pillar"],
                "ref": req["ref"],
                "title": req["zh"] if lang.startswith("zh") else req["title"],
                "status": status,
                "evidence": hits[:2],
            }
        )
    scored = [r for r in rows if r["id"] != "s2_compliance_statement"]
    by_pillar = {}
    for pillar in PILLARS:
        group = [r for r in scored if r["pillar"] == pillar]
        if group:
            pts = sum(
                1.0 if r["status"] == "addressed" else 0.5 if r["status"] == "partly" else 0.0
                for r in group
            )
            by_pillar[pillar] = {
                "label": PILLAR_ZH[pillar] if lang.startswith("zh") else pillar.replace("_", " "),
                "coverage_pct": round(100 * pts / len(group)),
                "requirements": len(group),
            }
    gaps = [r for r in scored if r["status"] == "gap"]
    stated = next(r for r in rows if r["id"] == "s2_compliance_statement")["status"] == "stated"
    warnings = []
    if stated and gaps:
        warnings.append(
            "The report states compliance with HKFRS S2 while some climate requirements look unaddressed; "
            "HKFRS S1 ¶72 permits an unreserved statement only when every requirement is met."
        )
    return {
        "standard": "HKFRS S2 (= IFRS S2, effective 2025-08-01)",
        "requirements": rows,
        "pillars": by_pillar,
        "coverage_pct": round(
            100
            * sum(
                1.0 if r["status"] == "addressed" else 0.5 if r["status"] == "partly" else 0.0
                for r in scored
            )
            / len(scored)
        ),
        "gaps": [r["title"] for r in gaps],
        "warnings": warnings,
        "hkex_note": cfg.get("hkex_note", ""),
        "status": cfg.get("status", ""),
        "source_url": cfg.get("source_url", ""),
    }


def to_text(result: dict[str, Any]) -> str:
    mark = {"addressed": "✓", "partly": "~", "gap": "✗", "stated": "✓", "not stated": "–"}
    lines = [f"{result['standard']} · coverage {result['coverage_pct']}%", ""]
    for r in result["requirements"]:
        lines.append(f"{mark[r['status']]} {r['ref']:<20} {r['title']}")
        for q in r["evidence"][:1]:
            lines.append(f"      “{q}”")
    lines += ["", *[f"! {w}" for w in result["warnings"]], result["hkex_note"]]
    return "\n".join(lines).rstrip() + "\n"


__all__ = ["hkfrs_s2_gap", "to_text"]
