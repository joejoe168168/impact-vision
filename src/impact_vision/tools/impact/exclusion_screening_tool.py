"""Tool: Exclusion screening against norms-based criteria."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from impact_vision.tools.base import BaseTool, ToolExecutionContext, ToolResult
from impact_vision.impact._paths import data_path


_DEFAULT_CRITERIA: dict[str, dict] = {
    "controversial_weapons": {
        "label": "Controversial Weapons",
        "keywords": ["cluster munition", "anti-personnel mine", "biological weapon", "chemical weapon", "nuclear weapon"],
        "severity": "mandatory",
    },
    "fossil_fuel": {
        "label": "Fossil Fuel Exposure",
        "keywords": ["coal mining", "oil exploration", "oil drilling", "petroleum", "fracking", "tar sands"],
        "severity": "mandatory",
    },
    "tobacco": {
        "label": "Tobacco",
        "keywords": ["tobacco", "cigarette", "vaping"],
        "severity": "mandatory",
    },
    "ungc_violations": {
        "label": "UN Global Compact Violations",
        "keywords": ["child labor", "forced labor", "human trafficking", "modern slavery", "corruption", "bribery"],
        "severity": "mandatory",
    },
}

_criteria_cache: dict | None = None


def _load_exclusion_criteria() -> dict[str, dict]:
    global _criteria_cache
    if _criteria_cache is not None:
        return _criteria_cache

    # One loader for the agent tool and the assess pipeline (impact/exclusions.py).
    from impact_vision.impact.exclusions import criteria

    shared = criteria()
    if shared:
        _criteria_cache = shared
        return _criteria_cache
    paths = [
        data_path("exclusion_criteria.yaml"),
        Path("data/exclusion_criteria.yaml"),
    ]
    for path in paths:
        if path.exists():
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and "categories" in raw:
                    _criteria_cache = raw["categories"]
                    return _criteria_cache
            except Exception:
                pass

    _criteria_cache = _DEFAULT_CRITERIA
    return _criteria_cache


class ExclusionScreeningInput(BaseModel):
    company_name: str = Field(description="Name of the company")
    company_description: str = Field(default="", description="Company description")
    sector: str = Field(default="")
    geography: str = Field(default="", description="Country or region")
    severity_filter: Literal["all", "mandatory", "common", "watch"] = Field(
        default="all", description="Filter by severity level"
    )
    output_format: Literal["text", "json"] = Field(default="text")


class ExclusionScreeningTool(BaseTool):
    name = "exclusion_screening"
    description = (
        "Screen a company against norms-based exclusion criteria (UNGC, controversial weapons, "
        "fossil fuels, tobacco, predatory lending, etc.). Returns pass/fail with specific flags. "
        "This should be the first step in any impact due diligence workflow."
    )
    input_model = ExclusionScreeningInput

    def is_read_only(self, arguments: BaseModel) -> bool:
        return True

    async def execute(self, arguments: BaseModel, context: ToolExecutionContext) -> ToolResult:
        from impact_vision.impact.exclusions import screen_exclusions

        args = arguments if isinstance(arguments, ExclusionScreeningInput) else ExclusionScreeningInput.model_validate(arguments)

        criteria = _load_exclusion_criteria()
        severities = ("mandatory", "common", "watch") if args.severity_filter == "all" else (args.severity_filter,)
        desc = (args.company_description or "").strip()
        if desc and len(desc.split()) >= 4:
            header = f"{args.company_name} operates in {args.sector}." if args.sector else args.company_name
            full_text = f"{header}\n{desc}"
        else:
            full_text = f"{args.company_name} engages in {desc} {args.sector}".strip()

        screened = screen_exclusions(full_text, severities=severities)
        hits: list[dict] = []
        questions: list[dict] = []
        for h in screened.get("hits", []):
            entry = {
                "category": h["category"],
                "label": h["label"],
                "severity": h["severity"],
                "kind": h["kind"],
                "matched_keywords": [h["keyword"]],
                "sentence": h.get("sentence", ""),
                "sfdr_pai": h.get("sfdr_pai", ""),
                "description": h.get("description", ""),
            }
            if h["kind"] == "involvement":
                hits.append(entry)
            else:
                questions.append(entry)

        mandatory_fails = [h for h in hits if h["severity"] == "mandatory"]
        passed = (len(mandatory_fails) == 0 and (args.severity_filter not in ("common", "watch") or len(hits) == 0))

        payload = {
            "company": args.company_name,
            "result": "PASS" if passed else "FAIL",
            "mandatory_fails": len(mandatory_fails),
            "total_flags": len(hits),
            "flags": hits,
            "questions": questions,
        }

        if args.output_format == "json":
            return ToolResult(output=json.dumps(payload, indent=2), metadata=payload)

        if passed:
            lines = [
                f"EXCLUSION SCREENING: {args.company_name}",
                "=" * 50,
                "Result: PASS - No exclusion criteria triggered",
                f"Categories screened: {screened.get('categories_screened', len(criteria))}",
            ]
            if hits:
                lines.append(f"Non-mandatory flags to review ({len(hits)}):")
                for hit in hits:
                    lines.append(f"  [{hit['severity'].upper()}] {hit['label']} ({', '.join(hit['matched_keywords'])})")
            if questions:
                lines.append(f"Guarded/context mentions to confirm in diligence ({len(questions)}):")
                for q in questions:
                    lines.append(f"  [QUESTION] {q['label']}: {q['sentence']}")
        else:
            lines = [
                f"EXCLUSION SCREENING: {args.company_name}",
                "=" * 50,
                f"Result: FAIL - {len(hits)} exclusion flag(s) detected",
                f"Mandatory fails: {len(mandatory_fails)}",
                "",
            ]
            for hit in hits:
                sev = hit["severity"].upper()
                lines.append(f"  [{sev}] {hit['label']}")
                lines.append(f"    Matched: {', '.join(hit['matched_keywords'])}")
                if hit["sfdr_pai"]:
                    lines.append(f"    SFDR PAI: {hit['sfdr_pai']}")
                lines.append(f"    {hit['description']}")
                lines.append("")
            if questions:
                lines.append(f"Guarded/context mentions to confirm ({len(questions)}):")
                for q in questions:
                    lines.append(f"  [QUESTION] {q['label']}: {q['sentence']}")

        return ToolResult(output="\n".join(lines), metadata=payload)


def quick_exclusion_check(company_name: str, description: str, sector: str) -> dict:
    """Lightweight exclusion check for embedding in other tools. Returns {passed, flags}."""
    from impact_vision.impact.exclusions import screen_exclusions

    desc = (description or "").strip()
    if desc and len(desc.split()) >= 4:
        header = f"{company_name} operates in {sector}." if sector else company_name
        full_text = f"{header}\n{desc}"
    else:
        full_text = f"{company_name} engages in {desc} {sector}".strip()
    screened = screen_exclusions(full_text)
    flags = [
        f"{h['label']} ({h['keyword']})"
        for h in screened.get("hits", [])
        if h.get("kind") == "involvement"
    ]
    mandatory = [
        h for h in screened.get("failures", [])
    ]
    return {"passed": len(mandatory) == 0 and len(flags) == 0, "failed": len(flags) > 0, "flags": flags}
