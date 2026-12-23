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


def break_reason(a: dict[str, Any], b: dict[str, Any], *, need_who: bool = False) -> str:
    """Why two levels of one measure can't be compared, or "" when they can.

    The one rule for the LP report and the indicator page: units, populations
    and period types must match before any difference or percentage is computed.
    """
    (a_unit, a_who), (b_unit, b_who) = _basis(a), _basis(b)
    a_period, b_period = _period_key(a.get("period"))[0], _period_key(b.get("period"))[0]
    if not a_unit or not b_unit:
        return "unit missing"
    if a_unit != b_unit:
        return f"unit changed ({a_unit} vs {b_unit})"
    if need_who and not (a_who and b_who):
        return "stakeholder missing"
    if a_who != b_who:
        return f"stakeholder changed ({a_who or 'unspecified'} vs {b_who or 'unspecified'})"
    if a_period != b_period:
        return f"period basis changed ({a_period} vs {b_period})"
    return ""


_STATUS_KEYS = {
    "no actual yet": "rpt_st_no_actual", "no expected baseline": "rpt_st_no_expected", "unit missing": "rpt_st_no_unit",
    "stakeholder missing": "rpt_st_no_who", "reported period predates baseline": "rpt_st_predates",
    "missing P50": "rpt_st_no_p50", "non-positive baseline; no percentage": "rpt_st_no_pct",
    "expected range unavailable": "rpt_st_no_range", "below the expected range": "rpt_st_below",
    "above the expected range": "rpt_st_above", "within the expected range": "rpt_st_within",
    "measure changed": "rpt_st_measure_changed",
}
_CHANGED_KEYS = {"unit": "rpt_st_unit_changed", "stakeholder": "rpt_st_who_changed",
                 "period basis": "rpt_st_period_changed"}


def status_text(status: str, lang: str = "en") -> str:
    """A comparison status in the report language. The stored status stays English."""
    from impact_vision.impact.report_templates.design.strings import normalize_lang, translator

    if normalize_lang(lang) == "en" or not status:
        return status
    t = translator(lang)
    if status in _STATUS_KEYS:
        return t(_STATUS_KEYS[status])
    if match := re.fullmatch(r"(unit|stakeholder|period basis) changed \((.*) vs (.*)\)", status):
        return t(_CHANGED_KEYS[match[1]], a=match[2], b=match[3])
    if status.startswith("unclear or mixed periods"):
        return t("rpt_st_unclear_period")
    return status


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
            if reason := break_reason(exp, act, need_who=outcome == "people"):
                row["status"] = reason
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
EDITIONS = ("internal", "external")


def require_company(company_name: str) -> dict[str, Any]:
    """The pipeline entry, or an error naming the problem (a typo must not create a company)."""
    entry: dict[str, Any] | None = _store().get_pipeline_entry(company_name)
    if entry is None:
        raise ValueError(f"No company named {company_name!r} on record")
    return entry


def company_texts(company_name: str) -> list[dict[str, Any]]:
    """Every company-supplied text an external report could quote, with its review status."""
    from impact_vision.impact.annual_monitoring import adverse_results, variance_explanations
    from impact_vision.impact.text_review import review_of, status_of

    require_company(company_name)
    found = {f"variance {v['period']}": v["company_explanation"] for v in variance_explanations(company_name)}
    found |= {f"measure {r['period']}": r["measure"] for r in adverse_results(company_name)}
    found |= {r["field"]: r["text"] for r in lessons(company_name)}
    return [{"field": field, "text": text, "status": status_of(company_name, field, text),
             "reviewer": (review_of(company_name, field, text) or {}).get("reviewer", "")}
            for field, text in found.items() if text]


def add_lesson(company_name: str, text: str, *, author: str) -> None:
    """Record something the fund or company would do differently."""
    require_company(company_name)
    if not text.strip() or not author.strip():
        raise ValueError("A lesson needs a text and an author")
    add_event(company_name, "comment", author=author, text=text, target="lesson")


