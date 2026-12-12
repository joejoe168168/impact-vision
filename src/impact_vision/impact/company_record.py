"""The company record: one company from pipeline to exit (roadmap v8 Wave 3).

Builds on the existing ``pipeline`` table (stages + transitions) and the
``assessments`` table, and adds what an investment team needs over time:

* **Expected vs actual.**  Pre-investment forecasts establish the baseline.
  Later forecasts are projections, not reported results. Only an explicit
  actuals assessment (e.g. annual monitoring) can supply a realised outcome.
  :func:`company_timeline` compares the latest actual with the expectation set
  at IC (Impact Frontiers performance-reporting norms: expected vs actual).
* **Collaboration.**  Comments, IC approvals / declines and corrections, each
  attributed and time-stamped (``company_events``), recorded as the human
  review that ISSA 5000 and the AI Act's editorial-responsibility route ask for.
* **Stages.**  ``sourcing → screening → dd_in_progress → ic_review → invested →
  monitoring → exited`` (or ``passed``), with every move logged.
"""
from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

from impact_vision.impact.models import PIPELINE_STAGES

PRE_INVESTMENT = {"sourcing", "screening", "dd_in_progress", "ic_review"}
POST_INVESTMENT = {"invested", "monitoring", "exited"}
EVENT_KINDS = {"comment", "approval", "decline", "correction", "stage"}


def _store():  # type: ignore[no-untyped-def]
    from impact_vision.impact.storage import get_assessment_store

    return get_assessment_store()


def validate_pipeline_stage(stage: str) -> None:
    if stage not in PIPELINE_STAGES:
        raise ValueError(f"Unknown stage {stage!r}; use one of {', '.join(PIPELINE_STAGES)}")


def record_assessment(
    bundle: Any, assessment_id: str = "", *, period: str = "", stage: str = "", source_label: str = ""
) -> dict[str, Any]:
    """File an assessment on the company record.

    Without an explicit stage, preserve the existing stage or start at
    ``screening``. Only the actuals scorer sets ``basis="actual"``; changing
    stage alone must not turn a forecast into an observed result.
    """
    if stage:
        validate_pipeline_stage(stage)
    store = _store()
    company = bundle.company
    name = company.name
    entry = store.get_pipeline_entry(name)
    if entry is None:
        store.upsert_pipeline_entry(name, pipeline_stage=stage or "screening", sector=company.sector,
                                    geography=company.geography)
        entry = store.get_pipeline_entry(name) or {}
    elif stage and stage != entry.get("pipeline_stage"):
        store.transition_stage(name, stage, actor="impact-vision", rationale="set with assessment")
        entry = store.get_pipeline_entry(name) or entry
    current_stage = str(entry.get("pipeline_stage") or "screening")
    block = bundle.report_data.get("expected_impact") or {}
    kind = "expected"
    if current_stage in POST_INVESTMENT:
        kind = "actual" if block.get("basis") == "actual" else "projection"
    eq = (block.get("evidence_quality") or {}).get("score")
    when = str(bundle.report_data.get("generated_at", ""))[:4]
    for o in block.get("outcomes") or []:
        reach = next((f["median"] for f in o.get("factors", []) if f["name"] in {"Reach", "Tonnes per year"}), None)
        store.add_outcome_record(name, {
            "assessment_id": assessment_id, "record_kind": kind, "outcome": o["kind"], "unit": o["unit"],
            "stakeholder": o.get("stakeholder", ""), "reach": reach, "p10": o["p10"], "p50": o["p50"],
            "p90": o["p90"], "evidence_quality": eq, "period": period or when, "stage": current_stage,
            "source": source_label or bundle.source_label,
        })
    return {"company": name, "stage": current_stage, "record_kind": kind}


def set_stage(company_name: str, stage: str, *, actor: str = "", rationale: str = "") -> dict[str, Any]:
    validate_pipeline_stage(stage)
    store = _store()
    if store.get_pipeline_entry(company_name) is None:
        store.upsert_pipeline_entry(company_name, pipeline_stage=stage)
    else:
        store.transition_stage(company_name, stage, actor=actor, rationale=rationale)
    store.add_company_event(company_name, "stage", author=actor, target=stage, text=rationale)
    return company_timeline(company_name)


