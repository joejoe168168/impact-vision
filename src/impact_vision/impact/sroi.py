"""SROI calculator (Phase 18).

Implements the Social Return on Investment framework defined by the
SROI Network / Social Value International, covering the seven
principles:

1. Involve stakeholders.
2. Understand what changes.
3. Value the things that matter.
4. Only include what is material.
5. Do not over-claim.
6. Be transparent.
7. Verify the result.

The core formula is::

    SROI = Σ present_value_of_outcomes / Σ investment

where each outcome's present value is adjusted for:

* **Deadweight** — what would have happened without the intervention.
* **Attribution** — fraction of the outcome caused by other actors.
* **Drop-off** — decay over time (applied per year after year 1).
* **Displacement** — portion of outcomes that displaced existing ones.

The deductions multiply: value kept = (1 - deadweight) * (1 - attribution) *
(1 - displacement).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


PrincipleStatus = Literal["yes", "no", "partial", "not assessed"]

SOCIAL_VALUE_PRINCIPLES = (
    "involve_stakeholders",
    "understand_what_changes",
    "value_things_that_matter",
    "only_include_material",
    "do_not_overclaim",
    "be_transparent",
    "verify_the_result",
)

SENSITIVITY_STEP_PP = 20.0


class SROIOutcome(BaseModel):
    """One monetised outcome."""

    name: str
    stakeholder: str = ""
    financial_proxy: str = ""
    unit_value_usd: float = Field(ge=0)
    quantity_per_year: float = Field(ge=0)
    duration_years: int = Field(ge=1, default=1)
    deadweight_pct: float = Field(ge=0, le=100, default=0.0)
    attribution_pct: float = Field(ge=0, le=100, default=0.0)
    displacement_pct: float = Field(ge=0, le=100, default=0.0)
    drop_off_pct_per_year: float = Field(ge=0, le=100, default=0.0)


class SROIReport(BaseModel):
    project_name: str
    total_investment_usd: float = Field(ge=0)
    discount_rate: float = Field(ge=0, le=1, default=0.035)  # HMT Green Book
    outcomes: list[SROIOutcome]
    total_present_value_usd: float = 0.0
    sroi_ratio: float = 0.0
    net_present_value_usd: float = 0.0
    sensitivity: dict[str, float] = Field(
        default_factory=dict,
        description="SROI ratio with one deduction raised by +20 percentage points (e.g. 30% to 50%), others unchanged",
    )
    principle_checklist: dict[str, PrincipleStatus] = Field(default_factory=dict)


def _retained_share(deadweight_pct: float, attribution_pct: float, displacement_pct: float) -> float:
    """Share of the gross outcome left after the three deductions.

    Each deduction applies to what the previous one left, so the retention
    factors multiply: 50/30/30% leaves 0.5 * 0.7 * 0.7 = 0.245, not
    1 - 1.10 = 0.
    """
    return (1 - deadweight_pct / 100) * (1 - attribution_pct / 100) * (1 - displacement_pct / 100)


def _present_value(o: SROIOutcome, discount_rate: float) -> float:
    gross = o.unit_value_usd * o.quantity_per_year
    retained = _retained_share(o.deadweight_pct, o.attribution_pct, o.displacement_pct)
    keep = 1 - o.drop_off_pct_per_year / 100
    return sum(
        gross * retained * keep ** (t - 1) / (1 + discount_rate) ** t
        for t in range(1, o.duration_years + 1)
    )


_LEVER_FIELDS = {
    "deadweight": "deadweight_pct",
    "attribution": "attribution_pct",
    "displacement": "displacement_pct",
    "drop_off": "drop_off_pct_per_year",
}


def compute_sroi(
    *,
    project_name: str,
    total_investment_usd: float,
    outcomes: list[SROIOutcome],
    discount_rate: float = 0.035,
    principle_checklist: dict[str, PrincipleStatus] | None = None,
) -> SROIReport:
    """SROI ratio, net present value and one-lever-at-a-time sensitivity.

    A principle the caller does not answer is reported as "not assessed".
    """
    def ratio(rows: list[SROIOutcome]) -> float:
        total = sum(_present_value(o, discount_rate) for o in rows)
        return total / total_investment_usd if total_investment_usd > 0 else 0.0

    pv_total = sum(_present_value(o, discount_rate) for o in outcomes)

    # Each lever raised by 20 percentage points (30% -> 50%), capped at 100%.
    sens: dict[str, float] = {}
    for lever, field in _LEVER_FIELDS.items():
        bumped = [
            o.model_copy(update={field: min(100.0, getattr(o, field) + SENSITIVITY_STEP_PP)}) for o in outcomes
        ]
        sens[f"sroi_{lever}_plus_20_percentage_points"] = round(ratio(bumped), 4)

    checklist: dict[str, PrincipleStatus] = {name: "not assessed" for name in SOCIAL_VALUE_PRINCIPLES}
    checklist.update(principle_checklist or {})
    return SROIReport(
        project_name=project_name,
        total_investment_usd=total_investment_usd,
        discount_rate=discount_rate,
        outcomes=outcomes,
        total_present_value_usd=round(pv_total, 2),
        sroi_ratio=round(ratio(outcomes), 4),
        net_present_value_usd=round(pv_total - total_investment_usd, 2),
        sensitivity=sens,
        principle_checklist=checklist,
    )


__all__ = ["SROIOutcome", "SROIReport", "compute_sroi"]
