"""UK FCA SDR 'Sustainability Impact' Label & BlueMark Fund ID screen.

Evaluates fund-level eligibility for the UK FCA Sustainability Disclosure
Requirements (PS23/16) *Sustainability Impact* label (70% qualifying assets
threshold, non-conflicting remainder, Theory of Change, investor contribution,
KPI reporting, escalation plan, and Naming & Marketing Rule guard) alongside
the four-pillar BlueMark Fund ID Impact Accountability benchmark.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Any

import yaml

from impact_vision.impact._paths import data_path
from impact_vision.impact.exclusions import screen_exclusions
from impact_vision.impact.negation import asserted


@lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    doc: dict[str, Any] = yaml.safe_load(
        data_path("frameworks", "uk_sdr_impact.yaml").read_text(encoding="utf-8")
    )
    for req in doc.get("requirements", []):
        req["_cues"] = [re.compile(c, re.IGNORECASE) for c in req.get("cues", [])]
    for p in (doc.get("bluemark_pillars") or {}).values():
        p["_cues"] = [re.compile(c, re.IGNORECASE) for c in p.get("cues", [])]
    return doc


def _sentences(text: str) -> list[str]:
    return [
        s.strip(" -•*\t")
        for s in re.split(r"(?<=[.!?;])\s+|(?<=[。；！？])|\n+", text or "")
        if len(s.strip()) > 3
    ]


def _qualifying_share(
    inputs: dict[str, Any], sentences: list[str], cues: list[re.Pattern[str]]
) -> tuple[float | None, str]:
    """Resolve one asserted gross-asset percentage; never infer it from a checklist tick."""
    raw = inputs.get("pct_qualifying_assets")
    invalid = "Supply a finite qualifying asset percentage from 0 to 100."
    shares: set[float] = set()
    if raw is not None:
        if isinstance(raw, bool):
            return None, invalid
        try:
            shares.add(float(raw))
        except (TypeError, ValueError, OverflowError):
            return None, invalid
    for sentence in sentences:
        for cue in cues:
            for match in cue.finditer(sentence):
                if not asserted(sentence, match.start(), match.end()):
                    continue
                # A target or bound is not an observed gross-asset percentage.
                if re.search(
                    r"(?:\b(?:target(?:s|ing)?|up to|under|below|less than|at most|forecast)\b|[<>≤≥])"
                    r"[\s:=]*$", sentence[:match.start()], re.I,
                ):
                    continue
                if value := match.groupdict().get("pct"):
                    shares.add(float(value))
    if any(not math.isfinite(pct) or not 0 <= pct <= 100 for pct in shares):
        return None, invalid
    if len(shares) > 1:
        return None, "Reconcile the conflicting qualifying asset percentages before screening."
    if not shares:
        return None, "Provide the current qualifying share of gross assets, not a checklist flag."
    return shares.pop(), ""


def list_uk_sdr_impact_criteria() -> dict[str, Any]:
    cfg = _config()
    return {
        "standard": "UK FCA SDR — Sustainability Impact Label (PS23/16) & BlueMark Fund ID",
        "qualifying_assets_threshold_pct": cfg.get("qualifying_assets_threshold_pct", 70.0),
        "requirements": [{"id": r["id"], "title": r["title"]} for r in cfg.get("requirements", [])],
        "bluemark_pillars": {
            k: {"title": v["title"], "max_points": v["max_points"]}
            for k, v in (cfg.get("bluemark_pillars") or {}).items()
        },
        "bluemark_tiers": dict(cfg.get("bluemark_tiers") or {}),
        "source_url": cfg.get("source_url", ""),
    }


def assess_uk_sdr_impact(
    *,
    fund_name: str = "",
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Check UK FCA SDR 'Sustainability Impact' label eligibility + BlueMark Fund ID."""
    cfg = _config()
    inputs = dict(structured_inputs or {})
    fname = str(fund_name or inputs.get("fund_name") or "").strip()
    combined = f"{fname}\n{description}\n{document_text}".strip()
    sentences = _sentences(combined)
    threshold = float(cfg.get("qualifying_assets_threshold_pct", 70.0))

    pct_qualifying = None
    threshold_gap = ""

    excl = screen_exclusions(combined, severities=("mandatory",))
    conflict_flags = [h["label"] for h in excl.get("failures", [])]

    req_rows: list[dict[str, Any]] = []
    for req in cfg.get("requirements", []):
        rid = req["id"]
        ev: list[str] = []
        if rid == "sdr_threshold_70":
            # FCA ESG 4.2.4R: apply the ordinary quantitative test. A permitted
            # exception (e.g. build-up) needs separate, documented human review.
            pct_qualifying, threshold_gap = _qualifying_share(
                inputs, _sentences(f"{description}\n{document_text}"), req["_cues"]
            )
            if pct_qualifying is not None:
                if pct_qualifying < threshold:
                    threshold_gap = f"Qualifying assets {pct_qualifying:g}% are below {threshold:g}%."
                elif inputs.get(rid) is False:
                    threshold_gap = "Reconcile the negative threshold confirmation with the reported share."
                else:
                    ev.append(f"Qualifying assets: {pct_qualifying:g}% (threshold {threshold:g}%)")
            req_rows.append({"id": rid, "title": req["title"], "met": bool(ev), "evidence": ev})
            continue
        for cue in req["_cues"]:
            for s in sentences:
                m = cue.search(s)
                if m and asserted(s, m.start(), m.end()):
                    ev.append(s if len(s) <= 170 else s[:167] + "…")
                    break
        if rid == "sdr_no_conflict":
            if conflict_flags:
                ev = []
            elif inputs.get("non_conflicting_remainder") is True:
                ev.append("Remainder assets screened for no conflict")
        elif rid == "sdr_kpi_reporting" and reported_metrics:
            ev.append(f"{len(reported_metrics)} KPI/IRIS+ metric(s) tracked")

        if inputs.get(rid) is False:
            ev = []
        elif inputs.get(rid) is True and not (rid == "sdr_no_conflict" and conflict_flags):
            ev.append(f"Confirmed ({rid})")

        req_rows.append({"id": rid, "title": req["title"], "met": bool(ev), "evidence": ev[:2]})

    label_eligible = all(r["met"] for r in req_rows) and not conflict_flags
    uses_impact_in_name = bool(re.search(r"\bimpact\b", fname, re.IGNORECASE))
    naming_rule_violation = uses_impact_in_name and not label_eligible
    naming_warning = (
        "Review use of 'impact' in this fund name under FCA ESG 4.3. Confirm product scope, "
        "actual label use and any exceptions before marketing."
        if naming_rule_violation
        else ""
    )

    # BlueMark Fund ID 4-pillar rating (0-25 each -> 0-100)
    bm_pillars: dict[str, dict[str, Any]] = {}
    bm_total = 0.0
    for p_key, p_cfg in (cfg.get("bluemark_pillars") or {}).items():
        cues = p_cfg["_cues"]
        hits = 0
        for cue in cues:
            if any((m := cue.search(s)) and asserted(s, m.start(), m.end()) for s in sentences):
                hits += 1
        pts = round(float(p_cfg["max_points"]) * hits / max(len(cues), 1), 1)
        bm_total += pts
        bm_pillars[p_key] = {"title": p_cfg["title"], "points": pts, "max_points": p_cfg["max_points"]}

    bm_score = round(bm_total, 1)
    tiers = cfg.get("bluemark_tiers") or {}
    bm_tier = (
        "Platinum"
        if bm_score >= tiers.get("platinum", 85)
        else "Gold"
        if bm_score >= tiers.get("gold", 70)
        else "Silver"
        if bm_score >= tiers.get("silver", 55)
        else "Bronze"
        if bm_score >= tiers.get("bronze", 40)
        else "Unrated"
    )

    gaps = [r["title"] for r in req_rows if not r["met"]]
    if threshold_gap:
        gaps.insert(0, threshold_gap)
    if conflict_flags:
        gaps.insert(0, f"Conflicting/excluded asset exposure detected: {', '.join(conflict_flags)}")
    if naming_warning:
        gaps.insert(0, naming_warning)

    return {
        "standard": "UK FCA SDR — Sustainability Impact Label (PS23/16)",
        "fund_name": fname or "Fund",
        "assessment_basis": "screening_only",
        "scope_note": (
            "Checklist only, not label authorisation or a naming determination. Verify gross asset "
            "values, scope, exceptions and actual label use under FCA ESG 4.2 and 4.3."
        ),
        "threshold_gap": threshold_gap,
        "label_eligible": label_eligible,
        "qualifying_assets_pct": pct_qualifying,
        "qualifying_assets_threshold_pct": threshold,
        "uses_impact_in_name": uses_impact_in_name,
        "naming_rule_violation": naming_rule_violation,
        "naming_warning": naming_warning,
        "requirements_met": sum(1 for r in req_rows if r["met"]),
        "requirements_total": len(req_rows),
        "requirements": req_rows,
        "conflict_flags": conflict_flags,
        "bluemark_fund_id": {
            "score": bm_score,
            "tier": bm_tier,
            "pillars": bm_pillars,
        },
        "gaps": gaps,
        "source_url": cfg.get("source_url", ""),
        "bluemark_source_url": cfg.get("bluemark_source_url", ""),
        "as_of": cfg.get("as_of", ""),
    }


