"""Annual monitoring linked to the company record (roadmap v8 W3.4).

Once a company is invested, the fund asks once a year for the results it
expected at IC:

1. :func:`create_request` builds the request from the expectations on the
   company record (reach, depth of change, tonnes) plus a few VSME Basic Module
   datapoints, and returns a private portal link for the investee. Only the
   link's hash is stored.
2. The investee answers at ``/portal/<token>``. :func:`submit_response` turns
   the answers into a short results statement and scores it with the same
   methodology as the IC assessment, so the actual is like-for-like with the
   expectation. It is filed on the record as an *actual* for the period.
3. :func:`variance_explanations` says why actual differs from expected:
   reach, depth or evidence, plus the company's own explanation.
4. :func:`due_reminders` / :func:`send_reminders` remind the contact by email
   (SMTP, when configured) and fire a ``monitoring_reminder`` webhook,
   14 days before the due date, on it, and weekly once overdue.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import secrets
import smtplib
from datetime import date, datetime, timezone
from email.message import EmailMessage
from functools import lru_cache
from typing import Any

import yaml

from impact_vision.impact._paths import data_path

KIND = "monitoring_request"
INDEX_TENANT, INDEX_KIND = "_portal", "portal_token"
EVIDENCE_CHOICES = {
    "records": "Our own monitoring records",
    "before_after": "Before/after survey of the same people",
    "comparison": "Independent study against a comparison group",
}
_EVIDENCE_PHRASE = {
    "records": "(from our monitoring records)",
    "before_after": "(survey of the same customers, before and after, versus the baseline)",
    "comparison": "(independent evaluation versus a matched comparison group)",
}
REMIND_BEFORE_DAYS = 14
REMIND_EVERY_DAYS = 7


@lru_cache(maxsize=1)
def vsme_datapoints() -> list[dict[str, str]]:
    path = data_path("monitoring/vsme_basic.yaml")
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return list((doc or {}).get("datapoints") or [])


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _store() -> Any:
    from impact_vision.impact.state_store import get_state_store

    return get_state_store()


def _latest_expected(company: str) -> list[dict[str, Any]]:
    from impact_vision.impact.company_record import company_timeline

    rows = []
    for cmp in company_timeline(company)["expected_vs_actual"]:
        if cmp.get("expected"):
            rows.append(cmp["expected"])
    return rows


def _questions(company: str, period: str, expected: list[dict[str, Any]]) -> list[dict[str, Any]]:
    outcomes = {e["outcome"]: e for e in expected} or {"people": {"stakeholder": "people", "reach": None}}
    qs: list[dict[str, Any]] = []
    if "people" in outcomes:
        e = outcomes["people"]
        who = e.get("stakeholder") or "people"
        plan = f" (plan at investment: {e['reach']:,.0f})" if e.get("reach") else ""
        qs += [
            {"id": "reach", "type": "number", "required": True,
             "label": f"How many {who} did {company} serve in {period}?{plan}"},
            {"id": "depth_measure", "type": "text",
             "label": f"Which change do you measure for the {who}? (e.g. household income, energy spend, test scores)"},
            {"id": "depth_pct", "type": "number", "label": "By how much did it change, in %? (use a minus sign for a fall)"},
            {"id": "evidence", "type": "select", "options": EVIDENCE_CHOICES, "label": "How do you know?"},
        ]
    if "climate" in outcomes:
        e = outcomes["climate"]
        plan = f" (plan at investment: {e['reach']:,.0f})" if e.get("reach") else ""
        qs.append({"id": "tco2e", "type": "number", "required": True,
                   "label": f"Tonnes of CO2e avoided or removed in {period}{plan}"})
    qs.append({"id": "verified", "type": "checkbox",
               "label": "These figures were verified by an independent third party"})
    for dp in vsme_datapoints():
        qs.append({"id": dp["id"], "type": "number", "label": f"{dp['label']} ({dp['unit']})", "ref": dp["ref"]})
    qs.append({"id": "variance", "type": "textarea",
               "label": "If results differ from the plan, what explains the difference?"})
    return qs


def _filing_history(request: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Earlier answers for this company and year. Reopening a request must not erase them."""
    if not request:
        return []
    history = list(request.get("history") or [])
    if request.get("status") == "submitted":
        history.append({k: request.get(k) for k in ("answers", "submitted_at", "submitted_by", "assessment_id",
                                                    "checks", "statement", "expected", "questions")})
    return history


