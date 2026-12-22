"""B Lab Standards V2 (current edition V2.3) screen for B Corp Certification.

Models the structural transition from B Lab's legacy 80-point flexible BIA
score to non-compensatory pass/fail minimums across Foundation Requirements
plus all seven Mandatory Impact Topics, scaled by company size tier.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import yaml

from impact_vision.impact._paths import data_path
from impact_vision.impact.exclusions import screen_exclusions
from impact_vision.impact.negation import asserted

SIZE_TIERS = ("micro", "small", "medium", "large", "x_large", "xx_large")
# Tier names used before the B Lab table was adopted. "micro_small" stays the default when no
# size is given; "enterprise" meant 1,000+ workers, so it maps to the first tier above Large.
LEGACY_TIERS = {"micro_small": "Micro / Small (size not specified further)", "enterprise": "x_large"}
_LARGE_AND_ABOVE = frozenset({"large", "x_large", "xx_large"})


@lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    doc: dict[str, Any] = yaml.safe_load(
        data_path("frameworks", "b_corp_v2.yaml").read_text(encoding="utf-8")
    )
    for fnd in doc.get("foundation_requirements", []):
        fnd["_cues"] = [re.compile(c, re.IGNORECASE) for c in fnd.get("cues", [])]
    for topic in doc.get("topics", []):
        topic["_cues"] = [re.compile(c, re.IGNORECASE) for c in topic.get("cues", [])]
    return doc


def _sentences(text: str) -> list[str]:
    return [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", text or "")
        if len(s.strip()) > 3
    ]


def size_tier_for(*, workers: int | None = None, revenue_usd: float | None = None) -> str:
    """B Lab size tier: the lower of the workers tier and the revenue tier."""
    limits = _config()["size_thresholds"]
    found = []
    for key, value in (("workers", workers), ("revenue_usd", revenue_usd)):
        if value is None:
            continue
        if value < 0 or (key == "workers" and value == 0):
            raise ValueError("B Lab sizes companies without workers separately; not modelled here")
        found.append(next((i for i, t in enumerate(SIZE_TIERS[:-1]) if value < limits[key][t]), len(SIZE_TIERS) - 1))
    if not found:
        raise ValueError("Give workers, revenue_usd or both")
    return SIZE_TIERS[min(found)]


def _normalise_tier(size_tier: str) -> str:
    tier = re.sub(r"[\s-]+", "_", (size_tier or "").strip().lower())
    if tier == "enterprise":
        return LEGACY_TIERS["enterprise"]
    return tier if tier in SIZE_TIERS else "micro_small"


def list_b_corp_v2_topics() -> dict[str, Any]:
    cfg = _config()
    return {
        "standard": "B Lab Standards V2 (New B Corp Certification Standards)",
        "version": cfg["version"],
        "size_tiers": dict(cfg.get("size_tiers") or {}),
        "foundation_requirements": [
            {"id": f["id"], "title": f["title"]} for f in cfg.get("foundation_requirements", [])
        ],
        "topics": [
            {
                "id": t["id"],
                "code": t["code"],
                "title": t["title"],
                "summary": t["summary"],
                "iris_refs": list(t.get("iris_refs") or []),
            }
            for t in cfg.get("topics", [])
        ],
        "source_url": cfg.get("source_url", ""),
    }


def assess_b_corp_v2(
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    size_tier: str = "micro_small",
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Screen a company against Foundation Requirements and all 7 Impact Topics."""
    cfg = _config()
    tier = _normalise_tier(size_tier)
    inputs = dict(structured_inputs or {})
    metrics = {str(k).upper(): v for k, v in (reported_metrics or {}).items() if v not in (None, "")}
    combined = f"{description}\n{document_text}".strip()
    sentences = _sentences(combined)

    excl = screen_exclusions(combined, severities=("mandatory", "common"))
    prohibited_hits = [h["label"] for h in excl.get("hits", []) if h.get("kind") == "involvement"]

    foundation_rows: list[dict[str, Any]] = []
    for fnd in cfg.get("foundation_requirements", []):
        fid = fnd["id"]
        ev: list[str] = []
        for cue in fnd["_cues"]:
            for s in sentences:
                m = cue.search(s)
                if m and asserted(s, m.start(), m.end()):
                    ev.append(s if len(s) <= 160 else s[:157] + "…")
                    break
        if inputs.get(fid) is True:
            ev.append(f"Confirmed ({fid})")
        if fid == "fnd_eligibility":
            met = not prohibited_hits and (bool(ev) or bool(combined))
            if prohibited_hits:
                ev = [f"Prohibited/restricted involvement flagged: {', '.join(prohibited_hits)}"]
        else:
            met = bool(ev)
        foundation_rows.append({"id": fid, "title": fnd["title"], "met": met, "evidence": ev[:2]})

    min_cues = 2 if tier in _LARGE_AND_ABOVE else 1
    topic_rows: list[dict[str, Any]] = []
    for topic in cfg.get("topics", []):
        tid = topic["id"]
        ev = []
        cue_hits = 0
        for cue in topic["_cues"]:
            for s in sentences:
                m = cue.search(s)
                if m and (tid == "human_rights" or asserted(s, m.start(), m.end())):
                    cue_hits += 1
                    clipped = s if len(s) <= 170 else s[:167] + "…"
                    if clipped not in ev:
                        ev.append(clipped)
                    break
        iris_hits = [ref for ref in (topic.get("iris_refs") or []) if ref in metrics]
        if iris_hits:
            cue_hits += 1
            ev.append(f"IRIS+ metrics: {', '.join(iris_hits)}")
        if inputs.get(tid) is True:
            cue_hits = max(cue_hits, min_cues + 1)
            ev.append(f"Confirmed ({tid})")

        # Larger tiers require Scope 3 / transition plan signals on Climate Action
        extra_gap = ""
        if tid == "climate_action" and tier in _LARGE_AND_ABOVE:
            if not re.search(r"\bscope\s*3\b", combined, re.IGNORECASE) and "OI1479" not in metrics:
                extra_gap = "Large and above requires Scope 3 inventory coverage."
        passed_topic = cue_hits >= min_cues and not extra_gap
        status = "pass" if passed_topic else "partial" if cue_hits > 0 else "fail"
        topic_rows.append(
            {
                "id": tid,
                "code": topic["code"],
                "title": topic["title"],
                "status": status,
                "passed": passed_topic,
                "signals_found": cue_hits,
                "signals_required": min_cues,
                "evidence": ev[:3],
                "guidance": extra_gap or topic.get("guidance", ""),
            }
        )

    foundation_met = all(f["met"] for f in foundation_rows)
    topics_passed = sum(1 for t in topic_rows if t["passed"])
    eligible = foundation_met and topics_passed == len(topic_rows)
    readiness_pct = round(
        100.0
        * (
            sum(1.0 if f["met"] else 0.0 for f in foundation_rows)
            + sum(1.0 if t["passed"] else 0.5 if t["status"] == "partial" else 0.0 for t in topic_rows)
        )
        / (len(foundation_rows) + len(topic_rows)),
        1,
    )

    gaps = [f"Foundation: {f['title']}" for f in foundation_rows if not f["met"]] + [
        f"{t['code']} ({t['title']}): {t['guidance']}" for t in topic_rows if not t["passed"]
    ]

    return {
        "standard": "B Lab Standards V2 (New B Corp Certification Standards)",
        "size_tier": tier,
        "size_tier_label": (cfg.get("size_tiers") or {}).get(tier) or LEGACY_TIERS.get(tier, tier),
        "certification_ready": eligible,
        "non_compensatory_rule": "All Foundation Requirements and all 7 Impact Topics must pass independently (no 80-point offset across topics).",
        "readiness_pct": readiness_pct,
        "foundation_met": foundation_met,
        "foundation_requirements": foundation_rows,
        "topics_passed": topics_passed,
        "topics_total": len(topic_rows),
        "topics": topic_rows,
        "prohibited_industry_flags": prohibited_hits,
        "gaps": gaps,
        "source_url": cfg.get("source_url", ""),
        "as_of": cfg.get("as_of", ""),
    }