def lessons(company_name: str, *, timeline: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    from impact_vision.impact.text_review import status_of

    events = (timeline or {}).get("events") or _store().list_company_events(company_name)
    return [{"field": f"lesson {e['id']}", "text": e["text"], "author": e.get("author") or "",
             "at": e["created_at"], "status": status_of(company_name, f"lesson {e['id']}", e["text"])}
            for e in events if e["kind"] == "comment" and e.get("target") == "lesson" and str(e.get("text") or "").strip()]


def _survey_lines(company_name: str) -> list[dict[str, Any]]:
    """The headline of each saved survey. Suppressed figures were never stored."""
    from impact_vision.impact.survey_results import surveys_for

    return [{**{k: r.get(k) for k in ("title", "fieldwork", "as_of", "n", "response_rate", "sampling")},
             "measures": {m: x for m, x in r["overall"].items() if "value" in x}} for r in surveys_for(company_name)]


def review_company_text(company_name: str, field: str, reviewer: str, *, withdraw: bool = False) -> str:
    """Clear (or withdraw) the current wording of one text; returns the wording."""
    from impact_vision.impact.text_review import mark_reviewed, withdraw_review

    text = next((str(r["text"]) for r in company_texts(company_name) if r["field"] == field), "")
    if not text:
        raise ValueError(f"No text labelled {field!r} for {company_name}")
    if withdraw:
        withdraw_review(company_name, field, text)
    else:
        mark_reviewed(company_name, field, text, reviewer)
    return text


def _material_negatives(company_name: str) -> dict[str, Any]:
    """Material harms: what the company reported going wrong, then the sector screen.

    The screen comes from the latest due-diligence document. An annual results
    statement never describes controls, so it would make every control look absent.
    """
    from impact_vision.impact.annual_monitoring import adverse_results

    screen: dict[str, Any] = {}
    for a in _store().list_assessments_for(company_name):
        metadata = a.get("metadata") or {}
        block = metadata.get("negative_impacts") or {}
        actual = (metadata.get("expected_impact") or {}).get("basis") == "actual"
        if block.get("items") and not (actual and screen):
            screen = block
    return {
        "screened": bool(screen),
        "reported": adverse_results(company_name),
        "material": [{k: r.get(k) for k in ("id", "impact", "stakeholder", "score", "controlled", "evidence")}
                     for r in screen.get("items") or [] if r.get("band") == "high"],
    }


def _with_history(comparisons: list[dict[str, Any]], timeline: dict[str, Any]) -> list[dict[str, Any]]:
    """Attach what the latest actual replaced, and the comparable result of the period before it."""
    from impact_vision.impact.company_indicators import corrections

    log = [c for c in corrections(timeline["company"], timeline=timeline) if c["what"] == "figure"]
    out = []
    for cmp in comparisons:
        act, row = cmp["actual"], {**cmp, "restated": [], "prior": None}
        if act:
            row["restated"] = [{k: c[k] for k in ("old", "old_unit", "reason", "author", "at")} for c in log
                               if c["metric"] == f"model_{cmp['outcome']}"
                               and _period_key(c["period"]) == _period_key(act.get("period"))]
            earlier = [r for r in timeline["outcomes"] if r["record_kind"] == "actual" and r["outcome"] == act["outcome"]
                       and not break_reason(r, act, need_who=act["outcome"] == "people")
                       and _period_key(r["period"]) < _period_key(act["period"])]
            row["prior"], _ = _latest(earlier)
        out.append(row)
    return out


_PUBLIC_LEVEL = ("outcome", "unit", "stakeholder", "p10", "p50", "p90", "period")


def _external_company(row: dict[str, Any]) -> dict[str, Any]:
    """The outward projection of one company. An allowlist: a new internal field stays internal."""
    def level(record: dict[str, Any] | None) -> dict[str, Any] | None:
        if not record:
            return None
        return {**{k: record.get(k) for k in _PUBLIC_LEVEL}, "source_on_file": bool(record.get("source"))}

    out = {k: row[k] for k in ("company", "stage", "sector", "geography", "evidence_quality")}
    out["comparisons"] = [
        {**{k: c[k] for k in ("outcome", "unit", "status", "variance_pct", "expected_period_type",
                              "actual_period_type") if k in c},
         "expected": level(c["expected"]), "actual": level(c["actual"]), "prior": level(c["prior"]),
         "restated": [{**{k: r[k] for k in ("old", "old_unit", "at")},
                       "reason_on_file": bool(str(r["reason"] or "").strip())} for r in c["restated"]]}
        for c in row["comparisons"]]
    decision = row["ic_decision"]
    out["ic_decision"] = {k: decision[k] for k in ("kind", "created_at")} if decision else None
    out["variance"] = [
        {**{k: v[k] for k in ("outcome", "unit", "status", "variance_pct", "drivers", "period",
                              "outside_range", "explanation_status")},
         "company_explanation": v["company_explanation"] if v["explanation_status"] == "reviewed" else ""}
        for v in row["variance"]]
    neg = row["negatives"]
    out["negatives"] = {
        "screened": neg["screened"],
        "reported": [{**{k: r[k] for k in ("period", "change_pct", "measure_status")},
                      "measure": r["measure"] if r["measure_status"] == "reviewed" else ""} for r in neg["reported"]],
        "material": [{k: r[k] for k in ("impact", "stakeholder", "score", "controlled")} for r in neg["material"]],
    }
    out["surveys"] = row["surveys"]
    if "investor_share" in row:
        out["investor_share"] = row["investor_share"]
    out["lessons"] = [{"text": x["text"], "status": x["status"]} for x in row["lessons"] if x["status"] == "reviewed"]
    return out


def lp_report_view(fund_name: str = "Portfolio", *, edition: str = "internal", lang: str = "en",
                   show_investor_share: bool = False) -> dict[str, Any]:
    """Show all reported levels separately from matched-company variance.

    ``edition="external"`` leaves out reviewer and author names, source labels
    and every company-supplied text that nobody has reviewed. They are removed
    from the view itself, so no renderer or export can bring them back.
    ``show_investor_share`` adds each company's pro-rata factor; the investee
    total always comes first and fund totals are never pro-rated.
    """
    from impact_vision.impact.annual_monitoring import variance_explanations
    from impact_vision.impact.lp_self_check import self_check
    from impact_vision.impact.portfolio_rollup import investment_terms, investor_factor

    if edition not in EDITIONS:
        raise ValueError(f"edition must be one of {', '.join(EDITIONS)}")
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
                     "comparisons": _with_history(t["expected_vs_actual"], t), "ic_decision": t["ic_decision"],
                     "variance": variance_explanations(c["company"], timeline=t, lang=lang),
                     "negatives": _material_negatives(c["company"]), "surveys": _survey_lines(c["company"]),
                     "lessons": lessons(c["company"], timeline=t)})
        if show_investor_share:
            rows[-1]["investor_share"] = investor_factor(investment_terms(c["company"]))
    for agg in totals.values():
        if agg["matched"]:
            baseline = agg["expected_matched"]
            agg["variance_pct"] = round((agg["actual_matched"] - baseline) / baseline * 100)
    if edition == "external":
        rows = [_external_company(r) for r in rows]
    view = {"fund_name": fund_name, "as_of": date.today().isoformat(), "edition": edition, "lang": lang,
            "companies": rows, "show_investor_share": show_investor_share,
            "totals": list(totals.values()),
            "pipeline": sum(1 for c in all_companies if not c["portfolio"])}
    return {**view, "self_check": self_check(view)}