def create_request(company: str, period: str, *, due: str = "", contact_email: str = "",
                   created_by: str = "") -> dict[str, Any]:
    """Create the yearly request; the result's ``token`` is shown once."""
    from impact_vision.impact.company_record import POST_INVESTMENT, company_timeline
    from impact_vision.impact.identity import current_tenant
    from impact_vision.impact.state_store import raw_state_store

    timeline = company_timeline(company)
    if timeline["stage"] not in POST_INVESTMENT - {"exited"}:
        raise ValueError(f"{company} is at stage {timeline['stage'] or 'unknown'}; "
                         "annual monitoring starts once it is invested")
    if not (period.isdigit() and len(period) == 4):
        raise ValueError("period must be a year, e.g. 2026")
    due = due or f"{int(period) + 1}-03-31"
    date.fromisoformat(due)
    expected = _latest_expected(company)
    token = secrets.token_urlsafe(32)
    key = f"{company}|{period}"
    history = _filing_history(_store().get("default", KIND, key))
    request = {
        "key": key, "company": company, "period": period, "due": due, "contact_email": contact_email.strip(),
        "created_at": _now(), "created_by": created_by, "status": "open", "token_hash": _hash(token),
        "expected": [{k: e.get(k) for k in ("outcome", "unit", "stakeholder", "reach", "p10", "p50", "p90",
                                            "evidence_quality")} for e in expected],
        "questions": _questions(company, period, expected), "reminders": [], "history": history,
    }
    _store().put("default", KIND, key, request)
    raw_state_store().put(INDEX_TENANT, INDEX_KIND, _hash(token), {"tenant": current_tenant(), "key": key})
    return {**request, "token": token}


def list_requests(company: str = "") -> list[dict[str, Any]]:
    store = _store()
    rows = [r for k in store.keys("default", KIND) if (r := store.get("default", KIND, k))]
    return [r for r in rows if not company or r["company"] == company]


def annual_submissions(company: str) -> list[dict[str, Any]]:
    """Every answered request for a company, oldest filing first.

    A request reopened for the same year keeps its earlier answers in ``history``,
    so a replaced figure stays on file. Requests stored before 0.31 have none.
    """
    rows = []
    for r in list_requests(company):
        filings = list(r.get("history") or [])
        if r["status"] == "submitted":
            filings.append(r)
        for f in filings:
            rows.append({
                "period": r["period"], "answers": f.get("answers") or {}, "submitted_at": f.get("submitted_at") or "",
                "submitted_by": f.get("submitted_by") or r.get("contact_email") or "",
                "assessment_id": str(f.get("assessment_id") or ""), "checks": f.get("checks") or [],
                "asked": [q["id"] for q in f.get("questions") or r.get("questions") or []],
                "stakeholder": next((e.get("stakeholder") or "" for e in f.get("expected") or r.get("expected") or []
                                     if e.get("outcome") == "people"), "") or "people",
            })
    return sorted(rows, key=lambda x: x["submitted_at"])


def adverse_results(company: str) -> list[dict[str, Any]]:
    """Years in which the company itself reported that its outcome got worse."""
    from impact_vision.impact.text_review import status_of

    latest = {s["period"]: s for s in annual_submissions(company)}
    out = []
    for period, s in sorted(latest.items()):
        measure, depth = str(s["answers"].get("depth_measure") or "").strip(), number_or_none(s["answers"], "depth_pct")
        if _is_adverse_depth(measure, depth):
            out.append({"period": period, "change_pct": depth, "measure": measure,
                        "measure_status": status_of(company, f"measure {period}", measure)})
    return out