def add_event(company_name: str, kind: str, *, author: str = "", text: str = "", target: str = "",
              assessment_id: str = "") -> dict[str, Any]:
    if kind not in EVENT_KINDS - {"stage"}:
        raise ValueError("kind must be one of comment, approval, decline, correction")
    if kind in {"approval", "decline"} and not author.strip():
        raise ValueError("An IC approval or decline needs the reviewer's name")
    _store().add_company_event(company_name, kind, author=author.strip(), text=text.strip(), target=target,
                               assessment_id=assessment_id)
    return company_timeline(company_name)


def _period_key(value: Any) -> tuple[str, int]:
    """Order only recognised periods of the same kind; FY need not be calendar year."""
    label = str(value or "").strip().upper()
    if match := re.fullmatch(r"(FY\s*)?([1-9][0-9]{3})", label):
        return ("fiscal year" if match[1] else "year", int(match[2]))
    if match := re.fullmatch(r"(Q[1-4]|H[12])[ -]?([1-9][0-9]{3})", label):
        label = f"{match[2]}-{match[1]}"
    if match := re.fullmatch(r"([1-9][0-9]{3})[ -]?(Q[1-4]|H[12])", label):
        return ("quarter" if match[2][0] == "Q" else "half-year", int(match[1]) * 10 + int(match[2][1]))
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}(-[0-9]{2})?", label):
        month = len(label) == 7
        try:
            return ("month" if month else "date", date.fromisoformat(label + ("-01" if month else "")).toordinal())
        except ValueError:
            pass  # E.g. 2025-02-29 is not a date.
    return "", 0


def _latest(records: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, str]:
    """Input is in filing order. Later revisions win only within the same period."""
    if not records:
        return None, ""
    keys = [_period_key(r.get("period")) for r in records]
    if not keys[0][0] or any(kind != keys[0][0] for kind, _ in keys):
        return records[-1], ""  # Show the last filing, but do not silently compare or sum it.
    last = max(range(len(keys)), key=lambda i: (keys[i][1], i))
    return records[last], keys[last][0]


def _basis(record: dict[str, Any]) -> tuple[str, str]:
    # Preserve SI prefixes (MW and mW are not interchangeable).
    unit = " ".join((record.get("unit") or "").split())
    who = " ".join((record.get("stakeholder") or "").casefold().split())
    if record["outcome"] == "climate" and who == unit.casefold():
        who = ""  # The climate scorer repeats its unit in the stakeholder field.
    return unit, who


