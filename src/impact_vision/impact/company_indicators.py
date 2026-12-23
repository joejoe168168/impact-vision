"""One company's indicators over time, and every correction to a filed figure.

Figures come from three places and are never merged into a new number:

* the annual results request (``annual_monitoring``): reach, depth, tonnes and
  the VSME datapoints, including answers left blank;
* the company record (``company_record``): the modelled P50 per outcome, and
  reach or tonnes filed without a request;
* figures and definitions the team files here with :func:`file_figure` and
  :func:`define_indicator`.

A series breaks wherever the unit, population, measure or period type changes
(``company_record.break_reason``, the rule the LP report uses). Nothing is
compared across a break. A filing never replaces another: a different figure for
the same period is a *restatement*, listed by :func:`corrections` with the old
value, the new value, the reason and the author. Rows stored before 0.31 take
part as they are; their restatements show "no reason recorded".
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timezone
from typing import Any

from impact_vision.impact.company_record import (
    EDITIONS,
    _finite,
    _period_key,
    break_reason,
    company_timeline,
    require_company,
)

DEFINITION, FILING = "indicator_definition", "indicator_filing"
EVIDENCE = ("estimate", "records", "before_after", "comparison", "third_party")
SCORED = {"reach": "people", "tco2e": "climate", "depth_pct": "people"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}")
_MAX_GAP_ROWS = 30


def _store() -> Any:
    from impact_vision.impact.state_store import get_state_store

    return get_state_store()


def _rows(kind: str, company: str) -> list[dict[str, Any]]:
    store = _store()
    found = [r for k in store.keys("default", kind) if (r := store.get("default", kind, k))]
    return [r for r in found if r["company"] == company]


def _same_period(period: str) -> tuple[str, Any]:
    kind, number = _period_key(period)
    return (kind, number) if kind else ("", str(period or "").strip().casefold())


def _as_record(item: dict[str, Any]) -> dict[str, Any]:
    return {"outcome": "metric", "unit": item.get("unit"), "stakeholder": item.get("population"),
            "period": item.get("period")}


def series_break(a: dict[str, Any], b: dict[str, Any]) -> str:
    """The LP report's comparability rule, plus a change in what was measured."""
    reason = break_reason(_as_record(a), _as_record(b))
    if not reason and (a.get("measure") or "").casefold() != (b.get("measure") or "").casefold():
        return "measure changed"
    return reason


# ------------------------------------------------------------------- collecting


def _annual(company: str) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], set[str]]:
    from impact_vision.impact.annual_monitoring import annual_submissions, number_or_none, vsme_datapoints

    definitions: dict[str, dict[str, Any]] = {}
    figures: list[dict[str, Any]] = []
    filed_by_request: set[str] = set()
    vsme = {dp["id"]: dp for dp in vsme_datapoints()}
    for s in annual_submissions(company):
        filed_by_request.add(s["assessment_id"])
        answers = s["answers"]
        for metric in s["asked"]:
            if metric not in SCORED and metric not in vsme:
                continue
            scored = metric in SCORED
            unit = {"reach": "count", "tco2e": "tCO2e", "depth_pct": "%"}.get(metric) or vsme[metric]["unit"]
            definitions.setdefault(metric, {"label": vsme[metric]["label"] if metric in vsme else "", "unit": unit})
            value = number_or_none(answers, metric)
            checks = [c for c in s["checks"] if c.get("question") == metric]
            figures.append({
                "metric": metric, "period": s["period"], "value": value, "unit": unit,
                "population": s["stakeholder"] if metric in {"reach", "depth_pct"} else "",
                "measure": str(answers.get("depth_measure") or "").strip() if metric == "depth_pct" else "",
                "source": f"Annual monitoring {s['period']}", "owner": s["submitted_by"],
                "evidence": str(answers.get("evidence") or "") if scored and value is not None else "",
                "verified": scored and str(answers.get("verified", "")).lower() in {"1", "true", "on", "yes"},
                "at": s["submitted_at"], "author": s["submitted_by"], "checks": checks,
                "reason": "; ".join(c["reason"] for c in checks if "restated" in c.get("codes", [])),
                "assessment_id": s["assessment_id"],
            })
    return definitions, figures, filed_by_request - {""}