def resolve_token(token: str) -> tuple[str, dict[str, Any]] | None:
    """(tenant, request) for a portal token, or None. Constant-time on the hash lookup."""
    from impact_vision.impact.identity import Identity, acting_as
    from impact_vision.impact.state_store import raw_state_store

    if not token or len(token) > 200:
        return None
    index = raw_state_store().get(INDEX_TENANT, INDEX_KIND, _hash(token))
    if not index:
        return None
    with acting_as(Identity(sub="portal", tenant_id=index["tenant"], roles=("viewer",), auth="portal")):
        request = _store().get("default", KIND, index["key"])
    if not request or request.get("token_hash") != _hash(token):
        return None
    return index["tenant"], request


def _num(answers: dict[str, Any], key: str) -> float | None:
    raw = str(answers.get(key, "")).replace(",", "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{key}: {raw!r} is not a number") from exc
    if not math.isfinite(value):  # float() accepts "nan" and "inf"
        raise ValueError(f"{key}: {raw!r} is not a number")
    return value


def number_or_none(answers: dict[str, Any], key: str) -> float | None:
    """A stored answer as a number; blank or unreadable is None, never zero."""
    try:
        return _num(answers, key)
    except ValueError:
        return None


_BURDEN_WORDS = re.compile(
    r"\b(cost|costs|spend|spending|expense|expenses|bill|bills|poverty|mortality|injur|accident|"
    r"default|dropout|emission|waste|loss|losses|debt|burden|pollut|illness|disease|stunting|hunger)\w*\b",
    re.IGNORECASE,
)


def _is_adverse_depth(measure: str, depth: float | None) -> bool:
    if depth is None or depth == 0:
        return False
    is_burden = bool(_BURDEN_WORDS.search(measure or ""))
    # A fall in a positive indicator (e.g. income fell 30%) or a rise in a burden (e.g. mortality rose 20%)
    return (depth < 0 and not is_burden) or (depth > 0 and is_burden)


def results_statement(request: dict[str, Any], answers: dict[str, Any]) -> str:
    """The submission as a short document the standard pipeline can score."""
    company, period = request["company"], request["period"]
    who = next((e.get("stakeholder") for e in request["expected"] if e["outcome"] == "people"), "") or "people"
    lines = [f"# {company} — annual monitoring {period}", "",
             f"{company} reports its impact results for {period}.", "", f"## Results {period}"]
    evidence = _EVIDENCE_PHRASE.get(str(answers.get("evidence") or "records"), _EVIDENCE_PHRASE["records"])
    reach = _num(answers, "reach")
    if reach is not None:
        lines.append(f"- {reach:,.0f} {who} served in {period} {evidence}.")
    depth = _num(answers, "depth_pct")
    if depth is not None:
        measure = str(answers.get("depth_measure") or "Their main outcome").strip().rstrip(".")[:120]
        if depth == 0:
            lines.append(f"- {measure[:1].upper() + measure[1:]} remained unchanged (0% change) for the {who} {evidence}.")
        elif _is_adverse_depth(measure, depth):
            direction = "worsened (adverse fall" if depth < 0 else "worsened (adverse rise"
            lines.append(f"- {measure[:1].upper() + measure[1:]} {direction} of {abs(depth):g}%) for the {who} {evidence}.")
        else:
            verb = "improved by" if depth >= 0 else "fell by"
            lines.append(f"- {measure[:1].upper() + measure[1:]} {verb} {abs(depth):g}% for the {who} {evidence}.")
    tonnes = _num(answers, "tco2e")
    if tonnes is not None:
        lines.append(f"- {tonnes:,.0f} tCO2e avoided in {period} {evidence}.")
    if str(answers.get("verified", "")).lower() in {"1", "true", "on", "yes"}:
        lines.append("- These figures were verified by an independent third-party auditor.")
    for dp in vsme_datapoints():
        value = _num(answers, dp["id"])
        if value is not None:
            lines.append(f"- {dp['label']}: {value:,.0f} {dp['unit']} ({dp['ref']}).")
    return "\n".join(lines) + "\n"