def _finite(value: Any) -> bool:
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def _comparison(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep each latest level visible but calculate variance only on comparable pairs."""
    rows = []
    for outcome in ("people", "climate"):
        selected = [r for r in records if r["outcome"] == outcome]
        exp, exp_period = _latest([r for r in selected if r["record_kind"] == "expected"])
        act, act_period = _latest([r for r in selected if r["record_kind"] == "actual"])
        if not exp and not act:
            continue
        units = list(dict.fromkeys(_basis(r)[0] or "unknown unit" for r in (exp, act) if r))
        row: dict[str, Any] = {"outcome": outcome, "unit": " → ".join(units), "expected": exp, "actual": act,
                               "expected_period_type": exp_period, "actual_period_type": act_period}
        if (exp and not exp_period) or (act and not act_period):
            affected = [s for s in ("expected", "actual") if row[s] and not row[f"{s}_period_type"]]
            row["status"] = f"unclear or mixed periods ({' and '.join(affected)}); last filing shown, not summed"
        elif not act:
            row["status"] = "no actual yet"
        elif not exp:
            row["status"] = "no expected baseline"
        else:
            exp_unit, exp_who = _basis(exp)
            act_unit, act_who = _basis(act)
            if not exp_unit or not act_unit:
                row["status"] = "unit missing"
            elif exp_unit != act_unit:
                row["status"] = f"unit changed ({exp_unit} vs {act_unit})"
            elif outcome == "people" and not (exp_who and act_who):
                row["status"] = "stakeholder missing"
            elif exp_who != act_who:
                row["status"] = f"stakeholder changed ({exp_who or 'unspecified'} vs {act_who or 'unspecified'})"
            elif exp_period != act_period:
                row["status"] = f"period basis changed ({exp_period} vs {act_period})"
            elif _period_key(act["period"]) < _period_key(exp["period"]):
                row["status"] = "reported period predates baseline"
            elif not _finite(exp.get("p50")) or not _finite(act.get("p50")):
                row["status"] = "missing P50"
            elif exp["p50"] <= 0:
                row["status"] = "non-positive baseline; no percentage"
            else:
                row["variance_pct"] = round((act["p50"] - exp["p50"]) / exp["p50"] * 100)
                if not _finite(exp.get("p10")) or not _finite(exp.get("p90")):
                    row["status"] = "expected range unavailable"
                elif act["p50"] < exp["p10"]:
                    row["status"] = "below the expected range"
                elif act["p50"] > exp["p90"]:
                    row["status"] = "above the expected range"
                else:
                    row["status"] = "within the expected range"
        rows.append(row)
    return rows


def company_timeline(company_name: str) -> dict[str, Any]:
    """Everything on file for one company, oldest first."""
    store = _store()
    entry = store.get_pipeline_entry(company_name) or {}
    assessments = []
    forecast_ids: set[str] = set()
    for a in store.list_assessments_for(company_name):
        metadata = a.get("metadata") or {}
        summary = metadata.get("summary") or {}
        block = metadata.get("expected_impact") or {}
        if isinstance(block, dict) and block.get("outcomes") and block.get("basis") != "actual":
            forecast_ids.add(str(a["id"]))
        assessments.append({
            "id": str(a.get("id", "")), "created_at": a.get("created_at", ""),
            "source": metadata.get("source", ""), "gate": summary.get("gate"),
            "evidence_quality": summary.get("evidence_quality"), "expected_impact": summary.get("expected_impact"),
        })
    records = store.list_outcome_records(company_name)
    # Older releases filed every invested-stage deck as actual. Correct that
    # interpretation for linked forecasts without rewriting the source record.
    for record in records:
        if record["record_kind"] == "actual" and record["assessment_id"] in forecast_ids:
            record["record_kind"] = "projection"
    events = store.list_company_events(company_name)
    approvals = [e for e in events if e["kind"] in {"approval", "decline"}]
    return {
        "company": company_name,
        "stage": entry.get("pipeline_stage", ""),
        "sector": entry.get("sector", ""),
        "geography": entry.get("geography", ""),
        "stages": list(PIPELINE_STAGES),
        "transitions": store.get_transitions(company_name),
        "assessments": assessments,
        "latest_diff": diff_assessments_by_id(assessments[-2]["id"], assessments[-1]["id"]) if len(assessments) >= 2 else None,
        "outcomes": records,
        "expected_vs_actual": _comparison(records),
        "events": events,
        "ic_decision": approvals[-1] if approvals else None,
    }


def diff_assessments(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """What changed between two assessments of the same company (F4)."""
    prev_meta = previous.get("metadata") or previous
    curr_meta = current.get("metadata") or current
    prev_sum = prev_meta.get("summary") or {}
    curr_sum = curr_meta.get("summary") or {}
    prev_ei = prev_sum.get("expected_impact") or (
        {"p50": prev_sum.get("expected_impact_p50"), "unit": prev_sum.get("unit", "")}
        if prev_sum.get("expected_impact_p50") is not None
        else {}
    )
    curr_ei = curr_sum.get("expected_impact") or (
        {"p50": curr_sum.get("expected_impact_p50"), "unit": curr_sum.get("unit", "")}
        if curr_sum.get("expected_impact_p50") is not None
        else {}
    )
    from_unit = prev_ei.get("unit") or ""
    to_unit = curr_ei.get("unit") or ""
    p50_delta = None
    if prev_ei.get("p50") is not None and curr_ei.get("p50") is not None and from_unit == to_unit:
        p50_delta = round(float(curr_ei["p50"]) - float(prev_ei["p50"]), 2)
    eq_prev = prev_sum.get("evidence_quality")
    eq_curr = curr_sum.get("evidence_quality")
    eq_delta = (round(float(eq_curr) - float(eq_prev), 1)
                if isinstance(eq_prev, (int, float)) and isinstance(eq_curr, (int, float)) else None)

    def _claim_set(meta: dict[str, Any]) -> dict[str, str]:
        out: dict[str, str] = {}
        for c in meta.get("impact_claims") or []:
            txt = str(c.get("text") if isinstance(c, dict) else getattr(c, "text", "")).strip()
            if txt:
                out[" ".join(txt.lower().split())] = txt
        return out

    prev_claims, curr_claims = _claim_set(prev_meta), _claim_set(curr_meta)
    prev_metrics = (previous.get("company") or {}).get("reported_metrics") or {}
    curr_metrics = (current.get("company") or {}).get("reported_metrics") or {}
    changed_metrics = {
        k: {"from": prev_metrics.get(k), "to": curr_metrics.get(k)}
        for k in sorted(set(prev_metrics) | set(curr_metrics))
        if prev_metrics.get(k) != curr_metrics.get(k)
    }
    return {
        "previous_id": str(previous.get("id", "")),
        "current_id": str(current.get("id", "")),
        "gate": {"from": prev_sum.get("gate"), "to": curr_sum.get("gate"),
                 "changed": prev_sum.get("gate") != curr_sum.get("gate")},
        "expected_impact_p50": {"from": prev_ei.get("p50"), "to": curr_ei.get("p50"),
                                "from_unit": from_unit, "to_unit": to_unit,
                                "unit": to_unit if from_unit == to_unit else "", "delta": p50_delta},
        "evidence_quality": {"from": eq_prev, "to": eq_curr, "delta": eq_delta},
        "claims_added": [curr_claims[k] for k in curr_claims if k not in prev_claims],
        "claims_removed": [prev_claims[k] for k in prev_claims if k not in curr_claims],
        "metrics_changed": changed_metrics,
    }


def diff_assessments_by_id(previous_id: str, current_id: str) -> dict[str, Any] | None:
    store = _store()
    prev = store.get_assessment_by_id(previous_id)
    curr = store.get_assessment_by_id(current_id)
    if not prev or not curr:
        return None
    return diff_assessments(prev, curr)


def list_companies() -> list[dict[str, Any]]:
    """Pipeline and portfolio in one list, with each company's latest numbers."""
    store = _store()
    out = []
    for entry in store.list_pipeline(limit=500):
        name = entry["company_name"]
        latest = (store.list_assessments_for(name) or [None])[-1]
        summary = ((latest or {}).get("metadata") or {}).get("summary") or {}
        out.append({
            "company": name, "stage": entry.get("pipeline_stage", ""),
            "portfolio": entry.get("pipeline_stage") in POST_INVESTMENT,
            "sector": entry.get("sector", ""), "geography": entry.get("geography", ""),
            "gate": summary.get("gate"), "expected_impact": summary.get("expected_impact"),
            "evidence_quality": summary.get("evidence_quality"), "updated_at": entry.get("updated_at", ""),
        })
    return out


# ------------------------------------------------------------------ exit (W3.6)
_NEG_CATEGORY = {"labour": "supply_chain", "supply": "supply_chain", "data": "governance", "pollution": "climate",
                 "carbon": "climate", "emission": "climate", "water": "climate", "overindebt": "stakeholder",
                 "pricing": "stakeholder", "access": "stakeholder", "displacement": "stakeholder",
                 "safety": "stakeholder", "quality": "stakeholder", "waste": "climate"}


def exit_assessment(company_name: str, *, exit_date: str = "") -> dict[str, Any]:
    """OPIM Principle 7 residual-impact score, pre-filled from the company record."""
    from impact_vision.impact.exit_impact import (
        ExitDurabilityRisk,
        PostExitFollowUp,
        build_exit_plan,
        score_exit_impact,
    )
    from impact_vision.impact.models import Company, ImpactClaim

    store = _store()
    history = store.list_assessments_for(company_name)
    if not history:
        raise ValueError(f"No assessments on record for {company_name!r}")
    latest = history[-1]
    meta = latest.get("metadata") or {}
    company = Company(**{k: v for k, v in (latest.get("company") or {}).items() if k in Company.model_fields})
    claims = [ImpactClaim(**{k: v for k, v in c.items() if k in ImpactClaim.model_fields})
              for c in meta.get("impact_claims") or [] if isinstance(c, dict)]
    risks: list[ExitDurabilityRisk] = []
    for i, r in enumerate((meta.get("negative_impacts") or {}).get("items", [])):
        if r.get("band") == "low":
            continue
        category = next((v for k, v in _NEG_CATEGORY.items() if k in r["id"]), "stakeholder")
        risks.append(ExitDurabilityRisk(
            risk_id=f"neg-{i}", category=category, description=r["impact"],  # type: ignore[arg-type]
            likelihood="possible" if r.get("controlled") else "likely",
            severity="major" if r.get("severity", 1) >= 3 else "moderate",
            mitigation="; ".join(r.get("evidence") or []), accepted=bool(r.get("controlled"))))
    timeline = company_timeline(company_name)
    for row in timeline["expected_vs_actual"]:
        if "below" in (row.get("status") or ""):
            risks.append(ExitDurabilityRisk(
                risk_id=f"under-{row['outcome']}", category="commercial",
                description=f"{row['outcome']} impact is {row['status']} ({row.get('variance_pct')}% vs IC)",
                likelihood="likely", severity="major"))
    metric_ids = sorted((company.reported_metrics or {}).keys())[:5]
    follow_ups = [PostExitFollowUp(follow_up_id=f"fu-{m}", description=f"Collect reported metrics at {m}",
                                   period=m, metric_ids=metric_ids) for m in ("12m", "24m", "36m")]
    plan = build_exit_plan(company=company, exit_date=exit_date, risks=risks, follow_ups=follow_ups,
                           claims=claims)
    score = score_exit_impact(plan)
    store.add_company_event(company_name, "comment", author="impact-vision", target="exit",
                            text=f"Exit assessment: residual impact {score.residual_score}/100 ({score.band}).")
    return {"company": company_name, "score": score.model_dump(mode="json"),
            "risks": [r.model_dump(mode="json") for r in risks],
            "follow_ups": [f.model_dump(mode="json") for f in follow_ups]}


# ------------------------------------------------------------- LP report (W3.6)
def lp_report_view(fund_name: str = "Portfolio") -> dict[str, Any]:
    """Show all reported levels separately from matched-company variance."""
    all_companies = list_companies()
    rows = []
    totals: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for c in all_companies:
        if not c["portfolio"]:
            continue
        t = company_timeline(c["company"])
        for cmp in t["expected_vs_actual"]:
            # A change in stakeholder or unit must not move the actual into the
            # baseline's bucket. Both levels remain visible under their own labels.
            for side in ("expected", "actual"):
                record, cadence = cmp[side], cmp[f"{side}_period_type"]
                if not record or not cadence or not _finite(record.get("p50")):
                    continue
                unit, who = _basis(record)
                if not unit or (cmp["outcome"] == "people" and not who):
                    continue
                key = (cmp["outcome"], unit, who, cadence)
                agg = totals.setdefault(key, {
                    "unit": f"{unit} ({who})" if who and who != "people" else unit,
                    "outcome": cmp["outcome"], "period_type": cadence,
                    "expected": 0.0, "actual": 0.0, "expected_count": 0, "reporting": 0,
                    "expected_matched": 0.0, "actual_matched": 0.0, "matched": 0, "variance_pct": None,
                })
                agg[side] += record["p50"]
                agg["reporting" if side == "actual" else "expected_count"] += 1
                if cmp.get("variance_pct") is not None:
                    agg[f"{side}_matched"] += record["p50"]
                    if side == "actual":
                        agg["matched"] += 1
        rows.append({"company": c["company"], "stage": c["stage"], "sector": c["sector"],
                     "geography": c["geography"], "evidence_quality": c["evidence_quality"],
                     "comparisons": t["expected_vs_actual"], "ic_decision": t["ic_decision"]})
    for agg in totals.values():
        if agg["matched"]:
            baseline = agg["expected_matched"]
            agg["variance_pct"] = round((agg["actual_matched"] - baseline) / baseline * 100)
    return {"fund_name": fund_name, "as_of": date.today().isoformat(), "companies": rows,
            "totals": list(totals.values()),
            "pipeline": sum(1 for c in all_companies if not c["portfolio"])}


def render_lp_report(view: dict[str, Any], *, theme: str = "") -> str:
    from impact_vision.impact.ai_provenance import machine_marking, mark_html
    from impact_vision.impact.report_templates.decision_report import _env, _sig, design_css

    def display(value: Any) -> str:
        if not _finite(value):
            return "—"
        if 0 < abs(value) < 0.1:
            return f"{value:.2g}"
        return ("-" if value < 0 else "") + _sig(abs(value))

    html = _env().get_template("lp_report.html.j2").render(
        v=view, css=design_css(), sig=display, theme=theme if theme in {"light", "dark"} else "")
    return mark_html(html, machine_marking())


__all__ = ["add_event", "company_timeline", "diff_assessments", "diff_assessments_by_id",
           "exit_assessment", "list_companies", "lp_report_view", "record_assessment",
           "render_lp_report", "set_stage"]