def render_lp_report(view: dict[str, Any], *, theme: str = "") -> str:
    from impact_vision.impact.ai_provenance import machine_marking, mark_html
    from impact_vision.impact.lp_self_check import self_check
    from impact_vision.impact.report_templates.decision_report import _env, design_css
    from impact_vision.impact.report_templates.design.strings import SECTOR_NAMES, normalize_lang, translator

    lang = normalize_lang(view.get("lang"))
    html = _env().get_template("lp_report.html.j2").render(
        v=view, gaps=self_check(view), css=design_css(), sig=display_level, t=translator(lang), lang=lang,
        st=lambda s: status_text(s, lang), loc=lambda s: localize_label(s, lang),
        sector=lambda s: SECTOR_NAMES.get(lang, {}).get(s, s),
        theme=theme if theme in {"light", "dark"} else "")
    return mark_html(html, machine_marking())


def localize_label(text: Any, lang: str) -> str:
    """A unit, stakeholder or generated phrase; "unit (stakeholder)" is translated part by part."""
    from impact_vision.impact.i18n_phrasebook import localize

    text = str(text or "")
    if match := re.fullmatch(r"(.+) \(([^()]+)\)", text):
        return f"{localize(match[1], lang)} ({localize(match[2], lang)})"
    return localize(text, lang)


def display_level(value: Any) -> str:
    """Two significant figures; a missing value is a dash, never a zero."""
    from impact_vision.impact.report_templates.decision_report import _sig

    if not _finite(value):
        return "—"
    if 0 < abs(value) < 0.1:
        return f"{value:.2g}"
    return ("-" if value < 0 else "") + _sig(abs(value))


__all__ = ["EDITIONS", "add_event", "add_lesson", "break_reason", "company_texts", "company_timeline",
           "diff_assessments", "diff_assessments_by_id", "exit_assessment", "lessons", "list_companies",
           "lp_report_view", "record_assessment", "render_lp_report", "require_company", "review_company_text",
           "set_stage", "status_text"]