class ConfirmationNeeded(ValueError):
    """Figures that look unusual. Nothing was filed; see ``findings``."""

    def __init__(self, findings: list[dict[str, Any]], lang: str = "en") -> None:
        from impact_vision.impact.report_templates.design.strings import translator

        self.findings = findings
        items = " ".join(f"{f['label']} {' '.join(f['texts'])}" for f in findings)
        super().__init__(translator(lang)("rpt_chk_error", items=items))


def _short_label(question: dict[str, Any]) -> str:
    return re.sub(r"\s*\(plan at investment.*?\)$", "", str(question["label"]))


def plausibility_findings(request: dict[str, Any], answers: dict[str, Any], *, lang: str = "en"
                          ) -> list[dict[str, Any]]:
    """Answers to confirm before filing, against the last earlier year, the plan and this year's earlier filing.

    Run it as the request's tenant. Years are compared only when the people
    served and the measure are the same, so a new customer group isn't an error.
    """
    from impact_vision.impact.company_record import company_timeline
    from impact_vision.impact.plausibility import _show, check_figure
    from impact_vision.impact.report_templates.design.strings import translator

    t = translator(lang)
    period = request["period"]
    who = next((e.get("stakeholder") for e in request["expected"] if e["outcome"] == "people"), "") or "people"
    plans = {("reach" if e["outcome"] == "people" else "tco2e"): e.get("reach") for e in request["expected"]}
    filings = annual_submissions(request["company"])
    known = {s["assessment_id"] for s in filings}
    earlier: dict[str, tuple[float, str]] = {}
    for r in company_timeline(request["company"])["outcomes"]:  # results filed without a request
        year, people = str(r.get("period") or ""), r["outcome"] == "people"
        if (r["record_kind"] == "actual" and r.get("reach") is not None and re.fullmatch(r"[0-9]{4}", year)
                and year < period and str(r.get("assessment_id") or "") not in known
                and (not people or (r.get("stakeholder") or "") == who)):
            metric = "reach" if people else "tco2e"
            if metric not in earlier or year >= earlier[metric][1]:
                earlier[metric] = (r["reach"], year)
    measure = str(answers.get("depth_measure") or "").strip().casefold()
    same_year: dict[str, Any] = {}
    for s in filings:
        if s["period"] == period:
            same_year = s["answers"]
        if s["period"] >= period:
            continue
        for metric in s["asked"]:
            value = number_or_none(s["answers"], metric)
            if value is None or (metric in {"reach", "depth_pct"} and s["stakeholder"] != who):
                continue
            if metric == "depth_pct" and str(s["answers"].get("depth_measure") or "").strip().casefold() != measure:
                continue
            if metric not in earlier or s["period"] >= earlier[metric][1]:
                earlier[metric] = (value, s["period"])
    out = []
    for q in request["questions"]:
        if q["type"] != "number":
            continue
        qid, value = q["id"], _num(answers, q["id"])
        previous, previous_period = earlier.get(qid, (None, ""))
        found = [] if value is None else check_figure(
            value, previous=previous, previous_period=previous_period, plan=plans.get(qid),
            kind="change" if qid == "depth_pct" else "amount", lang=lang)
        replaced = number_or_none(same_year, qid)
        if replaced is not None and replaced != value:
            found.append({"code": "restated", "text": t("rpt_chk_restated", reference=_show(replaced), period=period)})
        if found:
            raw = str(answers.get(qid, "")).strip()
            out.append({"question": qid, "label": _short_label(q), "value": raw or t("rpt_chk_blank"),
                        "previous": previous, "previous_period": previous_period,
                        "codes": [f["code"] for f in found], "texts": [f["text"] for f in found]})
    return out


def _confirmation(finding: dict[str, Any], answers: dict[str, Any]) -> str:
    """The reason given for this exact figure, or "". Editing the figure undoes an earlier tick."""
    ticked = str(answers.get(f"confirm_{finding['question']}", "")).strip() == finding["value"]
    return str(answers.get(f"reason_{finding['question']}", "")).strip()[:500] if ticked else ""