def to_text(result: dict[str, Any]) -> str:
    verdict = "READY FOR THIRD-PARTY ASSURANCE" if result["certification_ready"] else "GAPS REMAIN (NON-COMPENSATORY)"
    lines = [
        f"{result['standard']} — {verdict}",
        "=" * 64,
        f"Size tier: {result['size_tier_label']}",
        f"Overall readiness: {result['readiness_pct']}% · Topics passed: {result['topics_passed']}/{result['topics_total']}",
        f"Rule: {result['non_compensatory_rule']}",
        "",
        "Foundation Requirements:",
    ]
    for f in result["foundation_requirements"]:
        lines.append(f"  {'[PASS]' if f['met'] else '[GAP] '} {f['title']}")
    lines.append("\nMandatory Impact Topics (7):")
    icon_map = {"pass": "[PASS]", "partial": "[PART]", "fail": "[GAP] "}
    for t in result["topics"]:
        lines.append(f"  {icon_map[t['status']]} [{t['code']}] {t['title']}")
        if not t["passed"]:
            lines.append(f"         Need: {t['guidance']}")
    lines.append(f"\nSource: {result['source_url']}")
    return "\n".join(lines)


__all__ = ["SIZE_TIERS", "assess_b_corp_v2", "list_b_corp_v2_topics", "size_tier_for", "to_text"]