def to_text(result: dict[str, Any]) -> str:
    verdict = "SCREEN COMPLETE — REVIEW REQUIRED" if result["label_eligible"] else "SCREENING GAPS"
    bm = result["bluemark_fund_id"]
    lines = [
        f"{result['standard']} — {result['fund_name']}: {verdict}",
        "=" * 64,
        f"Requirements met: {result['requirements_met']}/{result['requirements_total']} "
        f"(>= {result['qualifying_assets_threshold_pct']:.0f}% qualifying assets threshold)",
        f"BlueMark Fund ID preview: {bm['tier']} ({bm['score']}/100)",
        result.get("scope_note", ""),
        "",
    ]
    if result.get("threshold_gap"):
        lines.append(f"  ! {result['threshold_gap']}\n")
    if result["naming_warning"]:
        lines.append(f"  ! {result['naming_warning']}\n")
    for r in result["requirements"]:
        lines.append(f"  {'[PASS]' if r['met'] else '[GAP] '} {r['title']}")
    lines.append("\nBlueMark Fund ID Pillars:")
    for p in bm["pillars"].values():
        lines.append(f"  - {p['title']}: {p['points']}/{p['max_points']}")
    lines.append(f"\nSource: {result['source_url']}")
    return "\n".join(lines)


__all__ = ["assess_uk_sdr_impact", "list_uk_sdr_impact_criteria", "to_text"]