def submit_response(token: str, answers: dict[str, Any], *, submitted_by: str = "") -> dict[str, Any]:
    """Score and file the investee's answers as the period's actuals.

    An unusual figure raises :class:`ConfirmationNeeded` and nothing is filed.
    To file it, send ``confirm_<question>`` with the figure exactly as answered
    and ``reason_<question>``; both are kept with the submission.
    """
    from impact_vision.impact.company_record import add_event, company_timeline
    from impact_vision.impact.identity import Identity, acting_as
    from impact_vision.impact.pipeline import assess_document, save_bundle

    found = resolve_token(token)
    if not found:
        raise PermissionError("unknown or revoked link")
    tenant, request = found
    if request["status"] == "submitted":
        raise ValueError("this request has already been answered")
    missing = [q["label"] for q in request["questions"] if q.get("required") and _num(answers, q["id"]) is None]
    if missing:
        raise ValueError("Please answer: " + "; ".join(missing))
    clean = {q["id"]: str(answers.get(q["id"], "")).strip()[:2000] for q in request["questions"]}
    text = results_statement(request, clean)
    portal = Identity(sub="portal", tenant_id=tenant, roles=("analyst",), auth="portal")
    who_filed = submitted_by or request["contact_email"] or "investee"
    with acting_as(portal):
        findings = plausibility_findings(request, clean)
        if open_findings := [f for f in findings if not _confirmation(f, answers)]:
            raise ConfirmationNeeded(open_findings)
        checks = [{**f, "reason": _confirmation(f, answers), "by": who_filed, "at": _now()} for f in findings]
    with acting_as(portal):
        from impact_vision.impact.expected_impact import assess_actual_impact, headline

        entry = company_timeline(request["company"])
        bundle = assess_document(text, name=request["company"], sector=entry.get("sector") or "",
                                 geography=entry.get("geography") or "")
        # Map submitted VSME datapoints onto structured reported_metrics and vsme_submission.
        vsme_structured: dict[str, float] = {}
        for dp in vsme_datapoints():
            val = _num(clean, dp["id"])
            if val is not None:
                if dp.get("iris_id"):
                    bundle.company.reported_metrics.setdefault(dp["iris_id"], f"{val:g} {dp['unit']}")
                if dp.get("vsme_field"):
                    vsme_structured[dp["vsme_field"]] = val
        if vsme_structured:
            bundle.report_data["vsme_submission"] = vsme_structured
        # Score realised actuals without the forward-looking execution discount (C15b).
        who = next((e.get("stakeholder") for e in request["expected"] if e["outcome"] == "people"), "") or "people"
        depth_val = _num(clean, "depth_pct")
        measure_str = str(clean.get("depth_measure") or "")
        adverse = _is_adverse_depth(measure_str, depth_val) or depth_val == 0
        actual_block = assess_actual_impact(
            bundle.assessment.impact_claims,
            text,
            sector=bundle.company.sector or "",
            company_name=request["company"],
            adverse_people_depth=adverse,
            explicit_reach=_num(clean, "reach"),
            explicit_stakeholder=who,
        )
        bundle.report_data["expected_impact"] = actual_block
        bundle.report_data["headline_impact"] = headline(actual_block)
        assessment_id = save_bundle(bundle, source_label=f"Annual monitoring {request['period']}",
                                    period=request["period"])
        if clean.get("variance"):
            add_event(request["company"], "comment", author=who_filed,
                      text=clean["variance"], target=f"variance {request['period']}", assessment_id=assessment_id)
        request.update(status="submitted", submitted_at=_now(), answers=clean, assessment_id=assessment_id,
                       statement=text, submitted_by=who_filed, checks=checks)
        _store().put("default", KIND, request["key"], request)
        explanations = variance_explanations(request["company"])
    return {"company": request["company"], "period": request["period"], "assessment_id": assessment_id,
            "variance": explanations}