def _from_record(timeline: dict[str, Any], annual: list[dict[str, Any]], requested: set[str]
                 ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    definitions: dict[str, dict[str, Any]] = {}
    figures: list[dict[str, Any]] = []
    for cmp in timeline["expected_vs_actual"]:
        exp, people = cmp["expected"], cmp["outcome"] == "people"
        model, volume = f"model_{cmp['outcome']}", "reach" if people else "tco2e"
        definitions[model] = {"modelled": True}
        if exp:
            who = (exp.get("stakeholder") or "") if people else ""
            plan = {"period": exp.get("period") or "", "population": who, "plan": True}
            definitions[model]["target"] = {**plan, "value": exp.get("p50"), "unit": exp.get("unit") or ""}
            if exp.get("reach") is not None:
                definitions[volume] = {"target": {**plan, "value": exp["reach"],
                                                  "unit": "count" if people else "tCO2e"}}
    reasons: dict[str, list[str]] = {}
    authors: dict[str, str] = {}
    for f in annual:
        authors[f["assessment_id"]] = f["author"]
        if f["reason"] and f["metric"] in SCORED:
            reasons.setdefault(f["assessment_id"], []).append(f["reason"])
    for r in timeline["outcomes"]:
        if r["record_kind"] != "actual":
            continue
        people, linked = r["outcome"] == "people", str(r.get("assessment_id") or "")
        base = {"period": r.get("period") or "", "population": (r.get("stakeholder") or "") if people else "",
                "measure": "", "source": r.get("source") or "", "owner": authors.get(linked, ""),
                "verified": False, "at": r.get("created_at") or "", "author": authors.get(linked, ""), "checks": [],
                "reason": "; ".join(dict.fromkeys(reasons.get(linked, []))), "assessment_id": linked}
        score = r.get("evidence_quality")
        figures.append({**base, "metric": f"model_{r['outcome']}", "value": r.get("p50"), "unit": r.get("unit") or "",
                        "evidence": "", "evidence_score": round(score) if _finite(score) else None})
        if linked not in requested and r.get("reach") is not None:
            figures.append({**base, "metric": "reach" if people else "tco2e", "value": r["reach"],
                            "unit": "count" if people else "tCO2e", "evidence": ""})
    return definitions, figures


def _collect(company: str, timeline: dict[str, Any] | None = None
             ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    timeline = timeline or company_timeline(company)
    definitions, annual, requested = _annual(company)
    more, recorded = _from_record(timeline, annual, requested)
    for metric, found in more.items():
        definitions[metric] = {**definitions.get(metric, {}), **found}
    filed = _rows(FILING, company)
    for f in filed:
        definitions.setdefault(f["metric"], {"unit": f["unit"]})
    for d in _rows(DEFINITION, company):
        own = {k: v for k, v in d.items() if v not in ("", None)}
        definitions[d["metric"]] = {**definitions.get(d["metric"], {}), **own}
    figures = sorted([*annual, *recorded, *filed], key=lambda f: str(f["at"]))
    # A restatement with no reason of its own can be explained later on the record.
    for f in figures:
        if not f["reason"]:
            note = next((e for e in timeline["events"] if e["kind"] == "correction" and e.get("text")
                         and e.get("target") == f"restated {f['metric']} {f['period']}"
                         and str(e["created_at"]) >= str(f["at"])), None)
            if note:
                f["reason"], f["author"] = note["text"], note.get("author") or f["author"]
    return definitions, figures, timeline


# ------------------------------------------------------------------ corrections


def _restated(earlier: dict[str, Any], later: dict[str, Any]) -> bool:
    if earlier["value"] is None:
        return False  # A late first report isn't a correction.
    return bool(earlier["value"] != later["value"] or series_break(earlier, later))


def _chains(figures: list[dict[str, Any]]) -> dict[tuple[str, tuple[str, Any]], list[dict[str, Any]]]:
    chains: dict[tuple[str, tuple[str, Any]], list[dict[str, Any]]] = {}
    for f in figures:
        chains.setdefault((f["metric"], _same_period(f["period"])), []).append(f)
    return chains


def corrections(company: str, *, timeline: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Every changed figure, target or baseline: old value, new value, reason, author. Oldest first."""
    definitions, figures, _ = _collect(company, timeline)
    out = []
    for (metric, _period), chain in _chains(figures).items():
        for old, new in zip(chain, chain[1:]):
            if _restated(old, new):
                out.append({"metric": metric, "label": definitions.get(metric, {}).get("label", ""), "what": "figure",
                            "period": new["period"], "old": old["value"], "new": new["value"],
                            "old_unit": old["unit"], "new_unit": new["unit"], "reason": new["reason"],
                            "author": new["author"], "at": new["at"]})
    for metric, d in definitions.items():
        for c in d.get("changes") or []:
            out.append({**c, "metric": metric, "label": d.get("label", "")})
    return sorted(out, key=lambda c: str(c["at"]))


def explain_correction(company: str, metric: str, period: str, *, reason: str, author: str) -> None:
    """Add the missing reason to a restatement that is already on file."""
    from impact_vision.impact.company_record import add_event

    require_company(company)
    if not reason.strip() or not author.strip():
        raise ValueError("A correction needs a reason and an author")
    match = [c for c in corrections(company)
             if c["what"] == "figure" and c["metric"] == metric and _same_period(c["period"]) == _same_period(period)]
    if not match:
        raise ValueError(f"No restated figure for {metric} in {period}")
    if match[-1]["reason"]:
        raise ValueError(f"The latest correction to {metric} in {period} already has a reason")
    add_event(company, "correction", author=author, text=reason, target=f"restated {metric} {match[-1]['period']}")


# ----------------------------------------------------------------------- filing


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _level(value: float | None, period: str, name: str) -> dict[str, Any] | None:
    if value is None:
        return None
    if not _finite(value):
        raise ValueError(f"The {name} must be a finite number")
    if not _period_key(period)[0]:
        raise ValueError(f"Give the {name} period as YYYY, FY2026, 2026-Q1, 2026-H1 or an ISO date")
    return {"value": value, "period": period.strip()}


def define_indicator(company: str, metric: str, *, label: str = "", unit: str = "", population: str = "",
                     baseline: float | None = None, baseline_period: str = "", target: float | None = None,
                     target_period: str = "", owner: str = "", reason: str = "", author: str = "") -> dict[str, Any]:
    """Set or amend an indicator. Omitted fields keep their value.

    Moving a baseline or target changes every gap on the page, so it needs a
    reason and an author and is kept in the correction log.
    """
    require_company(company)
    if not _ID.fullmatch(metric):
        raise ValueError("The indicator ID may use letters, digits, '.', '_' and '-' (60 characters)")
    key = f"{company}|{metric}"
    old = _store().get("default", DEFINITION, key) or {}
    current = _collect(company)[0].get(metric, {})
    new = {**old, "company": company, "metric": metric}
    for name, value in (("label", label), ("unit", unit), ("population", population), ("owner", owner)):
        if value.strip():
            new[name] = value.strip()
    if not (new.get("unit") or current.get("unit")):
        raise ValueError("A new indicator needs a unit")
    changes = list(old.get("changes") or [])
    for name, level in (("baseline", _level(baseline, baseline_period, "baseline")),
                        ("target", _level(target, target_period, "target"))):
        if level is None:
            continue
        level["unit"] = new.get("unit") or current.get("unit") or ""
        level["population"] = new.get("population") or current.get("population") or ""
        before = current.get(name)
        if before and any(before.get(k) != level[k] for k in ("value", "period", "unit", "population")):
            if not reason.strip() or not author.strip():
                raise ValueError(f"The {name} is already {before['value']:,g} for {before['period']}. "
                                 "Changing it needs a reason and an author")
            changes.append({"what": name, "period": level["period"], "old": before["value"], "new": level["value"],
                            "old_unit": before.get("unit", ""), "new_unit": level["unit"], "reason": reason.strip(),
                            "author": author.strip(), "at": _now()})
        new[name] = level
    new["changes"] = changes
    _store().put("default", DEFINITION, key, new)
    return new


def file_figure(company: str, metric: str, value: float, period: str, *, unit: str = "", population: str = "",
                source: str = "", owner: str = "", evidence: str = "", reason: str = "",
                author: str = "", confirm: bool = False) -> dict[str, Any]:
    """File one reported figure. The earlier filing for the period stays on record.

    A figure that looks unusual next to the period before it or its target needs
    ``confirm=True`` and a reason. It is filed as given, never adjusted.
    """
    require_company(company)
    if not _ID.fullmatch(metric) or metric.startswith("model_"):
        raise ValueError(f"{metric!r} isn't an indicator you can file")
    if not _finite(value):
        raise ValueError("The value must be a finite number. Leave a period unfiled when there is no figure")
    if not _period_key(period)[0]:
        raise ValueError("Give the period as YYYY, FY2026, 2026-Q1, 2026-H1 or an ISO date")
    if evidence and evidence not in EVIDENCE:
        raise ValueError(f"evidence must be one of {', '.join(EVIDENCE)}")
    definitions, figures, timeline = _collect(company)
    if metric in SCORED and any(r["record_kind"] == "actual" and r["outcome"] == SCORED[metric]
                                and _same_period(r["period"]) == _same_period(period) for r in timeline["outcomes"]):
        raise ValueError(f"{metric} {period} feeds the scored result. Reopen the request instead "
                         f"(monitoring request {company!r} --period {period}), so the score changes with it")
    known = definitions.get(metric, {})
    earlier = [f for f in figures if f["metric"] == metric]
    unit = unit.strip() or known.get("unit") or (earlier[-1]["unit"] if earlier else "")
    if not unit:
        raise ValueError(f"Give the unit for {metric}")
    figure: dict[str, Any] = {
        "company": company, "metric": metric, "period": period.strip(), "value": float(value), "unit": unit,
        "population": population.strip() or known.get("population") or (earlier[-1]["population"] if earlier else ""),
        "measure": "", "source": source.strip(), "owner": owner.strip() or known.get("owner") or "",
        "evidence": evidence, "verified": False, "at": _now(), "author": author.strip(), "reason": reason.strip(),
        "checks": [], "assessment_id": "",
    }
    same = [f for f in earlier if _same_period(f["period"]) == _same_period(period)]
    if same and same[-1]["value"] == figure["value"] and not series_break(same[-1], figure) \
            and all(same[-1].get(k) == figure[k] for k in ("source", "owner", "evidence")):
        return same[-1]
    if same and _restated(same[-1], figure) and not (figure["reason"] and figure["author"]):
        raise ValueError(f"{metric} for {period} is on file as {same[-1]['value']:,g} {same[-1]['unit']}. "
                         "Changing it needs a reason and an author")
    questions = _unusual(figure, known, [f for f in earlier if _same_period(f["period"]) != _same_period(period)])
    if questions:
        texts = " ".join(q["text"] for q in questions)
        if not confirm or not figure["reason"]:
            raise ValueError(f"{texts} Nothing was filed. Correct the figure, or confirm it and give a reason")
        figure["checks"] = [{"question": metric, "codes": [q["code"] for q in questions], "texts": [texts],
                             "reason": figure["reason"], "by": figure["author"], "at": figure["at"]}]
    _store().put("default", FILING, f"{company}|{metric}|{secrets.token_hex(8)}", figure)
    return figure


def _unusual(figure: dict[str, Any], definition: dict[str, Any], others: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from impact_vision.impact.plausibility import check_figure

    kind, number = _period_key(figure["period"])
    before = [f for f in others if f["value"] is not None and _period_key(f["period"])[0] == kind
              and _period_key(f["period"])[1] < number]
    last = max(before, key=lambda f: (_period_key(f["period"])[1], str(f["at"])), default=None)
    if last and series_break(last, figure):
        last = None
    target = definition.get("target")
    if target and (series_break(target, figure) or _same_period(target["period"]) != _same_period(figure["period"])):
        target = None  # Being far from a later year's target is expected.
    return check_figure(figure["value"], previous=last["value"] if last else None,
                        previous_period=last["period"] if last else "", plan=target["value"] if target else None,
                        kind="share" if figure["unit"] == "%" else "amount")


# ------------------------------------------------------------------------- view


def _approx_year(period: str) -> float:
    kind, number = _period_key(period)
    if kind in {"year", "fiscal year"}:
        return float(number)
    if kind in {"quarter", "half-year"}:
        return number // 10 + (number % 10) / (4 if kind == "quarter" else 2)
    return number / 365.2425 + 1 if kind else 0.0


def _difference(value: float, base: float, unit: str) -> dict[str, Any]:
    """Absolute difference, with a percentage only where one means something."""
    out: dict[str, Any] = {"abs": value - base, "pct": None, "points": unit.strip() == "%"}
    if base > 0 and not out["points"]:
        out["pct"] = round((value - base) / base * 100)
    return out


def _series(definition: dict[str, Any], figures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs of comparable periods; ``reason`` says why a run doesn't continue the one before."""
    points = []
    for chain in _chains(figures).values():
        point = {k: v for k, v in chain[-1].items() if k != "company"}
        changed = [(a, b) for a, b in zip(chain, chain[1:]) if _restated(a, b)]
        point["restated"] = [{"old": a["value"], "old_unit": a["unit"], "reason": b["reason"], "author": b["author"],
                              "at": b["at"]} for a, b in changed]
        points.append(point)
    kinds: dict[str, list[dict[str, Any]]] = {}
    for p in points:
        kinds.setdefault(_period_key(p["period"])[0], []).append(p)
    ordered = sorted(kinds.items(), key=lambda kv: max(_approx_year(p["period"]) for p in kv[1]))
    runs: list[dict[str, Any]] = []
    target, baseline = definition.get("target"), definition.get("baseline")
    for index, (kind, group) in enumerate(ordered):
        group.sort(key=lambda p: _period_key(p["period"])[1])
        run: dict[str, Any] | None = None
        last: dict[str, Any] | None = None  # the last reported figure in this run
        for p in group:
            basis = last or (run["points"][-1] if run else None)
            reason = ""
            if run is None and runs:
                reason = f"period basis changed ({ordered[index - 1][0] or 'unclear'} vs {kind or 'unclear'})"
            elif basis is not None and p["value"] is not None:
                reason = series_break(basis, p)
            if run is None or reason:
                run, last = {"reason": reason, "kind": kind, "points": []}, None
                runs.append(run)
            before = run["points"][-1] if run["points"] else None
            if before and kind in {"year", "fiscal year"}:
                first, stop = _period_key(before["period"])[1] + 1, _period_key(p["period"])[1]
                for year in range(first, min(stop, first + _MAX_GAP_ROWS)):
                    label = f"FY{year}" if kind == "fiscal year" else str(year)
                    run["points"].append({"period": label, "value": None, "unfiled": True, "restated": []})
            p["change"] = p["gap"] = None
            if p["value"] is not None:
                if last:
                    p["change"] = {**_difference(p["value"], last["value"], p["unit"]), "since": last["period"]}
                if target and _finite(target.get("value")):
                    problem = series_break({**target, "measure": p.get("measure")}, p)
                    p["gap"] = {"reason": problem} if problem else {
                        **_difference(p["value"], target["value"], p["unit"]), "reason": ""}
                last = p
            run["points"].append(p)
    for position, run in enumerate(runs):
        values = [p["value"] for p in run["points"] if p["value"] is not None]
        comparable = [p for p in run["points"] if p.get("gap") and not p["gap"]["reason"]]
        run["target"] = target["value"] if target and comparable else None
        top = max([*values, run["target"] or 0], default=0)
        run["scale"] = top if values and min(values) >= 0 and top > 0 else 0
        for p in run["points"]:  # the baseline belongs to the first run only: later runs lie across a break
            p["since_baseline"] = None
            if position == 0 and baseline and p["value"] is not None \
                    and not series_break({**baseline, "measure": p.get("measure")}, p):
                p["since_baseline"] = _difference(p["value"], baseline["value"], p["unit"])
    return runs


def _external_point(company: str, p: dict[str, Any]) -> dict[str, Any]:
    from impact_vision.impact.text_review import REVIEWED, status_of

    keep = ("metric", "period", "value", "unit", "population", "evidence", "evidence_score", "verified", "unfiled",
            "change", "gap", "since_baseline", "investor_share")
    out = {k: p[k] for k in keep if k in p}
    measure = str(p.get("measure") or "")
    out["measure"] = measure if status_of(company, f"measure {p['period']}", measure) == REVIEWED else ""
    out["source_on_file"] = bool(p.get("source"))
    out["restated"] = [{k: r[k] for k in ("old", "old_unit", "at")} for r in p["restated"]]
    return out


def indicator_view(company: str, *, edition: str = "internal", lang: str = "en",
                   show_investor_share: bool = False) -> dict[str, Any]:
    """Everything the page shows. The external edition has no names, reasons or source labels.

    ``show_investor_share`` adds the pro-rata share under each reported amount.
    The investee total stays first, and there is no share without terms on file.
    """
    if edition not in EDITIONS:
        raise ValueError(f"edition must be one of {', '.join(EDITIONS)}")
    entry = require_company(company)
    definitions, figures, timeline = _collect(company)
    order = {m: i for i, m in enumerate(("reach", "depth_pct", "tco2e", "model_people", "model_climate"))}
    indicators = []
    for metric, d in definitions.items():
        own = [f for f in figures if f["metric"] == metric]
        runs = _series(d, own)
        latest = next((p for run in reversed(runs) for p in reversed(run["points"]) if p["value"] is not None), None)
        shown = latest or (own[-1] if own else {})
        level = d.get("target") or d.get("baseline") or {}
        indicators.append({
            "metric": metric, "label": d.get("label", ""), "modelled": bool(d.get("modelled")),
            "unit": shown.get("unit") or d.get("unit") or level.get("unit", ""),
            "population": shown.get("population") or d.get("population") or level.get("population", ""),
            "owner": d.get("owner") or shown.get("owner") or "", "baseline": d.get("baseline"),
            "target": d.get("target"), "runs": runs, "latest": latest,
            "reported": sum(p["value"] is not None for run in runs for p in run["points"]),
        })
    # Team-defined indicators first, then the scored ones, then the VSME datapoints.
    indicators.sort(key=lambda i: (order.get(i["metric"], 9 if i["metric"] in _vsme_ids() else -1), i["metric"]))
    log = corrections(company, timeline=timeline)
    view = {"company": company, "stage": entry.get("pipeline_stage", ""), "sector": entry.get("sector", ""),
            "geography": entry.get("geography", ""), "edition": edition, "lang": lang,
            "as_of": datetime.now(timezone.utc).date().isoformat(), "indicators": indicators, "corrections": log}
    if show_investor_share:
        from impact_vision.impact.portfolio_rollup import investment_terms, investor_factor, investor_share, is_additive

        terms = investment_terms(company)
        view["investor_share"] = investor_factor(terms) or {"factor": None}
        for i in indicators:
            for p in (p for run in i["runs"] for p in run["points"] if p["value"] is not None):
                share = investor_share(p["value"], terms) if is_additive(p["unit"]) else None
                p["investor_share"] = share["investor_share"] if share else None
    if edition == "external":
        for i in indicators:
            i["owner"] = ""
            for run in i["runs"]:
                run["points"] = [_external_point(company, p) for p in run["points"]]
            i["latest"] = _external_point(company, i["latest"]) if i["latest"] else None
        view["corrections"] = [{k: c[k] for k in ("metric", "label", "what", "period", "old", "new", "old_unit",
                                                  "new_unit", "at")} for c in log]
    return view


def _vsme_ids() -> set[str]:
    from impact_vision.impact.annual_monitoring import vsme_datapoints

    return {dp["id"] for dp in vsme_datapoints()}


def _exact(value: Any) -> str:
    """A filed figure as filed: no rounding to two significant figures."""
    if not _finite(value):
        return "—"
    return f"{value:,.4f}".rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}"


def render_indicator_page(view: dict[str, Any], *, theme: str = "") -> str:
    from impact_vision.impact.ai_provenance import machine_marking, mark_html
    from impact_vision.impact.company_record import display_level, localize_label, status_text
    from impact_vision.impact.report_templates.decision_report import _env, design_css, monogram
    from impact_vision.impact.report_templates.design.strings import SECTOR_NAMES, normalize_lang, translator

    lang = normalize_lang(view.get("lang"))
    html = _env().get_template("company_indicators.html.j2").render(
        v=view, css=design_css(), t=translator(lang), lang=lang, st=lambda s: status_text(s, lang),
        loc=lambda s: localize_label(s, lang), exact=_exact, rounded=display_level, monogram=monogram(view["company"]),
        sector=lambda s: SECTOR_NAMES.get(lang, {}).get(s, s), theme=theme if theme in {"light", "dark"} else "")
    return mark_html(html, machine_marking())


__all__ = ["EVIDENCE", "corrections", "define_indicator", "explain_correction", "file_figure", "indicator_view",
           "render_indicator_page", "series_break"]
