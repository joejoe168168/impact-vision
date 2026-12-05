"""GIIN COMPASS — Methodology for Comparing and Assessing Impact (Scale, Pace, Efficiency).

Implements:
1. Deterministic indicator-level COMPASS math (`compute_compass_indicator`) across:
   - **Scale**: net absolute change (`actual - baseline`) and % change in natural units
   - **Pace**: annualized change vs. required annual rate to reach the target/SDG horizon
   - **Efficiency**: attributable net impact per USD 1M of capital deployed
2. Deal/fund COMPASS readiness & multi-indicator assessment (`assess_giin_compass`),
   enforcing GIIN's core guardrail against summing incompatible units.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from impact_vision.impact.knowledge import load_knowledge


class CompassIndicatorInput(BaseModel):
    """Quantitative inputs for one standardized indicator under GIIN COMPASS."""

    metric_id: str
    metric_name: str = ""
    unit: str = "units"
    direction: Literal["higher_is_better", "lower_is_better"] = "higher_is_better"
    baseline_value: float
    actual_value: float
    elapsed_years: float = Field(default=1.0, gt=0)
    target_value: float | None = None
    target_horizon_years: float | None = Field(default=None, gt=0)
    capital_deployed_usd: float | None = Field(default=None, gt=0)
    investor_attribution_share: float = Field(default=1.0, gt=0, le=1.0)


class CompassIndicatorResult(BaseModel):
    metric_id: str
    metric_name: str
    unit: str
    scale_net_change: float
    scale_favorable_magnitude: float
    scale_pct_vs_baseline: float | None
    pace_annualized_change: float
    pace_required_annual_change: float | None = None
    pace_ratio: float | None = None
    pace_status: Literal["on_or_ahead", "lagging", "regressing", "no_target"]
    attributable_scale: float
    efficiency_per_1m_usd: float | None = None


def compute_compass_indicator(item: CompassIndicatorInput) -> CompassIndicatorResult:
    """Compute GIIN COMPASS Scale, Pace, and Efficiency for one indicator."""
    raw_delta = item.actual_value - item.baseline_value
    favorable = raw_delta if item.direction == "higher_is_better" else -raw_delta
    pct_vs_base = (
        round(100.0 * favorable / abs(item.baseline_value), 2)
        if abs(item.baseline_value) > 1e-9
        else None
    )
    annualized = favorable / item.elapsed_years

    req_annual: float | None = None
    pace_ratio: float | None = None
    pace_status: Literal["on_or_ahead", "lagging", "regressing", "no_target"]
    if favorable < 0:
        pace_status = "regressing"
    elif item.target_value is not None and item.target_horizon_years:
        raw_target_gap = item.target_value - item.baseline_value
        favorable_target = raw_target_gap if item.direction == "higher_is_better" else -raw_target_gap
        if favorable_target > 1e-9:
            req_annual = favorable_target / item.target_horizon_years
            pace_ratio = round(annualized / req_annual, 3)
            pace_status = "on_or_ahead" if pace_ratio >= 1.0 else "lagging"
        else:
            pace_status = "on_or_ahead"
    else:
        pace_status = "no_target"

    attributable = favorable * item.investor_attribution_share
    eff_per_1m: float | None = None
    if item.capital_deployed_usd and item.capital_deployed_usd > 0:
        eff_per_1m = round(attributable / (item.capital_deployed_usd / 1_000_000.0), 4)

    return CompassIndicatorResult(
        metric_id=item.metric_id,
        metric_name=item.metric_name or item.metric_id,
        unit=item.unit,
        scale_net_change=round(raw_delta, 4),
        scale_favorable_magnitude=round(favorable, 4),
        scale_pct_vs_baseline=pct_vs_base,
        pace_annualized_change=round(annualized, 4),
        pace_required_annual_change=round(req_annual, 4) if req_annual is not None else None,
        pace_ratio=pace_ratio,
        pace_status=pace_status,
        attributable_scale=round(attributable, 4),
        efficiency_per_1m_usd=eff_per_1m,
    )


def list_giin_compass_dimensions() -> dict[str, Any]:
    spec = dict(load_knowledge("frameworks/giin_compass.yaml"))
    return {
        "standard": spec.get("source", "GIIN COMPASS"),
        "version": spec.get("version", "2024-2026"),
        "source_url": spec.get("source_url", ""),
        "dimensions": list(spec.get("dimensions") or []),
    }


def assess_giin_compass(
    *,
    description: str = "",
    document_text: str = "",
    reported_metrics: dict[str, Any] | None = None,
    structured_inputs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assess GIIN COMPASS readiness and compute Scale/Pace/Efficiency for supplied indicators."""
    spec = dict(load_knowledge("frameworks/giin_compass.yaml"))
    raw = dict(structured_inputs or {})
    metrics = reported_metrics or {}
    blob = " ".join([description or "", document_text or ""]).strip()
    lower = blob.lower()

    raw_indicators = raw.get("indicators") or []
    computed: list[dict[str, Any]] = []
    for row in raw_indicators:
        ind = CompassIndicatorInput.model_validate(row)
        computed.append(compute_compass_indicator(ind).model_dump(mode="json"))

    dims_out: list[dict[str, Any]] = []
    addressed = 0
    dimensions = list(spec.get("dimensions") or [])
    for dim in dimensions:
        dim_id = str(dim["id"])
        cues = list(dim.get("cues") or [])
        cue_hits = [c for c in cues if re.search(c, lower)]
        met = bool(cue_hits)
        if dim_id == "boundary_and_iris_selection" and (metrics or computed):
            met = True
        elif dim_id in {"baseline_and_target_threshold", "scale"} and computed:
            met = True
        elif dim_id == "pace" and any(c.get("pace_ratio") is not None for c in computed):
            met = True
        elif dim_id == "efficiency" and any(c.get("efficiency_per_1m_usd") is not None for c in computed):
            met = True
        elif dim_id == "comparability_guardrails" and len({c["unit"] for c in computed}) >= 1 and computed:
            met = True
        if met:
            addressed += 1
        dims_out.append(
            {
                "id": dim_id,
                "title": str(dim["title"]),
                "summary": str(dim.get("summary", "")),
                "addressed": met,
            }
        )

    total = len(dimensions) or 6
    readiness_pct = round(100.0 * addressed / total, 1)
    gaps = [d["title"] for d in dims_out if not d["addressed"]]
    distinct_units = sorted({str(c["unit"]) for c in computed})

    return {
        "standard": "GIIN COMPASS (Scale · Pace · Efficiency)",
        "version": str(spec.get("version", "2024-2026")),
        "source_url": str(spec.get("source_url", "")),
        "readiness_pct": readiness_pct,
        "addressed_dimensions": addressed,
        "total_dimensions": total,
        "dimensions": dims_out,
        "indicators": computed,
        "distinct_units": distinct_units,
        "cross_outcome_aggregation_blocked": len(distinct_units) > 1,
        "gaps": gaps,
    }