def variance_explanations(company: str, *, timeline: dict[str, Any] | None = None,
                          lang: str = "en") -> list[dict[str, Any]]:
    """Why the latest actual differs from the expectation, outcome by outcome.

    ``explanation_status`` is ``none`` (nothing supplied), ``needs_review`` or
    ``reviewed`` (a named person released this wording for external use).
    """
    from impact_vision.impact.company_record import break_reason, company_timeline, status_text
    from impact_vision.impact.report_templates.design.strings import translator
    from impact_vision.impact.text_review import status_of

    t = translator(lang)
    record = timeline or company_timeline(company)
    out = []
    for cmp in record["expected_vs_actual"]:
        exp, act = cmp.get("expected"), cmp.get("actual")
        if not (exp and act):
            continue
        drivers = []
        comparable = not break_reason(exp, act, need_who=cmp["outcome"] == "people")
        variance, reach_pct = cmp.get("variance_pct"), 0
        if comparable and exp.get("reach") and act.get("reach") is not None:
            reach_pct = round((act["reach"] - exp["reach"]) / exp["reach"] * 100)
            if abs(reach_pct) >= 10:
                key = "rpt_driver_reach" if cmp["outcome"] == "people" else "rpt_driver_tonnes"
                drivers.append(t(key, pct=f"{reach_pct:+d}%", actual=f"{act['reach']:,.0f}",
                                 plan=f"{exp['reach']:,.0f}"))
        if act.get("p50") == 0 and act.get("reach"):
            drivers.append(t("rpt_driver_adverse"))
        elif variance is not None and abs(variance - reach_pct) >= 10:  # reach alone doesn't explain it
            drivers.append(t("rpt_driver_depth"))
        if exp.get("evidence_quality") is not None and act.get("evidence_quality") is not None:
            diff = round(act["evidence_quality"] - exp["evidence_quality"])
            if abs(diff) >= 5:
                drivers.append(t("rpt_driver_evidence_up" if diff > 0 else "rpt_driver_evidence_down",
                                 points=abs(diff), score=f"{act['evidence_quality']:.0f}"))
        field = f"variance {act.get('period', '')}"
        text = _explanation(record["events"], field, str(act.get("assessment_id") or ""))
        out.append({"outcome": cmp["outcome"], "unit": cmp["unit"], "status": status_text(cmp["status"], lang),
                    "variance_pct": cmp.get("variance_pct"),
                    "outside_range": cmp["status"].startswith(("below", "above")), "drivers": drivers, "period": act.get("period") or "",
                    "company_explanation": text, "explanation_status": status_of(company, field, text)})
    return out


def _explanation(events: list[dict[str, Any]], field: str, assessment_id: str) -> str:
    """The latest explanation of these results. One given for figures since replaced is not carried over."""
    for event in reversed(events):
        if (event["kind"] == "comment" and event.get("target") == field and str(event.get("text") or "").strip()
                and str(event.get("assessment_id") or "") in {"", assessment_id}):
            return str(event["text"]).strip()
    return ""


# ------------------------------------------------------------------ reminders


def due_reminders(today: date | None = None) -> list[dict[str, Any]]:
    """Open requests that need a reminder today."""
    today = today or date.today()
    due_now = []
    for r in list_requests():
        if r["status"] != "open":
            continue
        due = date.fromisoformat(r["due"])
        last = max((date.fromisoformat(x["at"][:10]) for x in r.get("reminders") or []), default=None)
        days_left = (due - today).days
        window = days_left <= REMIND_BEFORE_DAYS
        spaced = last is None or (today - last).days >= REMIND_EVERY_DAYS or (days_left == 0 and last < today)
        if window and spaced:
            due_now.append({**r, "days_left": days_left})
    return due_now


