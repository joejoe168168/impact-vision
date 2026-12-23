"""HTML + Word renderer for the **DD Questionnaire Helper**.

Takes a ``DDChecklistResult`` from
``impact_vision.impact.dd_checklist.analyze_document_coverage`` and produces a
self-contained, print-ready HTML page (and optionally a ``.docx`` file) that
focuses on the *work the GP analyst still needs to do*, not just the coverage
statistics:

  * **Key risk areas** — categories with the weakest coverage, sorted by
    severity (high-priority gaps first, then by coverage percentage).
  * **Priority questionnaire** — the full follow-up questionnaire to send to
    the founder/sponsor, sorted by severity *and* by the natural DD sequence
    (Thesis → Theory of Change → What → Who → How-much → Contribution → Risk
    → Measurement → Governance → Sector → Exit). Each question has space for
    an answer and flags the supporting evidence / policy documents that
    should be attached.
  * **Evidence & document gaps** — which classes of supporting documents
    (policies, KPI dashboards, audit letters, stakeholder surveys, …) the GP
    should request in a single consolidated information request.
  * **Already-addressed questions** — kept as a collapsible appendix so the
    analyst can audit the auto-match.

The shared v2 chrome (hero + KPI strip + sticky TOC + callouts) is reused
for visual consistency with the full Impact Report and the IC memo.

The Word export (:func:`render_dd_questionnaire_docx`) mirrors the HTML
questionnaire section as an editable ``.docx`` so the analyst can hand the
file directly to the founder / deal team.

The HTML renderers keep their old names (``render_dd_report_html`` /
``save_dd_report_html``) as aliases to avoid breaking downstream callers.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from html import escape
from pathlib import Path
from typing import Iterable

from impact_vision.impact.dd_checklist import (
    DDChecklistResult,
    DDQuestion,
    DDQuestionMatch,
    EVIDENCE_LEVELS,
)
from impact_vision.impact.report_templates.report_v2 import (
    render_footer,
    render_hero,
    render_kpi_strip,
    render_toc,
    wrap_document,
)

# ---------------------------------------------------------------------------
# Ordering / taxonomy helpers
# ---------------------------------------------------------------------------

#: Natural DD sequence — categories earlier in this list are investigated
#: first in a typical impact DD, so we order the questionnaire accordingly
#: inside each priority band.
_DD_SEQUENCE: tuple[str, ...] = (
    "impact_thesis",
    "theory_of_change",
    "what_outcomes",
    "who_stakeholders",
    "how_much_scale",
    "contribution",
    "risk",
    "negative_impact",
    "measurement_systems",
    "governance_esg",
    "sdg_alignment",
    "stakeholder_voice",
    "exit_sustainability",
    "financial_sustainability",
    "team_capability",
    "market_context",
    "product_design",
    "supply_chain",
    "investor_alignment",
)

#: Priority ranking — lower number = more severe / asked first.
_PRIORITY_RANK: dict[str, int] = {"high": 0, "medium": 1, "low": 2}

#: Keyword → evidence-request mapping. If a missing question's text contains
#: any of the keys we surface the mapped evidence ask in the information
#: request. Kept intentionally small — the analyst can always add more.
_EVIDENCE_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("theory of change", "logic model", "causal chain", "pathway"),
     "Theory-of-change diagram or written logic model"),
    (("policy", "code of conduct", "guideline"),
     "Formal policy document (e.g. ESG, safeguarding, data-privacy)"),
    (("audit", "verified", "third-party"),
     "Third-party audit / verification letter"),
    (("survey", "feedback", "net promoter", "NPS", "satisfaction"),
     "Stakeholder survey instrument + anonymised results"),
    (("KPI", "dashboard", "metric", "indicator", "IRIS+"),
     "Live KPI / metric dashboard export (last 12 months)"),
    (("financial", "unit economics", "ebitda", "revenue"),
     "Audited or management financial statements"),
    (("exit", "sustainability", "long-term"),
     "Exit / sustainability plan memo"),
    (("board", "governance", "committee", "oversight"),
     "Board / impact-committee charter and minutes"),
    (("benchmark", "comparator", "peer"),
     "Peer / sector benchmark analysis"),
    (("certificat", "accredit"),
     "Certification / accreditation certificate"),
)

#: Category → human-readable label for section headings and the Word export.
_CATEGORY_LABEL: dict[str, str] = {
    "impact_thesis":          "Impact thesis & mission",
    "theory_of_change":       "Theory of change",
    "what_outcomes":          "What — intended outcomes",
    "who_stakeholders":       "Who — stakeholders & beneficiaries",
    "how_much_scale":         "How much — scale, depth, duration",
    "contribution":           "Contribution / additionality",
    "risk":                   "Impact risk",
    "negative_impact":        "Negative impact / do-no-harm",
    "measurement_systems":    "Measurement & management systems",
    "governance_esg":         "Governance & ESG",
    "sdg_alignment":          "SDG alignment",
    "stakeholder_voice":      "Stakeholder voice",
    "exit_sustainability":    "Exit & long-run sustainability",
    "financial_sustainability": "Financial sustainability",
    "team_capability":        "Team & capability",
    "market_context":         "Market context",
    "product_design":         "Product / service design",
    "supply_chain":           "Supply chain",
    "investor_alignment":     "Investor alignment",
}


def _category_label(key: str) -> str:
    if key in _CATEGORY_LABEL:
        return _CATEGORY_LABEL[key]
    # Sector-specific fallbacks — "sector_fintech" -> "Sector — Fintech"
    if key.startswith("sector_"):
        return "Sector — " + key.removeprefix("sector_").replace("_", " ").title()
    return key.replace("_", " ").title()


def _category_sort_key(cat: str) -> tuple[int, str]:
    """Rank categories by the natural DD sequence, sector_* always last."""
    if cat in _DD_SEQUENCE:
        return (_DD_SEQUENCE.index(cat), cat)
    if cat.startswith("sector_"):
        return (10_000, cat)
    return (1_000, cat)


def _question_sort_key(q: DDQuestion) -> tuple[int, int, str, str]:
    pri = _PRIORITY_RANK.get((q.priority or "medium").lower(), 1)
    cat_rank, cat = _category_sort_key(q.category)
    return (pri, cat_rank, cat, q.id or q.question)


def _evidence_asks_for(q: DDQuestion) -> list[str]:
    """Heuristic list of supporting docs to request for a given question."""
    text = (q.question + " " + (q.follow_up or "") + " " + " ".join(q.keywords or [])).lower()
    asks: list[str] = []
    for trigger, ask in _EVIDENCE_HINTS:
        if any(t.lower() in text for t in trigger):
            if ask not in asks:
                asks.append(ask)
    return asks


# ---------------------------------------------------------------------------
# Coverage helpers (shared with legacy renderer)
# ---------------------------------------------------------------------------

def _coverage_band(pct: float) -> tuple[str, str]:
    if pct >= 70:
        return "pass", "green"
    if pct >= 40:
        return "warn", "orange"
    return "fail", "red"


def _evidence_band(level: float) -> tuple[str, str]:
    # NESTA ladder: 3 = causality shown, 2 = data showing change.
    if level >= 3:
        return "pass", "green"
    if level >= 2:
        return "warn", "orange"
    return "fail", "red"


def _category_rollup(
    addressed: Iterable[DDQuestionMatch],
    unanswered: Iterable[DDQuestion],
) -> list[tuple[str, int, int, float, int]]:
    """For each category, return (name, addressed, total, pct, high_gaps)."""
    addr: dict[str, int] = Counter()
    tot: dict[str, int] = Counter()
    high: dict[str, int] = Counter()
    for m in addressed:
        addr[m.question.category] += 1
        tot[m.question.category] += 1
    for q in unanswered:
        tot[q.category] += 1
        if (q.priority or "medium").lower() == "high":
            high[q.category] += 1
    rows: list[tuple[str, int, int, float, int]] = []
    for cat, total in tot.items():
        a = addr.get(cat, 0)
        pct = 100.0 * a / total if total else 0.0
        rows.append((cat, a, total, pct, high.get(cat, 0)))
    # Sort by severity: high-priority gaps first, then worst coverage
    rows.sort(key=lambda r: (-r[4], r[3], _category_sort_key(r[0])))
    return rows


def _passage_cell(match: DDQuestionMatch) -> str:
    """The sentence that matched, so a reader can judge the match; the terms are the fallback."""
    quote = match.relevant_text_snippets[0] if match.relevant_text_snippets else ""
    body = f"“{escape(quote)}”" if quote else ", ".join(escape(k) for k in match.matched_keywords[:4])
    return f'<td style="font-size:0.85em;color:var(--text-secondary)">{body}</td>'


def _priority_counts(items: Iterable[DDQuestion | DDQuestionMatch]) -> Counter:
    c: Counter = Counter()
    for it in items:
        q = it.question if isinstance(it, DDQuestionMatch) else it
        c[(q.priority or "medium").lower()] += 1
    return c


# ---------------------------------------------------------------------------
# HTML renderer — "DD Questionnaire Helper"
# ---------------------------------------------------------------------------

def render_dd_questionnaire_html(
    result: DDChecklistResult,
    *,
    company_name: str = "Company",
    document_label: str = "Source document",
    reviewer: str | None = None,
    run_at: str | None = None,
    lang: str = "en",
) -> str:
    """Render the questionnaire helper as a self-contained HTML page."""
    today = run_at or date.today().isoformat()

    from impact_vision.impact.report_templates.review_design import review_head, review_label

    def label(key: str) -> str:
        return review_label(key, lang)

    # Reference the same questions in the opening brief and the complete request.
    questions_sorted = sorted(result.unanswered, key=_question_sort_key)
    first_by_category: dict[str, tuple[int, DDQuestion]] = {}
    for idx, question in enumerate(questions_sorted, 1):
        first_by_category.setdefault(question.category, (idx, question))
    hp_count = _priority_counts(questions_sorted)["high"]
    has_scope = result.total_questions > 0
    hero = render_hero(
        eyebrow="Impact DD — Questionnaire Helper",
        title=escape(company_name),
        subtitle=f'<b>{label("scope")}</b> · {escape(document_label)}',
        meta=[("Date", today), ("Questions", str(result.total_questions)), ("Reviewer", reviewer or "—")],
    )
    direction = label("request") if questions_sorted else label("review" if has_scope else "no_checklist")
    strip = (
        f'<section class="review-strip {"warn" if questions_sorted else "neutral"}">'
        f'<p class="decision">{direction}</p>'
        f'<p>{label("missing") if questions_sorted else label("none") if has_scope else ""}</p>'
        f'<p class="scope-note">{label("scope_note")}</p></section>'
    )
    avg = f"{result.avg_evidence_level:.1f}/5" if result.addressed else "—"
    coverage = f"{result.coverage_pct:.0f}%" if has_scope else "—"
    kpis = [
        {"label": "Checklist coverage", "value": coverage,
         "sub": f"{len(result.addressed)} of {result.total_questions} addressed"},
        {"label": "High-priority gaps", "value": str(hp_count),
         "sub": "ASK FIRST" if hp_count else "no high-priority gaps"},
        {"label": "Questions to send", "value": str(len(questions_sorted)),
         "sub": '<a href="#questionnaire">Information request</a>'},
        {"label": "Avg evidence level", "value": avg, "sub": "NESTA Standards of Evidence"},
    ]

    # A gap is not a negative finding. Rank open areas rather than invent a risk grade.
    cat_rows = _category_rollup(result.addressed, result.unanswered)
    risk_rows = [r for r in cat_rows if r[0] in first_by_category][:5]
    area_rows = []
    work_items = []
    for cat, addr_n, total, pct_cat, hi in risk_rows:
        area_rows.append(
            f'<tr><td class="area-name"><b>{escape(_category_label(cat))}</b></td>'
            f'<td>{addr_n}/{total}</td><td>{total - addr_n}</td>'
            f'<td><span class="pill {"warn" if hi else "na"}">{hi}</span></td>'
            f'<td>{pct_cat:.0f}%<div class="bar-track" aria-hidden="true">'
            f'<div class="bar-fill coverage" style="width:{pct_cat:.1f}%"></div></div></td></tr>'
        )
        idx, question = first_by_category[cat]
        asks = _evidence_asks_for(question)
        evidence = asks[0] if asks else label("response")
        work_items.append(
            '<li><div>'
            f'<div class="topic"><span>{escape(_category_label(cat))}</span>'
            f'<code>{escape(question.id)}</code></div>'
            f'<a href="#request-{idx}">{escape(question.question)}</a>'
            f'<span class="muted"><b>Attach / ask for:</b> <span>{escape(evidence)}</span></span>'
            '</div></li>'
        )
    risk_html = '<section class="card" id="risks"><h2 class="section-title">Key risk areas</h2>'
    if area_rows:
        risk_html += (
            '<p class="section-lede">Worst-covered categories with high-priority gaps float to the top.</p>'
            '<table class="data"><thead><tr><th>Category</th><th>Addressed / Total</th>'
            f'<th>{label("open")}</th><th>High-priority gaps</th><th>Coverage</th></tr></thead>'
            f'<tbody>{"".join(area_rows)}</tbody></table>'
        )
    else:
        risk_html += f'<p>{label("none" if has_scope else "no_checklist")}</p>'
    risk_html += '</section>'
    follow_up = (
        '<section class="card" id="follow-up">'
        f'<h2 class="section-title">{label("follow_up")}</h2>'
        f'<p class="section-lede">{label("first")}</p>'
        f'<ol class="worklist">{"".join(work_items[:3])}</ol></section>'
    ) if work_items else ""

    # Group by priority band for the callout
    by_priority: dict[str, list[DDQuestion]] = defaultdict(list)
    for q in questions_sorted:
        priority = (q.priority or "medium").lower()
        by_priority[priority if priority in {"high", "medium", "low"} else "medium"].append(q)

    q_sections: list[str] = []
    q_idx = 0
    for band in ("high", "medium", "low"):
        qs = by_priority.get(band, [])
        if not qs:
            continue
        band_class = {"high": "warn", "medium": "na", "low": "na"}[band]
        band_label = {"high": "Priority 1 — Ask first", "medium": "Priority 2 — Ask in follow-up", "low": label("priority3")}[band]
        q_sections.append(
            f'<h3 class="q-band"><span class="pill {band_class}">'
            f'{len(qs)}</span> {band_label}</h3>'
        )
        # Group by category within the band so the analyst can skim
        by_cat: dict[str, list[DDQuestion]] = defaultdict(list)
        for q in qs:
            by_cat[q.category].append(q)
        for cat in sorted(by_cat, key=_category_sort_key):
            q_sections.append(
                f'<details class="q-cat" open>'
                f'<summary><span class="q-cat-label">{escape(_category_label(cat))}</span> '
                f'<span class="q-cat-count">{len(by_cat[cat])}</span></summary>'
            )
            for q in by_cat[cat]:
                q_idx += 1
                follow = (
                    f'<div class="q-followup"><b>Probe further:</b> {escape(q.follow_up)}</div>'
                    if q.follow_up else ''
                )
                asks = _evidence_asks_for(q) or [label("response")]
                evidence_html = (
                    '<div class="q-evidence"><b>Attach / ask for:</b><ul>'
                    + "".join(f'<li>{escape(a)}</li>' for a in asks)
                    + '</ul></div>'
                )
                q_sections.append(
                    f'<div class="q-card" id="request-{q_idx}">'
                    f'<div class="q-head">'
                    f'<span class="q-num">{q_idx}.</span>'
                    f'<span class="q-id">{escape(q.id or "")}</span>'
                    + (f'<span class="q-dim">{escape(q.dimension.replace("_", " ").capitalize())}</span>'
                       if q.dimension else "")
                    + f'<span class="pill warn">{label("open")}</span></div>'
                    f'<div class="q-text">{escape(q.question)}</div>'
                    f'{follow}'
                    f'{evidence_html}'
                    f'<div class="q-answer"><b>Founder response:</b><div class="q-answer-slot">&nbsp;</div></div>'
                    f'</div>'
                )
            q_sections.append('</details>')

    if not questions_sorted:
        q_sections = [
            f'<div class="callout">{label("none" if has_scope else "no_checklist")}</div>'
        ]

    info_request_html = (
        '<section class="card" id="questionnaire">'
        '<h2 class="section-title">Information request (questionnaire to send)</h2>'
        '<p class="section-lede">Ordered first by severity, then by the '
        'natural DD sequence (Thesis → ToC → What → Who → How-much → '
        'Contribution → Risk → Measurement → Governance → Sector → Exit). '
        'Each question lists the supporting documents to request alongside '
        'the answer.</p>'
        + "".join(q_sections)
        + (f'<p class="questionnaire-footer">{label("reply_note")}</p>' if questions_sorted else "")
        + '</section>'
    )

    # --- Section: Evidence / document gaps -----------------------------
    doc_counter: Counter = Counter()
    doc_examples: dict[str, list[str]] = defaultdict(list)
    for q in questions_sorted:
        for a in _evidence_asks_for(q):
            doc_counter[a] += 1
            if len(doc_examples[a]) < 2:
                doc_examples[a].append(q.question)

    if doc_counter:
        rows_html = "".join(
            f'<tr>'
            f'<td><b>{escape(doc)}</b><div style="font-size:0.82em;color:var(--text-secondary);margin-top:2px">'
            f'e.g. &ldquo;{escape(doc_examples[doc][0])}&rdquo;</div></td>'
            f'<td><span class="pill warn">{count}</span></td>'
            f'<td><label><input type="checkbox"> Requested</label><br>'
            f'<label><input type="checkbox"> Received</label></td>'
            f'</tr>'
            for doc, count in doc_counter.most_common()
        )
        evidence_html = (
            '<section class="card" id="evidence-gaps">'
            '<h2 class="section-title">Evidence &amp; document gaps</h2>'
            '<p class="section-lede">Consolidated list of supporting documents '
            'the founder should provide. Each row aggregates all questions that '
            'need the same class of evidence, so you can request them in a '
            'single email.</p>'
            f'<p class="scope-note">{label("tracking")}</p>'
            '<table class="data"><thead><tr>'
            '<th>Document / evidence</th>'
            '<th># questions</th>'
            '<th>Status</th>'
            '</tr></thead><tbody>' + rows_html + '</tbody></table>'
            '</section>'
        )
    else:
        evidence_html = (
            '<section class="card" id="evidence-gaps">'
            '<h2 class="section-title">Evidence &amp; document gaps</h2>'
            f'<div class="callout">{label("response" if questions_sorted else "none" if has_scope else "no_checklist")}</div>'
            '</section>'
        )

    # --- Section: Overview / coverage snapshot -------------------------
    pct = max(0, min(100, int(result.coverage_pct)))
    coverage_detail = f"{result.coverage_pct:.1f}%" if has_scope else "—"
    overview = (
        '<section class="card" id="overview">'
        '<h2 class="section-title">Coverage snapshot</h2>'
        '<p class="section-lede">Where the submitted document already '
        'answers the checklist. Full category breakdown is further below.</p>'
        '<h3>Overall coverage</h3>'
        '<div class="bar-track" style="height:14px">'
        f'<div class="bar-fill coverage" style="width:{pct}%"></div></div>'
        f'<p style="margin-top:6px;font-size:0.88em;color:var(--text-secondary)">'
        f'<b>{coverage_detail}</b> of {result.total_questions} '
        f'checklist questions addressed · avg evidence level '
        f'<b>{avg}</b>.</p>'
        '</section>'
    )

    # --- Section: Category roll-up -------------------------------------
    cat_body = ""
    for cat, addr_n, total, pct_cat, hi in cat_rows:
        p = max(0, min(100, int(pct_cat)))
        cov_colour = "coverage"
        hi_cell = (
            f'<span class="pill warn">{hi}</span>' if hi
            else '<span style="color:var(--text-secondary)">—</span>'
        )
        cat_body += (
            f'<tr><td><b>{escape(_category_label(cat))}</b></td>'
            f'<td>{addr_n}/{total}</td>'
            f'<td style="min-width:180px"><div class="bar-track">'
            f'<div class="bar-fill {cov_colour}" style="width:{p}%"></div></div></td>'
            f'<td>{pct_cat:.0f}%</td>'
            f'<td>{hi_cell}</td></tr>'
        )
    category_html = (
        '<section class="card" id="categories">'
        '<h2 class="section-title">Coverage by category</h2>'
        '<p class="section-lede">Worst-covered categories with high-priority '
        'gaps float to the top.</p>'
        '<table class="data"><thead><tr>'
        '<th>Category</th><th>Addressed / Total</th><th>Coverage</th><th>%</th>'
        '<th>High-priority gaps</th>'
        '</tr></thead><tbody>' + cat_body + '</tbody></table></section>'
    )

    # --- Section: Addressed questions (appendix) -----------------------
    by_level: dict[int, list[DDQuestionMatch]] = defaultdict(list)
    for m in result.addressed:
        by_level[m.evidence_level].append(m)

    addressed_inner: list[str] = []
    if not has_scope:
        addressed_inner.append(f'<div class="callout">{label("no_checklist")}</div>')
    elif not result.addressed:
        addressed_inner.append(
            '<div class="callout warn">No checklist questions appear to be '
            'addressed in the supplied document.</div>'
        )
    else:
        for lvl in sorted(by_level.keys(), reverse=True):
            matches = by_level[lvl]
            band_kind, _ = _evidence_band(lvl)
            addressed_inner.append(
                f'<h3>Level {lvl} '
                f'<span class="pill {band_kind}">{len(matches)}</span> '
                f'<span style="font-weight:400;color:var(--text-secondary);font-size:0.9em">'
                f'· {escape(EVIDENCE_LEVELS.get(lvl, ""))}</span></h3>'
            )
            rows = "".join(
                f'<tr><td style="max-width:520px">{escape(m.question.question)}</td>'
                f'<td style="font-size:0.85em;color:var(--text-secondary)">{escape(_category_label(m.question.category))}</td>'
                f'{_passage_cell(m)}</tr>'
                for m in matches
            )
            addressed_inner.append(
                '<table class="data"><thead><tr>'
                '<th>Question</th><th>Category</th><th>Passage in the document</th>'
                '</tr></thead><tbody>' + rows + '</tbody></table>'
            )
    if has_scope and result.mentioned:
        rows = "".join(
            f'<tr><td style="max-width:520px">{escape(m.question.question)}</td>'
            f'<td style="font-size:0.85em;color:var(--text-secondary)">{escape(_category_label(m.question.category))}</td>'
            f'{_passage_cell(m)}</tr>'
            for m in result.mentioned
        )
        addressed_inner.append(
            '<h3>Mentioned, not answered</h3>'
            '<p class="section-lede">The subject comes up only in passing, so these questions stay open and do not '
            'count as coverage.</p>'
            '<table class="data"><thead><tr>'
            '<th>Question</th><th>Category</th><th>Passage in the document</th>'
            '</tr></thead><tbody>' + rows + '</tbody></table>'
        )
    addressed_html = (
        '<section class="card" id="addressed">'
        '<details open>'
        '<summary><h2 class="section-title" style="display:inline-block;margin:0">'
        'Questions already addressed (appendix)</h2></summary>'
        '<p class="section-lede">Audit-trail of what the auto-matcher picked '
        'up, grouped by NESTA evidence level. Inspect if you want to sanity-'
        'check any match before approving.</p>'
        + "".join(addressed_inner) +
        '</details>'
        '</section>'
    )

    # --- Section: Evidence legend --------------------------------------
    legend_rows = "".join(
        f'<tr><td><b>{lvl}</b></td><td>{escape(description)}</td></tr>'
        for lvl, description in EVIDENCE_LEVELS.items()
    )
    legend_html = (
        '<section class="card" id="legend">'
        '<h2 class="section-title">Evidence level reference</h2>'
        '<p class="section-lede">NESTA Standards of Evidence — used to grade '
        'every matched question.</p>'
        '<table class="data"><thead><tr><th>Level</th><th>Description</th></tr></thead><tbody>'
        + legend_rows + '</tbody></table></section>'
    )

    sections = [
        ("risks",          "Key risk areas"),
        *([("follow-up", label("follow_up"))] if follow_up else []),
        ("questionnaire",  "Information request"),
        ("evidence-gaps",  "Evidence &amp; document gaps"),
        ("overview",       "Coverage snapshot"),
        ("categories",     "By category"),
        ("addressed",      "Addressed (appendix)"),
        ("legend",         "Evidence levels"),
    ]
    toc = render_toc([(anchor, f"{i}. {title}") for i, (anchor, title) in enumerate(sections, 1)])

    body = (
        '<div class="page dd-paper">'
        f'{toc}'
        '<div class="memo-main">'
        f'{hero}'
        f'{strip}'
        f'{render_kpi_strip(kpis)}'
        f'{risk_html}'
        f'{follow_up}'
        f'{info_request_html}'
        f'{evidence_html}'
        f'{overview}'
        f'{category_html}'
        f'{addressed_html}'
        f'{legend_html}'
        f'{render_footer("DD Questionnaire Helper — review with the investment team before sending.")}'
        '</div>'
        '</div>'
    )

    return wrap_document(
        lang=lang,
        title=f"DD Questionnaire Helper — {company_name}",
        body_html=body,
        extra_head=review_head(),
    )


def save_dd_questionnaire_html(
    result: DDChecklistResult,
    path: str | Path,
    **kwargs,
) -> Path:
    """Render and persist the DD questionnaire helper HTML, returning its Path."""
    html = render_dd_questionnaire_html(result, **kwargs)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Word (.docx) renderer
# ---------------------------------------------------------------------------

def render_dd_questionnaire_docx(
    result: DDChecklistResult,
    path: str | Path,
    *,
    company_name: str = "Company",
    document_label: str = "Source document",
    reviewer: str | None = None,
    run_at: str | None = None,
) -> Path:
    """Render the DD Questionnaire Helper as an editable ``.docx`` file.

    Requires the optional dependency ``python-docx``. Raises ``ImportError``
    with a clear install hint otherwise.
    """
    try:
        from docx import Document  # type: ignore
        from docx.shared import Pt, RGBColor  # type: ignore
    except ImportError as exc:  # pragma: no cover — optional
        raise ImportError(
            "Word export requires the optional dependency 'python-docx'. "
            "Install with: pip install python-docx"
        ) from exc

    today = run_at or date.today().isoformat()
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)

    doc = Document()
    from impact_vision.impact.ic_memo import _DOCX_BRAND, _DOCX_MUTED, docx_house_style

    docx_house_style(doc, "Due diligence questionnaire")

    # --- Cover block ----------------------------------------------------
    doc.add_heading("Impact DD Questionnaire Helper", level=0)
    for label, value in (("Company", company_name), ("Source document", document_label),
                         ("Prepared", today), ("Assigned reviewer", reviewer or "Not assigned")):
        info = doc.add_paragraph()
        info.paragraph_format.space_after = Pt(2)
        info.add_run(f"{label}: ").bold = True
        info.add_run(value)

    # --- Executive summary ---------------------------------------------
    doc.add_heading("Executive summary", level=1)
    summary = doc.add_paragraph()
    summary.add_run(f"{len(result.unanswered)} open questions").bold = True
    summary.add_run(f", including {len(result.high_priority_gaps)} high priority. ")
    summary.add_run(
        f"Checklist coverage: {result.coverage_pct:.1f}% "
        f"({len(result.addressed)} of {result.total_questions} matched). "
    )
    if result.addressed:
        summary.add_run(f"Average NESTA evidence level for matches: {result.avg_evidence_level:.1f}/5. ")
    summary.add_run("A text match is a lead to check, not a verified answer.")

    # --- Key risk areas -------------------------------------------------
    cat_rows = _category_rollup(result.addressed, result.unanswered)
    risk_rows = [r for r in cat_rows if r[4] > 0 or r[3] < 40.0][:5] or cat_rows[:3]
    doc.add_heading("Key risk areas", level=1)
    for cat, addr_n, total, pct_cat, hi in risk_rows:
        para = doc.add_paragraph(style="List Bullet")
        run = para.add_run(_category_label(cat))
        run.bold = True
        para.add_run(
            f": {addr_n}/{total} matched ({pct_cat:.0f}% coverage)"
            + (f", {hi} high-priority gap" + ("s" if hi != 1 else "") if hi else "")
        )

    # --- Information request -------------------------------------------
    doc.add_heading("Information request", level=1)
    doc.add_paragraph(
        "Start with the highest priority. For each response, give the source, reporting period "
        "and page or worksheet. Flag estimates and explain any gaps."
    )

    questions_sorted = sorted(result.unanswered, key=_question_sort_key)
    by_priority: dict[str, list[DDQuestion]] = defaultdict(list)
    for q in questions_sorted:
        by_priority[(q.priority or "medium").lower()].append(q)

    q_idx = 0
    for band in ("high", "medium", "low"):
        qs = by_priority.get(band, [])
        if not qs:
            continue
        band_label = {
            "high":   "Priority 1 — Ask first",
            "medium": "Priority 2 — Ask in follow-up",
            "low":    "Priority 3 — Nice to have",
        }[band]
        count_label = "question" if len(qs) == 1 else "questions"
        doc.add_heading(band_label + f" ({len(qs)} {count_label})", level=2)

        by_cat: dict[str, list[DDQuestion]] = defaultdict(list)
        for q in qs:
            by_cat[q.category].append(q)
        for cat in sorted(by_cat, key=_category_sort_key):
            doc.add_heading(_category_label(cat), level=3)
            for q in by_cat[cat]:
                q_idx += 1
                # Question header
                qp = doc.add_paragraph()
                qp.paragraph_format.keep_with_next = True
                qp.paragraph_format.space_before = Pt(5)
                num_run = qp.add_run(f"{q_idx}. ")
                num_run.bold = True
                num_run.font.color.rgb = RGBColor.from_string(_DOCX_BRAND)
                id_run = qp.add_run(f"[{q.id}] ")
                id_run.font.size = Pt(9)
                id_run.font.color.rgb = RGBColor.from_string(_DOCX_MUTED)
                main_run = qp.add_run(q.question)
                main_run.bold = True

                if q.follow_up:
                    fp = doc.add_paragraph()
                    fp.paragraph_format.keep_with_next = True
                    fr = fp.add_run("Probe further: ")
                    fr.italic = True
                    fr.bold = True
                    fp.add_run(q.follow_up).italic = True

                asks = _evidence_asks_for(q)
                if asks:
                    prompt = doc.add_paragraph("Supporting documents", style="Intense Quote")
                    prompt.paragraph_format.keep_with_next = True
                    for ask in asks:
                        item = doc.add_paragraph(ask, style="List Bullet")
                        item.paragraph_format.keep_with_next = True

                resp = doc.add_paragraph()
                resp.paragraph_format.keep_with_next = True
                rr = resp.add_run("Founder response:")
                rr.bold = True
                rr.font.color.rgb = RGBColor.from_string(_DOCX_BRAND)
                resp_box = doc.add_paragraph(" ")
                resp_box.paragraph_format.left_indent = Pt(18)
                resp_box.paragraph_format.space_after = Pt(12)

    if not questions_sorted:
        doc.add_paragraph(
            "No unmatched questions. Review the source evidence for each match."
        )

    # --- Evidence / document gaps --------------------------------------
    doc.add_heading("Evidence & document gaps (consolidated)", level=1)
    doc_counter: Counter = Counter()
    for q in questions_sorted:
        for a in _evidence_asks_for(q):
            doc_counter[a] += 1
    if doc_counter:
        for ask, count in doc_counter.most_common():
            bullet = doc.add_paragraph(style="List Bullet")
            r = bullet.add_run(f"☐ {ask}")
            r.bold = True
            bullet.add_run(f"  ({count} related question" + ("s" if count != 1 else "") + ")")
    else:
        doc.add_paragraph("No further documents suggested by the checklist.")

    # --- AI / automation disclosure (EU AI Act Art 50) ------------------
    from impact_vision.impact.ai_provenance import GENERIC_DISCLOSURE

    doc.add_heading("AI & automation disclosure", level=1)
    doc.add_paragraph(
        "Questions and coverage were generated by keyword rules over the source document "
        "(no generative AI). " + GENERIC_DISCLOSURE
    )

    # --- Sign-off block ------------------------------------------------
    doc.add_heading("Review record", level=1)
    doc.add_paragraph("Complete after checking the supporting documents.").paragraph_format.keep_with_next = True
    doc.add_paragraph("Reviewed by: _____________________").paragraph_format.keep_with_next = True
    doc.add_paragraph("Date reviewed: _____________________")

    doc.save(str(p))
    return p


# ---------------------------------------------------------------------------
# Backwards-compatible aliases (legacy DD coverage report API)
# ---------------------------------------------------------------------------

#: Historical name — kept so downstream callers keep working. Renders the
#: new DD Questionnaire Helper HTML.
render_dd_report_html = render_dd_questionnaire_html
save_dd_report_html = save_dd_questionnaire_html


__all__ = [
    "render_dd_questionnaire_html",
    "save_dd_questionnaire_html",
    "render_dd_questionnaire_docx",
    # Legacy aliases
    "render_dd_report_html",
    "save_dd_report_html",
]