def to_text(result: dict[str, Any]) -> str:
    lines = [
        f"{result['standard']} — READINESS & ANALYTICAL COMPARISON",
        "=" * 64,
        f"Readiness: {result['readiness_pct']:.1f}% ({result['addressed_dimensions']}/{result['total_dimensions']} dimensions)",
        "",
    ]
    for d in result["dimensions"]:
        lines.append(f"  [{'OK' if d['addressed'] else 'GAP'}] {d['title']}")
    if result["indicators"]:
        lines.append("\nQuantitative Indicator Comparison (Scale · Pace · Efficiency):")
        for ind in result["indicators"]:
            pace_str = (
                f"{ind['pace_ratio']:.2f}x target pace ({ind['pace_status']})"
                if ind.get("pace_ratio") is not None
                else f"{ind['pace_annualized_change']:+.2f}/yr ({ind['pace_status']})"
            )
            eff_str = (
                f"{ind['efficiency_per_1m_usd']:,.2f} {ind['unit']} / $1M"
                if ind.get("efficiency_per_1m_usd") is not None
                else "capital deployed not supplied"
            )
            lines.append(
                f"  - {ind['metric_id']} ({ind['metric_name']}): "
                f"Scale {ind['scale_net_change']:+,.2f} {ind['unit']} | Pace {pace_str} | Efficiency {eff_str}"
            )
        if result.get("cross_outcome_aggregation_blocked"):
            lines.append(
                "  * Guardrail: Multiple natural units detected — indicators are compared side-by-side and never summed into one composite score."
            )
    if result["gaps"]:
        lines.append("\nNext Steps to Complete GIIN COMPASS:")
        for g in result["gaps"]:
            lines.append(f"  - Establish {g}")
    return "\n".join(lines)


__all__ = [
    "CompassIndicatorInput",
    "CompassIndicatorResult",
    "assess_giin_compass",
    "compute_compass_indicator",
    "list_giin_compass_dimensions",
    "to_text",
]