def _email(to: str, subject: str, body: str) -> str:
    host = os.environ.get("IMPACT_VISION_SMTP_HOST", "").strip()
    if not host or not to:
        return "skipped (no SMTP host)" if not host else "skipped (no contact email)"
    msg = EmailMessage()
    msg["From"] = os.environ.get("IMPACT_VISION_SMTP_FROM", "impact-vision@localhost")
    msg["To"], msg["Subject"] = to, subject
    msg.set_content(body)
    port = int(os.environ.get("IMPACT_VISION_SMTP_PORT", "587"))
    user, password = os.environ.get("IMPACT_VISION_SMTP_USER", ""), os.environ.get("IMPACT_VISION_SMTP_PASSWORD", "")
    smtp_cls = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
    with smtp_cls(host, port, timeout=20) as smtp:
        if port != 465:
            smtp.starttls()
        if user:
            smtp.login(user, password)
        smtp.send_message(msg)
    return "sent"


def send_reminders(*, base_url: str = "", today: date | None = None, dry_run: bool = False,
                   webhook: Any = None) -> list[dict[str, Any]]:
    """Remind every contact whose request is due; returns what was done.

    The portal token is never stored, so the email links to the fund's portal
    page for the company and asks the contact to use the link they were sent.
    ``webhook`` is an optional ``callable(event, payload)``.
    """
    done = []
    for r in due_reminders(today):
        when = "are due today" if r["days_left"] == 0 else (
            f"are due in {r['days_left']} days" if r["days_left"] > 0 else f"were due {-r['days_left']} days ago")
        subject = f"{r['company']}: {r['period']} impact results {when}"
        body = (f"Hello,\n\nThe {r['period']} annual impact results for {r['company']} {when} ({r['due']}).\n"
                "Please use the private link you received with the request"
                + (f" ({base_url.rstrip('/')}/portal/…)" if base_url else "") + ".\n\nThank you.\n")
        result = {"company": r["company"], "period": r["period"], "days_left": r["days_left"],
                  "email": "dry run" if dry_run else "", "webhook": ""}
        if not dry_run:
            try:
                result["email"] = _email(r["contact_email"], subject, body)
            except (OSError, smtplib.SMTPException) as exc:
                result["email"] = f"failed: {exc}"
            if webhook is not None:
                try:
                    webhook("monitoring_reminder", {"company": r["company"], "period": r["period"],
                                                    "due": r["due"], "days_left": r["days_left"]})
                    result["webhook"] = "fired"
                except Exception as exc:  # noqa: BLE001
                    result["webhook"] = f"failed: {exc}"
            stored = _store().get("default", KIND, r["key"]) or r
            stored.setdefault("reminders", []).append({"at": (today or date.today()).isoformat(),
                                                       "email": result["email"], "webhook": result["webhook"]})
            _store().put("default", KIND, r["key"], stored)
        done.append(result)
    return done


def render_portal(request: dict[str, Any], *, values: dict[str, Any] | None = None, error: str = "",
                  done: bool = False) -> str:
    """The form. Submitted values that look unusual get a confirmation box each."""
    from impact_vision.impact.identity import Identity, acting_as
    from impact_vision.impact.report_templates.decision_report import _env, design_css
    from impact_vision.impact.report_templates.design.strings import translator
    from impact_vision.impact.state_store import raw_state_store

    findings: list[dict[str, Any]] = []
    values = values or {}
    if values and not done and request.get("status") != "submitted":
        # The page is served without a signed-in user, so find the tenant the way resolve_token does.
        index = raw_state_store().get(INDEX_TENANT, INDEX_KIND, str(request.get("token_hash")))
        if index:
            with acting_as(Identity(sub="portal", tenant_id=index["tenant"], roles=("viewer",), auth="portal")):
                try:
                    findings = plausibility_findings(request, values)
                except ValueError:  # an unreadable number: the error message already says which
                    findings = []
    return str(_env().get_template("portal.html.j2").render(
        r=request, values=values, error=error, findings=findings, t=translator("en"),
        done=done or request.get("status") == "submitted", css=design_css()))


__all__ = ["ConfirmationNeeded", "plausibility_findings", "render_portal", "EVIDENCE_CHOICES", "create_request", "due_reminders", "list_requests", "resolve_token",
           "annual_submissions", "adverse_results", "number_or_none", "results_statement", "send_reminders", "submit_response", "variance_explanations", "vsme_datapoints"]
