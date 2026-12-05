"""Injectable, review-gated regulatory change radar."""

from __future__ import annotations
import hashlib
import re
from datetime import datetime, timezone
from typing import Callable, Literal
from pydantic import BaseModel, Field
from impact_vision.impact.models import Company
from impact_vision.impact.evidence_workflow import ReviewQueue, load_review_queue, save_review_queue
from impact_vision.impact.ai_review import AIExtractionReview


_RADAR_QUEUE_NAME = "regulatory_radar"


def _radar_queue() -> ReviewQueue:
    """The radar's review queue, persisted in the state store (W5.3)."""
    return load_review_queue(_RADAR_QUEUE_NAME)


class TrackedStandard(BaseModel):
    standard_id: str
    watch_urls: list[str]
    last_seen_hash: str | None = None
    last_checked: str | None = None


class RadarFinding(BaseModel):
    standard_id: str
    change_kind: Literal["content_changed", "new_version", "deadline_changed", "manual_note"]
    summary: str
    detected_at: str
    affected_companies: list[str] = Field(default_factory=list)
    review_status: Literal["pending", "confirmed", "dismissed"] = "pending"
    review_item_id: str = ""


def _digest(content: str) -> str:
    return hashlib.sha256(" ".join(content.split()).encode()).hexdigest()


def check_tracked_standards(
    tracked: list[TrackedStandard], fetcher: Callable[[str], str]
) -> list[RadarFinding]:
    findings = []
    for standard in tracked:
        contents = []
        for url in standard.watch_urls:
            try:
                contents.append(fetcher(url))
            except Exception:
                continue
        if not contents:
            continue
        combined = "\n".join(contents)
        digest = _digest(combined)
        if standard.last_seen_hash and digest != standard.last_seen_hash:
            headings = re.findall(r"(?:^|\n)#{1,3}\s+(.+)", combined)[:3]
            finding = RadarFinding(
                standard_id=standard.standard_id,
                change_kind="content_changed",
                summary="Official-source content changed"
                + (f": {', '.join(headings)}" if headings else ""),
                detected_at=datetime.now(timezone.utc).isoformat(),
            )
            queue = _radar_queue()
            review = queue.add(
                AIExtractionReview(
                    item_id=f"radar:{standard.standard_id}:{digest[:12]}",
                    extracted_text=finding.summary,
                    confidence=0.8,
                    rationale="Deterministic official-source hash change",
                    source_refs=list(standard.watch_urls),
                ),
                prompt_version="regulatory-radar-v1",
                model_version="deterministic",
            )
            save_review_queue(queue, _RADAR_QUEUE_NAME)
            finding.review_item_id = review.review.item_id
            findings.append(finding)
        standard.last_seen_hash = digest
        standard.last_checked = datetime.now(timezone.utc).isoformat()
    return findings


def portfolio_impact(finding: RadarFinding, companies: list[Company], packs=None) -> list[str]:
    import re

    del packs
    std_upper = finding.standard_id.upper()
    if std_upper.startswith(("ISSB", "IRIS", "OPIM", "ISSA", "ISO_53001", "B_CORP", "IPRN")):
        affected = [c.name for c in companies]
        finding.affected_companies = affected
        return affected
    rules: dict[str, tuple[str, ...]] = {
        "SFDR": ("eu", "europe", "european union", "germany", "france", "netherlands", "spain", "italy", "ireland"),
        "ESRS": ("eu", "europe", "european union", "germany", "france", "netherlands", "spain", "italy", "ireland"),
        "SSE": ("china", "cn", "mainland china", "shanghai", "shenzhen"),
        "CA_SB": ("california", "united states", "usa", "us"),
        "FCA_SDR": ("united kingdom", "uk", "england", "scotland"),
        "HK": ("hong kong", "hk", "hksar"),
    }
    terms = next(
        (values for prefix, values in rules.items() if std_upper.startswith(prefix)),
        (),
    )

    def _geo_hit(geo: str) -> bool:
        g = (geo or "").lower()
        return any(
            bool(re.search(rf"(?<![a-z]){re.escape(term)}(?![a-z])", g))
            for term in terms
        )

    affected = [company.name for company in companies if _geo_hit(company.geography)]
    finding.affected_companies = affected
    return affected


def suggest_registry_patch(finding: RadarFinding) -> dict:
    if finding.review_status != "confirmed":
        raise ValueError("Only confirmed findings can suggest a registry patch")
    return {
        "standard_id": finding.standard_id,
        "suggested_change": finding.summary,
        "requires_human_application": True,
    }


def decide_finding(
    finding: RadarFinding,
    status: Literal["confirmed", "dismissed"],
    *,
    reviewer: str = "human-reviewer",
) -> RadarFinding:
    """Synchronise a radar decision with the shared evidence review queue."""
    if finding.review_item_id:
        queue = _radar_queue()
        queue.decide(
            finding.review_item_id,
            "approved" if status == "confirmed" else "rejected",
            reviewer=reviewer,
            rationale=f"Radar finding {status}",
        )
        save_review_queue(queue, _RADAR_QUEUE_NAME)
    finding.review_status = status
    return finding


# ---------------------------------------------------------------------------
# Moved from roadmap_v2 (v7 W5.4)
# ---------------------------------------------------------------------------

class RegulatoryChangeImpact(BaseModel):
    """Affected assets from a regulatory-change monitor."""

    change_id: str
    affected_rule_packs: list[str]
    affected_templates: list[str]
    affected_companies: list[str]


def monitor_regulatory_change(
    *,
    change_id: str,
    changed_framework: str,
    rule_packs: dict[str, list[str]],
    templates: dict[str, list[str]],
    company_profiles: dict[str, list[str]],
) -> RegulatoryChangeImpact:
    """Flag rule packs, templates, and companies affected by a framework change."""
    affected_rule_packs = [name for name, frameworks in rule_packs.items() if changed_framework in frameworks]
    affected_templates = [name for name, frameworks in templates.items() if changed_framework in frameworks]
    affected_companies = [name for name, frameworks in company_profiles.items() if changed_framework in frameworks]
    return RegulatoryChangeImpact(
        change_id=change_id,
        affected_rule_packs=affected_rule_packs,
        affected_templates=affected_templates,
        affected_companies=affected_companies,
    )


__all__ = [
    "RegulatoryChangeImpact",
    "monitor_regulatory_change",

    "RadarFinding",
    "TrackedStandard",
    "check_tracked_standards",
    "decide_finding",
    "portfolio_impact",
    "suggest_registry_patch",
]
