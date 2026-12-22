"""Deal scorecard / IC gate engine.

Configurable pass/fail evaluator for a deal against a fund's thesis. Used at
two points in the workflow:

  1. **Pre-IC screen**: block IC submission if the deal fails any gate.
  2. **Monitoring**: re-evaluate quarterly and flag drift.

Gates are read from `FundThesis.ic_gate` so each fund manager can tune
thresholds without touching code.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from impact_vision.impact.fund_thesis import FundThesis
from impact_vision.impact.models import Assessment

if TYPE_CHECKING:
    from impact_vision.impact.metric_import import ImportResult

FATALITIES_CHECK = "Annual worker fatalities (OI6525)"


def _fatalities_check(assessment: Assessment, limit: int, imported: ImportResult | None) -> GateCheck:
    """A reported count is not a rate, an estimate, or a bare number from the deck."""
    obs = imported.selected.get("OI6525") if imported else None
    # The general importer can retain a prior value when a later cell is blank.
    # For this safety criterion, require review rather than clear on stale data.
    unresolved = imported and any(
        w.get("metric_id") == "OI6525" and w.get("code") in {"invalid_value", "invalid_period", "missing_period"}
        for w in imported.warnings
    )
    if (obs and not unresolved and obs.metric_id == "OI6525" and obs.source and obs.row > 0
            and obs.period_key[0] in {"year", "fiscal year"}
            and 0 < obs.period_key[1] < datetime.now(timezone.utc).year
            and obs.unit.casefold() in {"case", "cases", "count", "counts", "fatality", "fatalities", "death", "deaths"}
            and type(obs.value) in {int, float} and 0 <= obs.value < 2**53 and int(obs.value) == obs.value
            and assessment.company.reported_metrics.get("OI6525") == obs.value):
        actual = int(obs.value)
        period = ("FY" if obs.period_key[0] == "fiscal year" else "") + str(obs.period_key[1])
        return GateCheck(name=FATALITIES_CHECK, status="fail" if actual > limit else "pass",
                         actual=actual, threshold=limit,
                         message=f"{FATALITIES_CHECK}: {actual} reported for {period}; fund maximum {limit}.")
    return GateCheck(name=FATALITIES_CHECK, status="fail", data_gap=True, threshold=limit,
                     message=f"{FATALITIES_CHECK}: need a reported count for a completed year (fund maximum {limit}).")


class TargetCondition(BaseModel):
    target_id: str
    metric_id: str
    baseline: float | None = None
    target_value: float
    by_period: str
    condition_kind: Literal["condition_precedent", "covenant", "aspiration"]
    linked_incentive: str | None = None


def gate_with_targets(deal, targets: list[TargetCondition]) -> dict:
    """Block a positive deal gate unless at least one binding impact target exists."""
    binding = [
        target for target in targets if target.condition_kind in {"condition_precedent", "covenant"}
    ]
    return {
        "deal": deal.model_dump(mode="json") if isinstance(deal, BaseModel) else deal,
        "verdict": "pass" if binding else "block",
        "targets_set_at_investment": bool(binding),
        "warning": "Aspiration-only or missing impact targets cannot satisfy the gate"
        if not binding
        else "",
        "monitoring_schedule": [
            {
                "target_id": target.target_id,
                "metric_id": target.metric_id.upper(),
                "due": target.by_period,
                "cadence": "quarterly",
            }
            for target in binding
        ],
        "evidence_graph_targets": [target.model_dump(mode="json") for target in targets],
    }


class GateCheck(BaseModel):
    name: str
    status: Literal["pass", "fail", "warn", "n/a"]
    actual: float | str | None = None
    threshold: float | str | None = None
    message: str = ""
    data_gap: bool = Field(
        default=False,
        description=(
            "True when a fail/warn reflects missing evidence (a score not backed by "
            "reported metrics, uncovered DD questions) rather than a negative finding."
        ),
    )


class DealScorecard(BaseModel):
    company: str
    fund: str
    overall_status: Literal["pass", "fail", "warn"]
    checks: list[GateCheck] = Field(default_factory=list)
    blocking_failures: list[str] = Field(default_factory=list)
    warnings_list: list[str] = Field(default_factory=list)
    recommendation: str = ""
    evidence_status: Literal["sufficient", "insufficient"] = Field(
        default="sufficient",
        description="'insufficient' when every blocking failure is a data gap.",
    )

    @property
    def display_status(self) -> str:
        """Status label for memos and UIs."""
        if self.overall_status == "fail" and self.evidence_status == "insufficient":
            return "INSUFFICIENT EVIDENCE"
        return self.overall_status.upper()


def greenwashing_finding_threshold() -> float:
    """Composite at which risk is a finding rather than a data gap (methodology YAML)."""
    from impact_vision.impact.greenwashing import finding_threshold

    return finding_threshold()


# Kept for importers; the live value comes from the methodology YAML.
GREENWASHING_FINDING_THRESHOLD = 60.0


def _grade_status(
    value: float, threshold: float, *, higher_is_better: bool
) -> Literal["pass", "fail", "warn"]:
    if higher_is_better:
        if value >= threshold:
            return "pass"
        if value >= threshold * 0.85:
            return "warn"
        return "fail"
    if value <= threshold:
        return "pass"
    if value <= threshold * 1.15:
        return "warn"
    return "fail"


def evaluate_deal(
    assessment: Assessment,
    thesis: FundThesis,
    *,
    dd_coverage_pct: float | None = None,
    greenwashing_score: float | None = None,
    exclusion_pass: bool | None = None,
    exclusion_detail: str = "",
    metric_import: ImportResult | None = None,
) -> DealScorecard:
    """Score a deal against the fund thesis IC gate.

    ``exclusion_detail`` says which exclusion was found and where; it becomes
    the failed check's message.

    Returns a `DealScorecard` with `overall_status` of:
      - `pass`: all blocking checks passed and no warns
      - `warn`: warnings only (no fails)
      - `fail`: at least one blocking failure
    """
    gate = thesis.ic_gate
    checks: list[GateCheck] = []
    fd = assessment.five_dimensions
    if not thesis.is_default and not thesis.is_example:
        limit = thesis.adverse_thresholds.worker_fatality_max_per_year
        if limit is not None:
            checks.append(_fatalities_check(assessment, limit, metric_import))

    # 5D overall
    if assessment.five_dimensions is not None:
        actual = float(assessment.five_dimensions.overall_score)
        st = _grade_status(actual, gate.min_5d_overall, higher_is_better=True)
        checks.append(
            GateCheck(
                name="5D overall score",
                status=st,
                actual=actual,
                threshold=gate.min_5d_overall,
                message=f"5D overall {actual} vs. min {gate.min_5d_overall}",
                data_gap=fd.overall_provenance != "evidence-based",
            )
        )

    # Top SDG score
    if assessment.sdg_alignments:
        top = max(assessment.sdg_alignments, key=lambda a: a.score)
        st = _grade_status(top.score, gate.min_top_sdg_score, higher_is_better=True)
        checks.append(
            GateCheck(
                name="Top SDG score",
                status=st,
                actual=top.score,
                threshold=gate.min_top_sdg_score,
                message=f"SDG {top.goal} ({top.goal_name}): {top.score} vs. min {gate.min_top_sdg_score}",
                data_gap=top.provenance != "evidence-based",
            )
        )

    # DD coverage
    if dd_coverage_pct is not None:
        st = _grade_status(dd_coverage_pct, gate.min_dd_coverage_pct, higher_is_better=True)
        checks.append(
            GateCheck(
                name="DD checklist coverage",
                status=st,
                actual=dd_coverage_pct,
                threshold=gate.min_dd_coverage_pct,
                message=f"{dd_coverage_pct:.1f}% covered vs. min {gate.min_dd_coverage_pct}%",
                # Uncovered DD questions are questions to ask, not findings.
                data_gap=True,
            )
        )

    # Greenwashing
    if greenwashing_score is not None:
        st = _grade_status(greenwashing_score, gate.max_greenwashing_score, higher_is_better=False)
        checks.append(
            GateCheck(
                name="Greenwashing risk",
                status=st,
                actual=greenwashing_score,
                threshold=gate.max_greenwashing_score,
                message=f"Risk {greenwashing_score:.1f} vs. max {gate.max_greenwashing_score}",
                # Below "High Risk" the score is driven by missing metrics;
                # at or above it, claims outrun evidence — a finding.
                data_gap=greenwashing_score < greenwashing_finding_threshold(),
            )
        )

    # Exclusion screen
    if exclusion_pass is not None and gate.exclusion_must_pass:
        checks.append(
            GateCheck(
                name="Exclusion screening",
                status="pass" if exclusion_pass else "fail",
                actual="pass" if exclusion_pass else "fail",
                threshold="must pass",
                message=(
                    "All exclusions cleared"
                    if exclusion_pass
                    else (exclusion_detail or "One or more exclusion criteria triggered")
                ),
            )
        )

    # Sector forbidden / required
    from impact_vision.tools.impact.common import normalize_sector

    sector_raw = (assessment.company.sector or "").strip()
    sector = sector_raw.lower()
    sector_norm = normalize_sector(sector_raw)

    def _sector_matches(target: str) -> bool:
        t = target.strip().lower()
        if not t or not sector:
            return False
        t_norm = normalize_sector(t)
        if t_norm and sector_norm and t_norm == sector_norm and t in {"fintech", "financial services", "healthcare",
                                                                      "health", "agriculture", "energy", "education",
                                                                      "water", "real estate", "manufacturing",
                                                                      "transport", "retail", "technology", "tourism",
                                                                      "waste management", "mining", "construction"}:
            return True
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", sector))

    if gate.forbidden_sectors:
        is_forbidden = any(_sector_matches(f) for f in gate.forbidden_sectors)
        checks.append(
            GateCheck(
                name="Forbidden sector check",
                status="fail" if is_forbidden else "pass",
                actual=sector,
                threshold=", ".join(gate.forbidden_sectors),
                message=(
                    "Sector matches the fund's forbidden list"
                    if is_forbidden
                    else "Sector not on the forbidden list"
                ),
            )
        )
    if gate.required_sectors:
        is_required = any(_sector_matches(r) for r in gate.required_sectors)
        checks.append(
            GateCheck(
                name="Required sector check",
                status="pass" if is_required else "fail",
                actual=sector,
                threshold=", ".join(gate.required_sectors),
                message=(
                    "Sector matches a required focus area"
                    if is_required
                    else "Sector outside fund's required focus areas"
                ),
            )
        )

    fails = [c.message for c in checks if c.status == "fail"]
    warns = [c.message for c in checks if c.status == "warn"]
    failed_checks = [c for c in checks if c.status == "fail"]
    evidence_status = (
        "insufficient" if failed_checks and all(c.data_gap for c in failed_checks) else "sufficient"
    )
    if fails and evidence_status == "insufficient":
        overall = "fail"
        rec = (
            "Not IC-ready: the failed checks reflect missing evidence, not negative findings. "
            "Collect the missing metrics and DD answers, then re-screen."
        )
    elif fails:
        overall = "fail"
        rec = "BLOCK IC submission. Resolve blocking failures and re-screen."
    elif warns:
        overall = "warn"
        rec = "Conditional IC: address the warnings before final approval."
    else:
        overall = "pass"
        rec = "All gates passed — eligible for IC submission."

    return DealScorecard(
        company=assessment.company.name or "Unnamed company",
        fund=thesis.name,
        overall_status=overall,
        checks=checks,
        blocking_failures=fails,
        warnings_list=warns,
        recommendation=rec,
        evidence_status=evidence_status,
    )


def render_scorecard_text(scorecard: DealScorecard) -> str:
    """Plain-text scorecard for CLI / IC memo embedding."""
    lines = [
        f"DEAL SCORECARD — {scorecard.company}",
        f"Fund: {scorecard.fund}",
        f"Overall: {scorecard.overall_status.upper()}",
        "",
        f"{'Check':<32} {'Status':<6} {'Actual':<12} {'Threshold':<12}",
        "-" * 72,
    ]
    for c in scorecard.checks:
        lines.append(f"{c.name:<32} {c.status:<6} {str(c.actual):<12} {str(c.threshold):<12}")
    lines.append("")
    lines.append("Recommendation: " + scorecard.recommendation)
    return "\n".join(lines)
