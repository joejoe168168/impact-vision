"""IC (Investment Committee) memo generator.

Produces a structured IC memo from an `Assessment`, an `IC gate scorecard`,
and an optional `FundThesis`. Outputs in Markdown by default; if optional
deps are installed (`python-docx`, `python-pptx`), the same content is
emitted as Word / PowerPoint.

The Markdown is intentionally LP-friendly and follows a format that maps to
each common GP IC template (Sequoia / TPG Rise / generic), so a GP can paste
the output directly or pipe it through `pandoc` to their preferred format.
"""

from __future__ import annotations

import re

from datetime import date
from html import escape
from pathlib import Path
from typing import Any, Literal

from impact_vision.impact.deal_gate import DealScorecard, TargetCondition
from impact_vision.impact.fund_thesis import FundThesis, weighted_5d_overall, weighted_sdg_overall
from impact_vision.impact.models import Assessment
from impact_vision.impact.report_templates.report_v2 import (
    GRADE_CLASS,
    render_footer,
    render_hero,
    render_kpi_strip,
    render_toc,
    sdg_swatch,
    wrap_document,
)


def _fmt_pct(x: float) -> str:
    return f"{x:.1f}%"


def _fmt_score(x: float) -> str:
    return f"{x:.1f}/5"


def _gate2(expected_impact: dict | None) -> dict | None:
    """Methodology 2.0 gate, unless IMPACT_VISION_METHODOLOGY_VERSION=1."""
    from impact_vision.impact.expected_impact import methodology_mode

    gate = (expected_impact or {}).get("gate")
    return gate if gate and methodology_mode() == "2" else None


_GATE2_REC = {
    "ready": "Expected impact is quantified and the evidence is good enough for the investment committee.",
    "evidence_plan": "Not a negative finding: collect the evidence below, biggest effect on the answer first.",
    "fails_thesis": "Something found in the documents fails the fund's thesis.",
}


def _fund_label(scorecard: Any, thesis: Any) -> str:
    """The fund name, marked when it is only the bundled example thesis."""
    return f"{scorecard.fund} (bundled example thesis)" if getattr(thesis, "is_example", False) else scorecard.fund


def _suggested_conditions(expected_impact: dict | None) -> list[dict[str, str]]:
    from impact_vision.impact.expected_impact import suggest_conditions

    return suggest_conditions(expected_impact) if _gate2(expected_impact) else []


_CONDITIONS_LEDE = (
    "No binding impact targets have been set yet. Suggested conditions, drawn from the evidence plan and the "
    "company's own targets, for the committee to adopt, amend or drop:"
)


def _sig2(value: float) -> str:
    from impact_vision.impact.report_templates.decision_report import _sig

    return _sig(value)


def _impact_markdown(expected_impact: dict) -> list[str]:
    out = ["## Expected impact (methodology 2.0)"]
    eq = expected_impact.get("evidence_quality") or {}
    comp = expected_impact.get("data_completeness_pct")
    out.append(f"- **Evidence quality**: {eq.get('score', 0)}/100 ({eq.get('label', '')})"
               + (f" · **data completeness** {comp:.0f}%" if comp is not None else ""))
    for o in expected_impact.get("outcomes") or []:
        out.append(f"- **{o['kind'].title()}** ({o['stakeholder']}): P50 **{_sig2(o['p50'])}** {o['unit']} "
                   f"(P10 {_sig2(o['p10'])} – P90 {_sig2(o['p90'])}; {o['uncertainty']} uncertainty)")
    if not expected_impact.get("outcomes"):
        out.append("- No quantified outcome in the documents yet.")
    plan = expected_impact.get("evidence_plan") or []
    if plan:
        out.append("")
        out.append("**Evidence plan**")
        out += [f"{i}. {item['action']} — {item['why']}" for i, item in enumerate(plan[:3], 1)]
    out.append("")
    return out


def _impact_html(expected_impact: dict) -> str:
    eq = expected_impact.get("evidence_quality") or {}
    comp = expected_impact.get("data_completeness_pct")
    rows = "".join(
        f"<tr><td>{escape(o['kind'].title())} · {escape(o['stakeholder'])}</td>"
        f"<td class='num'><b>{_sig2(o['p50'])}</b></td><td class='num'>{_sig2(o['p10'])} – {_sig2(o['p90'])}</td>"
        f"<td>{escape(o['unit'])}</td><td>{escape(o['uncertainty'])}</td></tr>"
        for o in expected_impact.get("outcomes") or [])
    table = (f"<table class='data'><thead><tr><th>Outcome</th><th>P50</th><th>P10 – P90</th><th>Unit</th>"
             f"<th>Uncertainty</th></tr></thead><tbody>{rows}</tbody></table>" if rows else
             "<div class='callout warn'>No quantified outcome in the documents yet.</div>")
    plan = "".join(f"<li><b>{escape(i['action'])}</b> <span class='muted'>{escape(i['why'])}</span></li>"
                   for i in (expected_impact.get("evidence_plan") or [])[:3])
    return (
        "<section class='card' id='impact2'><h2 class='section-title'>Expected impact</h2>"
        f"<p>Evidence quality <b>{eq.get('score', 0)}/100</b> ({escape(str(eq.get('label', '')))})"
        + (f" · data completeness <b>{comp:.0f}%</b>" if comp is not None else "") + "</p>"
        + table + (f"<h3>Evidence plan</h3><ol>{plan}</ol>" if plan else "") + "</section>"
    )


def render_ic_memo_markdown(
    assessment: Assessment,
    scorecard: DealScorecard,
    thesis: FundThesis | None = None,
    *,
    dd_coverage_pct: float | None = None,
    greenwashing_score: float | None = None,
    greenwashing_classification: str | None = None,
    deal_size_eur_m: float | None = None,
    verdict_card: Any | None = None,
    proof_appendix: Any | None = None,
    target_conditions: list[TargetCondition] | None = None,
    expected_impact: dict | None = None,
) -> str:
    """Build a Markdown IC memo string."""
    company = assessment.company
    fd = assessment.five_dimensions
    sdgs = sorted(assessment.sdg_alignments, key=lambda a: a.score, reverse=True)
    today = date.today().isoformat()

    out: list[str] = []
    out.append(f"# Investment Committee Memo — {company.name or 'Unnamed Company'}")
    out.append("")
    out.append(f"- **Date**: {today}")
    out.append(f"- **Fund**: {_fund_label(scorecard, thesis)}")
    out.append(f"- **Sector**: {company.sector or 'n/a'}")
    if deal_size_eur_m is not None:
        out.append(f"- **Proposed deal size**: EUR {deal_size_eur_m:.1f}m")
    gate2 = _gate2(expected_impact)
    if gate2:
        out.append(f"- **IC gate result**: **{gate2['label']}** — {_GATE2_REC[gate2['state']]}")
        if gate2.get("note"):
            out.append(f"- **Note**: {gate2['note']}")
        out.append(f"- **Fund thesis checks**: {scorecard.display_status}")
    else:
        out.append(
            f"- **IC gate result**: **{scorecard.display_status}** — {scorecard.recommendation}"
        )
    out.append("")
    if expected_impact:
        out += _impact_markdown(expected_impact)

    out.append("## 1. Impact Thesis Fit")
    if thesis and not thesis.is_default:
        out.append(
            f"Fund thesis: *{thesis.name}* ({thesis.strategy}, vintage {thesis.vintage_year})"
        )
        if thesis.is_example:
            from impact_vision.impact.fund_thesis import EXAMPLE_THESIS_NOTE

            out.append("")
            out.append(f"> **Example thesis.** {EXAMPLE_THESIS_NOTE}")
            out.append("")
        if fd:
            w5d = weighted_5d_overall(fd, thesis)
            out.append(
                f"- Fund-weighted 5D overall: **{w5d:.2f}/5** (unweighted: {_fmt_score(fd.overall_score)})"
            )
        if sdgs:
            wsdg = weighted_sdg_overall(sdgs, thesis)
            out.append(f"- Fund-weighted SDG score: **{wsdg:.1f}/100**")
    else:
        out.append(
            "*No fund thesis loaded — using equal-weight defaults. Set `data/fund_thesis.yaml` for fund-specific weighting.*"
        )
    out.append("")

    out.append("## 2. 5-Dimension Impact Score")
    if fd:
        out.append("| Dimension | Score | Provenance | Notes |")
        out.append("|---|---|---|---|")
        for dim_name, ds in (
            ("What", fd.what),
            ("Who", fd.who),
            ("How Much", fd.how_much),
            ("Contribution", fd.contribution),
            ("Risk", fd.risk),
        ):
            out.append(f"| {dim_name} | {_fmt_score(ds.score)} | {ds.provenance} | {ds.notes} |")
        out.append(
            f"| **Overall** | **{_fmt_score(fd.overall_score)}** | {fd.overall_provenance} | Grade: {fd.overall_grade} |"
        )
        if fd.recommendations:
            out.append("")
            out.append("**Recommendations:**")
            for r in fd.recommendations:
                out.append(f"- {r}")
    else:
        out.append("*No 5D assessment available.*")
    out.append("")

    out.append("## 3. SDG Alignment (top 5)")
    if sdgs:
        out.append("| SDG | Score | Targets matched | Provenance |")
        out.append("|---|---|---|---|")
        for a in sdgs[:5]:
            out.append(
                f"| SDG {a.goal} ({a.goal_name}) | {a.score:.0f}/100 "
                f"| {len(a.matched_targets)} | {a.provenance} ({a.scoring_basis}) |"
            )
    out.append("")

    out.append("## 4. Due Diligence Coverage")
    if dd_coverage_pct is not None:
        out.append(f"- Coverage: **{_fmt_pct(dd_coverage_pct)}**")
    else:
        out.append("- Coverage: *not run*")
    out.append("")

    out.append("## 5. Greenwashing & Authenticity")
    if greenwashing_score is not None:
        out.append(
            f"- Composite risk: **{greenwashing_score:.1f}/100**"
            + (f" — {greenwashing_classification}" if greenwashing_classification else "")
        )
        if verdict_card is not None:
            out.append(f"- Verdict: **{str(verdict_card.verdict).upper()}**")
            if getattr(verdict_card, "top_3_findings", None):
                out.append("")
                out.append("**Top concerns:**")
                for item in verdict_card.top_3_findings:
                    out.append(f"- {item}")
            if getattr(verdict_card, "next_steps", None):
                out.append("")
                out.append("**Recommended next steps:**")
                for item in verdict_card.next_steps:
                    out.append(f"- {item}")
    else:
        out.append("- *Greenwashing screen not run.*")
    out.append("")

    out.append("## 6. IC Gate Detail")
    out.append("| Check | Status | Actual | Threshold | Note |")
    out.append("|---|---|---|---|---|")
    for c in scorecard.checks:
        out.append(f"| {c.name} | {c.status} | {c.actual} | {c.threshold} | {c.message} |")
    out.append("")

    if scorecard.blocking_failures:
        out.append("### Blocking failures")
        for m in scorecard.blocking_failures:
            out.append(f"- ❌ {m}")
        out.append("")
    if scorecard.warnings_list:
        out.append("### Warnings")
        for m in scorecard.warnings_list:
            out.append(f"- ⚠️ {m}")
        out.append("")

    out.append("## 7. Impact targets as investment conditions")
    if target_conditions:
        out.append("| Metric | Baseline | Target | By period | Condition | Linked incentive |")
        out.append("|---|---:|---:|---|---|---|")
        for target in target_conditions:
            baseline = "n/a" if target.baseline is None else str(target.baseline)
            out.append(
                f"| {target.metric_id} | {baseline} | {target.target_value} | "
                f"{target.by_period} | {target.condition_kind} | "
                f"{target.linked_incentive or ''} |"
            )
    elif suggested := _suggested_conditions(expected_impact):
        from impact_vision.impact.expected_impact import CONDITION_LABELS

        out.append(f"*{_CONDITIONS_LEDE}*")
        out.append("")
        out.append("| Type | Suggested condition | When | Why |")
        out.append("|---|---|---|---|")
        for cond in suggested:
            out.append(f"| {CONDITION_LABELS.get(cond['type'], cond['type'])} | {cond['text']} | "
                       f"{cond['timing']} | {cond['basis']} |")
    else:
        out.append("*No binding impact targets were set as investment conditions.*")
    out.append("")

    out.append("## 8. Recommendation")
    if gate2:
        # One verdict in every format: the gate shown in the header, not the v1 thesis text.
        out.append(f"> **{gate2['label']}** — {_GATE2_REC[gate2['state']]}")
        if gate2.get("note"):
            out.append(">")
            out.append(f"> {gate2['note']}")
        out.append(">")
        out.append(f"> Fund thesis checks: {scorecard.display_status}")
    else:
        out.append(f"> {scorecard.recommendation}")
    out.append("")

    if proof_appendix is not None:
        out.append("## Appendix A. Proof of Rigor")
        out.append("")
        if getattr(proof_appendix, "reported_metrics", None):
            out.append("### Reported Metrics")
            out.append("| Metric | Value | Unit | Source | Verification | Evidence refs |")
            out.append("|---|---:|---|---|---|---|")
            for metric in proof_appendix.reported_metrics:
                refs = ", ".join(getattr(metric, "evidence_refs", []) or [])
                out.append(
                    f"| {metric.metric_id} | {metric.value} | {metric.unit or ''} | "
                    f"{metric.source or ''} | {metric.verification_status} | {refs} |"
                )
            out.append("")
        if getattr(proof_appendix, "unmeasured_claims", None):
            out.append("### Unmeasured Claims")
            out.append("| Claim | Gap | Why it matters |")
            out.append("|---|---|---|")
            for claim in proof_appendix.unmeasured_claims:
                out.append(f"| {claim.claim} | {claim.metric_gap} | {claim.why_it_matters} |")
            out.append("")
        if getattr(proof_appendix, "assumptions", None):
            out.append("### Assumptions")
            for item in proof_appendix.assumptions:
                out.append(f"- {item}")
            out.append("")
        if getattr(proof_appendix, "evidence_warnings", None):
            out.append("### Evidence Warnings")
            for item in proof_appendix.evidence_warnings:
                out.append(f"- {item}")
            out.append("")

    from impact_vision.impact.ai_provenance import ai_provenance_for_assessment

    out.append("---")
    out.append(f"*AI & automation disclosure: {ai_provenance_for_assessment(assessment).disclosure}*")
    from impact_vision.impact.methodology import stamp_text

    out.append(f"*{stamp_text(assessment.methodology)}*")
    out.append("*Generated by Impact Vision — review before submission.*")

    return "\n".join(out)


_DOCX_INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`)")
_DOCX_BRAND = "1C5CAB"


def _docx_runs(paragraph, text: str, *, size: float | None = None, color: str | None = None,
               italic: bool = False) -> None:  # noqa: ANN001
    """Add *text* to *paragraph*, turning **bold**, *italic* and `code` into real runs."""
    from docx.shared import Pt, RGBColor

    for part in _DOCX_INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            run.font.name = "Consolas"
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.italic = True
        else:
            run = paragraph.add_run(part)
        if italic:
            run.italic = True
        if size:
            run.font.size = Pt(size)
        if color:
            run.font.color.rgb = RGBColor.from_string(color)


def _docx_shade(cell, fill: str) -> None:  # noqa: ANN001
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    shading = OxmlElement("w:shd")
    shading.set(qn("w:val"), "clear")
    shading.set(qn("w:color"), "auto")
    shading.set(qn("w:fill"), fill)
    cell._tc.get_or_add_tcPr().append(shading)


def _docx_table(doc, rows: list[list[str]]) -> None:  # noqa: ANN001
    """A Markdown table as a real Word table: shaded bold header, light grid."""
    from docx.shared import Pt

    header, body = rows[0], rows[1:]
    table = doc.add_table(rows=1, cols=len(header))
    table.style = "Table Grid"
    for i, text in enumerate(header):
        cell = table.rows[0].cells[i]
        cell.text = ""
        _docx_runs(cell.paragraphs[0], text.replace("**", ""), size=9.5)
        for run in cell.paragraphs[0].runs:
            run.bold = True
        _docx_shade(cell, "E8EEF7")
    for row in body:
        cells = table.add_row().cells
        for i, text in enumerate(row[: len(header)]):
            cells[i].text = ""
            _docx_runs(cells[i].paragraphs[0], text, size=9.5)
    for row in table.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.paragraph_format.space_after = Pt(1)
    doc.add_paragraph()


def _docx_page_footer(doc, label: str) -> None:  # noqa: ANN001
    """'label · Page N' in the footer (a PAGE field Word fills in)."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    p = doc.sections[0].footer.paragraphs[0]
    run = p.add_run(f"{label} · Page ")
    run.font.size = Pt(8)
    run.font.color.rgb = RGBColor(0x6B, 0x6B, 0x6B)
    field = p.add_run()
    for tag, attr in (("w:fldChar", {"w:fldCharType": "begin"}),
                      ("w:instrText", None), ("w:fldChar", {"w:fldCharType": "end"})):
        el = OxmlElement(tag)
        if attr:
            for k, v in attr.items():
                el.set(qn(k), v)
        else:
            el.set(qn("xml:space"), "preserve")
            el.text = "PAGE"
        field._r.append(el)
    field.font.size = Pt(8)


def docx_house_style(doc, footer_label: str, *, marking: dict[str, Any] | None = None) -> None:  # noqa: ANN001
    """Shared Word look for every .docx deliverable: margins, Calibri, brand
    headings and a page-numbered footer."""
    from docx.shared import Cm, Pt, RGBColor

    from impact_vision.impact.ai_provenance import mark_docx

    mark_docx(doc, marking)  # machine-readable AI Act marking in the core properties
    section = doc.sections[0]
    section.left_margin = section.right_margin = Cm(2.2)
    section.top_margin = section.bottom_margin = Cm(2.0)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(4)
    for name, size in (("Title", 22), ("Heading 1", 14), ("Heading 2", 12), ("Heading 3", 11)):
        style = doc.styles[name]
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string("111111" if name == "Title" else _DOCX_BRAND)
    _docx_page_footer(doc, footer_label)


def render_ic_memo_docx(
    markdown: str,
    path: str | Path,
    *,
    marking: dict[str, Any] | None = None,
) -> Path:
    """Render an IC memo (Markdown) as a formatted Word document.

    Headings in the brand colour, **bold** / *italic* / `code` as real runs,
    Markdown tables as Word tables with a shaded header, a page-numbered
    footer, and the closing disclosure lines in small grey italics.
    Requires ``python-docx`` (the ``[office]`` extra).
    """
    try:
        from docx import Document  # type: ignore
    except ImportError as exc:
        raise ImportError(
            "Word export requires the optional dependency 'python-docx'. "
            "Install with: pip install python-docx"
        ) from exc

    doc = Document()
    docx_house_style(doc, "Impact Vision · IC memo", marking=marking)

    lines = markdown.splitlines()
    i = 0
    after_rule = False
    while i < len(lines):
        line = lines[i].rstrip()
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                _docx_table(doc, rows)
            continue
        i += 1
        if not line.strip() or line.strip() == ">":
            continue
        if line.strip() == "---":
            after_rule = True
            continue
        num_match = re.match(r"^\d+\.\s+(.*)$", line)
        if line.startswith("# "):
            doc.add_heading(line[2:].replace("**", ""), level=0)
        elif line.startswith("## "):
            doc.add_heading(line[3:].replace("**", ""), level=1)
        elif line.startswith("### "):
            doc.add_heading(line[4:].replace("**", ""), level=2)
        elif line.startswith("- "):
            _docx_runs(doc.add_paragraph(style="List Bullet"), line[2:])
        elif num_match:
            _docx_runs(doc.add_paragraph(style="List Number"), num_match.group(1))
        elif line.startswith("> "):
            _docx_runs(doc.add_paragraph(style="Intense Quote"), line[2:])
        elif after_rule:
            # Closing disclosure / provenance lines: small, grey, italic.
            _docx_runs(doc.add_paragraph(), line.strip("*"), size=8.5, color="6B6B6B", italic=True)
        else:
            _docx_runs(doc.add_paragraph(), line)

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(p))
    return p


def render_ic_memo_pptx(
    assessment: Assessment,
    scorecard: DealScorecard,
    thesis: FundThesis | None = None,
    path: str | Path = "ic_memo.pptx",
    *,
    expected_impact: dict | None = None,
) -> Path:
    """Render a 4-slide 16:9 widescreen IC summary deck.

    With ``expected_impact`` the gate slide shows the methodology 2 verdict,
    the expected-impact range and the first evidence-plan steps.

    Requires `python-pptx`.
    """
    try:
        from pptx import Presentation  # type: ignore
        from pptx.util import Inches, Pt
    except ImportError as exc:
        raise ImportError(
            "PowerPoint export requires 'python-pptx'. Install with: pip install python-pptx"
        ) from exc

    from impact_vision.impact.ai_provenance import (
        ai_provenance_for_assessment,
        machine_marking,
        mark_pptx,
    )

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    def _add_body_box(slide, top: float, height: float, text: str, *, font_pt: float = 13.5) -> None:  # noqa: ANN001
        tf = slide.shapes.add_textbox(Inches(0.75), Inches(top), Inches(11.8), Inches(height)).text_frame
        tf.word_wrap = True
        tf.text = text
        for paragraph in tf.paragraphs:
            for run in paragraph.runs:
                run.font.size = Pt(font_pt)

    # Slide 1: Title + Deal Metadata Subtitle
    blank = prs.slide_layouts[5]
    s1 = prs.slides.add_slide(blank)
    s1.shapes.title.text = f"IC Memo — {assessment.company.name or 'Unnamed'}"
    meta_parts = [
        p for p in (
            assessment.company.sector,
            assessment.company.geography,
            f"Fund: {_fund_label(scorecard, thesis)}",
            _stamp_text(assessment.methodology),
        ) if p
    ]
    if meta_parts:
        _add_body_box(s1, 2.2, 2.0, "\n".join(meta_parts), font_pt=14.0)

    # Slide 2: 5D
    s2 = prs.slides.add_slide(blank)
    s2.shapes.title.text = "5-Dimension Impact Score"
    if assessment.five_dimensions:
        fd = assessment.five_dimensions
        body = (
            f"Overall: {fd.overall_score:.1f}/5 ({fd.overall_grade})\n\n"
            f"What: {fd.what.score}/5  |  Who: {fd.who.score}/5  |  "
            f"How Much: {fd.how_much.score}/5  |  "
            f"Contribution: {fd.contribution.score}/5  |  Risk: {fd.risk.score}/5"
        )
        _add_body_box(s2, 1.6, 3.2, body, font_pt=14.0)

    # Slide 3: SDG
    s3 = prs.slides.add_slide(blank)
    s3.shapes.title.text = "SDG Alignment"
    sdg_lines = "\n".join(
        f"SDG {a.goal} ({a.goal_name}): {a.score:.0f}/100 ({a.confidence} confidence)"
        for a in sorted(assessment.sdg_alignments, key=lambda a: a.score, reverse=True)[:6]
    ) or "No material SDG alignments scored yet."
    _add_body_box(s3, 1.6, 4.5, sdg_lines, font_pt=13.5)

    # Slide 4: IC gate — the same verdict as the HTML and Word memos.
    gate2 = _gate2(expected_impact)
    s4 = prs.slides.add_slide(blank)
    s4.shapes.title.text = f"IC Gate: {gate2['label'] if gate2 else scorecard.display_status}"
    body = ""
    if gate2:
        body += _GATE2_REC[gate2["state"]] + "\n"
        if gate2.get("note"):
            body += gate2["note"] + "\n"
        for o in (expected_impact or {}).get("outcomes") or []:
            body += (f"Expected impact: {_sig2(o['p50'])} {o['unit']} "
                     f"(P10 {_sig2(o['p10'])} – P90 {_sig2(o['p90'])})\n")
        for item in (expected_impact or {}).get("evidence_plan", [])[:3]:
            body += f"• {item['action']}\n"
        body += f"\nFund thesis checks ({_fund_label(scorecard, thesis)}): {scorecard.display_status}\n"
    body += "\n".join(f"• {c.name}: {c.status}" for c in scorecard.checks)
    if not gate2:
        body += "\n\nRecommendation:\n" + scorecard.recommendation
    _add_body_box(s4, 1.5, 4.6, body, font_pt=12.5)

    # Every deliverable says how it was produced (EU AI Act Art 50) and under which methodology.
    prov = ai_provenance_for_assessment(assessment)
    mark_pptx(prs, machine_marking(prov))
    note = f"{prov.disclosure}\n{_stamp_text(assessment.methodology)}"
    box = s4.shapes.add_textbox(Inches(0.75), Inches(6.35), Inches(11.8), Inches(0.95)).text_frame
    box.word_wrap = True
    box.text = note
    for paragraph in box.paragraphs:
        for run in paragraph.runs:
            run.font.size = Pt(9)

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(p))
    return p


def _status_pill(status: str, *, data_gap: bool = False) -> str:
    if data_gap and status.lower() in {"fail", "warn"}:
        # Missing evidence is not a negative finding: amber "needs data", never red FAIL.
        return '<span class="pill warn">Needs data</span>'
    cls = {"pass": "pass", "warn": "warn", "fail": "fail"}.get(status.lower(), "na")
    return f'<span class="pill {cls}">{escape(status.upper())}</span>'


def _rec_tone(scorecard: Any) -> str:
    """Callout tone for the recommendation: green only when the deal passes."""
    if scorecard.overall_status == "pass":
        return "ok"
    if scorecard.overall_status == "warn" or getattr(scorecard, "evidence_status", "") == "insufficient":
        return "warn"
    return "danger"


def _gw_kind(score: float | None) -> tuple[str, str]:
    """Return (tile-kind, badge-label) for a greenwashing composite score."""
    if score is None:
        return "neutral", "not run"
    if score >= 70:
        return "fail", "high risk"
    if score >= 40:
        return "warn", "elevated"
    return "pass", "low risk"


def _stamp_text(stamp: dict[str, str]) -> str:
    from impact_vision.impact.methodology import stamp_text

    return stamp_text(stamp)


def _ai_disclosure(assessment: Assessment) -> str:
    from impact_vision.impact.ai_provenance import ai_provenance_for_assessment

    return ai_provenance_for_assessment(assessment).disclosure


def render_ic_memo_html(
    assessment: Assessment,
    scorecard: DealScorecard,
    thesis: FundThesis | None = None,
    *,
    dd_coverage_pct: float | None = None,
    greenwashing_score: float | None = None,
    greenwashing_classification: str | None = None,
    deal_size_eur_m: float | None = None,
    verdict_card: Any | None = None,
    proof_appendix: Any | None = None,
    target_conditions: list[TargetCondition] | None = None,
    expected_impact: dict | None = None,
    lang: str = "en",
) -> str:
    """Render the IC memo as a self-contained, print-ready HTML document.

    Uses the shared v2 chrome (hero + KPI strip + sticky TOC + callouts)
    so the output can be shared with LPs or archived in the signed feed
    without depending on Markdown renderers.
    """
    company = assessment.company
    fd = assessment.five_dimensions
    sdgs = sorted(assessment.sdg_alignments, key=lambda a: a.score, reverse=True)
    today = date.today().isoformat()
    top = sdgs[0] if sdgs else None

    # --- Hero -------------------------------------------------------
    meta = [("Date", today), ("Fund", _fund_label(scorecard, thesis))]
    if company.sector:
        meta.append(("Sector", company.sector))
    if getattr(company, "geography", ""):
        meta.append(("Geography", company.geography))
    if deal_size_eur_m is not None:
        meta.append(("Deal size", f"EUR {deal_size_eur_m:.1f}m"))
    gate2 = _gate2(expected_impact)
    meta.append(("IC gate", gate2["label"] if gate2 else scorecard.display_status))

    hero = render_hero(
        eyebrow="Investment Committee Memo",
        title=escape(company.name or "Unnamed Company"),
        subtitle=escape(_GATE2_REC[gate2["state"]] if gate2 else (scorecard.recommendation or "")),
        meta=meta,
        tags=(company.impact_themes or [])[:6],
    )

    # --- KPI strip --------------------------------------------------
    kpis: list[dict] = []
    gate_kind = {"pass": "pass", "warn": "warn", "fail": "fail"}.get(
        scorecard.overall_status,
        "neutral",
    )
    if scorecard.evidence_status == "insufficient":
        gate_kind = "warn"
    insufficient = scorecard.evidence_status == "insufficient"
    if gate2:
        eq = (expected_impact or {}).get("evidence_quality") or {}
        kpis.append({
            "label": "IC Gate",
            "value": {"ready": "READY", "evidence_plan": "EVIDENCE PLAN", "fails_thesis": "FAILS"}[gate2["state"]],
            "sub": f"evidence quality {eq.get('score', 0)}/100 · thesis checks: {scorecard.display_status.lower()}",
            "kind": {"ready": "pass", "evidence_plan": "warn", "fails_thesis": "fail"}[gate2["state"]],
        })
        head = (expected_impact or {}).get("outcomes") or []
        if head:
            kpis.append({"label": "Expected impact", "value": _sig2(head[0]["p50"]),
                         "sub": f"{head[0]['unit']} · P10 {_sig2(head[0]['p10'])} – P90 {_sig2(head[0]['p90'])}",
                         "kind": "neutral"})
    else:
        kpis.append(
            {
                "label": "IC Gate",
                # "INSUFFICIENT EVIDENCE" doesn't fit a tile; the sub-line says why.
                "value": "NOT READY" if insufficient else scorecard.display_status,
                "sub": ("insufficient evidence · " if insufficient else "")
                + f"{len(scorecard.checks)} checks · "
                + (f"{len(scorecard.blocking_failures)} need data"
                   if getattr(scorecard, "evidence_status", "") == "insufficient"
                   else f"{len(scorecard.blocking_failures)} fail")
                + f" / {len(scorecard.warnings_list)} warn",
                "kind": gate_kind,
            }
        )
    if fd:
        kpis.append(
            {
                "label": "5D Overall",
                "value": f'<span class="{GRADE_CLASS.get(fd.overall_grade, "")}">'
                f'{fd.overall_score:.1f}<span style="font-size:0.55em;color:var(--text-muted)">/5</span></span>',
                "sub": f"Grade {fd.overall_grade} · {fd.overall_provenance}",
                "kind": "pass"
                if fd.overall_score >= 3.5
                else "warn"
                if fd.overall_score >= 2.5
                else "neutral",
            }
        )
    if top:
        kpis.append(
            {
                "label": "Top SDG",
                "value": f"SDG {top.goal}",
                "sub": f"{top.goal_name} · {top.score:.0f}/100",
                "kind": "pass" if top.score >= 60 else "warn" if top.score >= 30 else "neutral",
            }
        )
    if dd_coverage_pct is not None:
        kpis.append(
            {
                "label": "DD Coverage",
                "value": f"{dd_coverage_pct:.0f}%",
                "sub": "Checklist addressed",
                "kind": "pass"
                if dd_coverage_pct >= 70
                else "warn"
                if dd_coverage_pct >= 40
                else "fail",
            }
        )
    gw_kind, gw_badge = _gw_kind(greenwashing_score)
    kpis.append(
        {
            "label": "Greenwashing risk",
            "value": f"{greenwashing_score:.0f}/100" if greenwashing_score is not None else "—",
            "sub": greenwashing_classification or "",
            "badge": gw_badge,
            "badge_kind": gw_kind,
            "kind": gw_kind,
        }
    )

    # --- Section: Thesis fit ---------------------------------------
    thesis_html: list[str] = [
        '<section class="card" id="thesis-fit"><h2 class="section-title">Impact thesis fit</h2>'
    ]
    if thesis and not thesis.is_default:
        thesis_html.append(
            f'<p class="section-lede">Fund thesis: <b>{escape(thesis.name)}</b> '
            f"({escape(thesis.strategy or '')}, vintage {thesis.vintage_year}).</p>",
        )
        if thesis.is_example:
            from impact_vision.impact.fund_thesis import EXAMPLE_THESIS_NOTE

            thesis_html.append(
                f'<div class="callout warn"><b>Example thesis.</b> {escape(EXAMPLE_THESIS_NOTE)}</div>')
        thesis_html.append('<div class="cards-row">')
        if fd:
            w5d = weighted_5d_overall(fd, thesis)
            thesis_html.append(
                f'<div class="score-card"><div class="value">{w5d:.2f}<span '
                f'style="font-size:0.45em;color:var(--text-muted)">/5</span></div>'
                f'<div class="label">Fund-weighted 5D</div></div>'
            )
        if sdgs:
            wsdg = weighted_sdg_overall(sdgs, thesis)
            thesis_html.append(
                f'<div class="score-card"><div class="value">{wsdg:.0f}<span '
                f'style="font-size:0.45em;color:var(--text-muted)">/100</span></div>'
                f'<div class="label">Fund-weighted SDG</div></div>'
            )
        thesis_html.append("</div>")
    else:
        thesis_html.append(
            '<div class="callout warn">No fund thesis loaded — using equal-weight defaults. '
            "Set <code>data/fund_thesis.yaml</code> for fund-specific weighting.</div>",
        )
    thesis_html.append("</section>")

    # --- Section: 5-Dimension ---------------------------------------
    five_d_html: list[str] = [
        '<section class="card" id="five-d"><h2 class="section-title">5-Dimension impact score</h2>'
    ]
    if fd:
        rows: list[str] = []
        for dim_name, ds in (
            ("What", fd.what),
            ("Who", fd.who),
            ("How Much", fd.how_much),
            ("Contribution", fd.contribution),
            ("Risk", fd.risk),
        ):
            pct = max(0, min(100, int(ds.score / 5 * 100)))
            rows.append(
                f"<tr><td><b>{dim_name}</b></td>"
                f"<td>{ds.score:.1f}</td>"
                f'<td style="min-width:160px"><div class="bar-track">'
                f'<div class="bar-fill coverage" style="width:{pct}%"></div></div></td>'
                f"<td>{escape(ds.provenance)}</td>"
                f'<td style="font-size:0.88em;color:var(--text-secondary)">{escape(ds.notes or "")}</td>'
                f"</tr>",
            )
        five_d_html.append(
            '<table class="data"><thead><tr>'
            "<th>Dimension</th><th>Score</th><th>Progress</th>"
            "<th>Provenance</th><th>Notes</th></tr></thead><tbody>"
            + "".join(rows)
            + "</tbody></table>",
        )
        if fd.recommendations:
            items = "".join(f"<li>{escape(r)}</li>" for r in fd.recommendations)
            five_d_html.append(f'<div class="callout"><b>Recommendations</b><ul>{items}</ul></div>')
    else:
        five_d_html.append('<div class="callout warn">No 5D assessment available.</div>')
    five_d_html.append("</section>")

    # --- Section: SDG ----------------------------------------------
    sdg_html: list[str] = [
        '<section class="card" id="sdg"><h2 class="section-title">SDG alignment (top 5)</h2>'
    ]
    if sdgs:
        pills = " ".join(sdg_swatch(a.goal, a.score) for a in sdgs[:5])
        sdg_html.append(f'<p class="section-lede">{pills}</p>')
        rows = "".join(
            f"<tr><td>SDG {a.goal} — {escape(a.goal_name)}</td>"
            f"<td>{a.score:.0f}/100</td>"
            f"<td>{len(a.matched_targets)}</td>"
            f'<td style="font-size:0.85em;color:var(--text-secondary)">'
            f"{escape(a.provenance)} ({escape(a.scoring_basis)})</td></tr>"
            for a in sdgs[:5]
        )
        sdg_html.append(
            '<table class="data"><thead><tr><th>SDG</th><th>Score</th>'
            "<th>Targets matched</th><th>Basis</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>",
        )
    else:
        sdg_html.append('<div class="callout">No SDG alignments computed.</div>')
    sdg_html.append("</section>")

    # --- Section: DD + greenwashing -------------------------------
    extras_html: list[str] = [
        '<section class="card" id="dd-gw"><h2 class="section-title">DD & greenwashing</h2>'
    ]
    if dd_coverage_pct is not None:
        pct = max(0, min(100, int(dd_coverage_pct)))
        band = "green" if dd_coverage_pct >= 70 else "orange" if dd_coverage_pct >= 40 else "red"
        extras_html.append(
            f"<h3>Due-diligence checklist coverage</h3>"
            f'<div class="bar-track" style="height:14px">'
            f'<div class="bar-fill {band}" style="width:{pct}%"></div></div>'
            f'<p style="margin-top:6px;font-size:0.88em;color:var(--text-secondary)">'
            f"{dd_coverage_pct:.1f}% of checklist items addressed in the document.</p>",
        )
    else:
        extras_html.append('<div class="callout">DD checklist coverage not run.</div>')

    if greenwashing_score is not None:
        kind = gw_kind
        extras_html.append(
            f"<h3>Greenwashing composite</h3>"
            f"<p>Composite risk: <b>{greenwashing_score:.1f}/100</b>"
            + (
                f' — <span class="pill {kind}">{escape(greenwashing_classification)}</span>'
                if greenwashing_classification
                else ""
            )
            + "</p>",
        )
        if verdict_card is not None:
            findings = "".join(
                f"<li>{escape(str(item))}</li>" for item in verdict_card.top_3_findings
            )
            strengths = "".join(
                f"<li>{escape(str(item))}</li>" for item in verdict_card.top_3_strengths
            )
            steps = "".join(f"<li>{escape(str(item))}</li>" for item in verdict_card.next_steps)
            verdict_kind = {"pass": "pass", "caution": "warn", "fail": "fail"}.get(
                verdict_card.verdict,
                "neutral",
            )
            extras_html.append(
                f'<div class="callout {verdict_kind}"><b>Impact credibility verdict: '
                f"{escape(str(verdict_card.verdict).upper())}</b>"
                f"<p>{escape(str(verdict_card.summary))}</p>"
                f'<div class="cards-row"><div><h4>Concerns</h4><ul>{findings}</ul></div>'
                f"<div><h4>Strengths</h4><ul>{strengths}</ul></div>"
                f"<div><h4>Next steps</h4><ul>{steps}</ul></div></div></div>",
            )
    else:
        extras_html.append('<div class="callout">Greenwashing screen not run.</div>')
    extras_html.append("</section>")

    proof_html = ""
    if proof_appendix is not None:
        proof_parts: list[str] = [
            '<section class="card" id="proof">',
            '<h2 class="section-title">Proof of rigor</h2>',
        ]
        if getattr(proof_appendix, "reported_metrics", None):
            rows = "".join(
                f"<tr><td>{escape(metric.metric_id)}</td>"
                f"<td>{escape(str(metric.value))}</td>"
                f"<td>{escape(str(metric.unit or ''))}</td>"
                f"<td>{escape(str(metric.source or ''))}</td>"
                f"<td>{escape(str(metric.verification_status))}</td></tr>"
                for metric in proof_appendix.reported_metrics
            )
            proof_parts.append(
                '<h3>Reported metrics</h3><table class="data"><thead><tr>'
                "<th>Metric</th><th>Value</th><th>Unit</th><th>Source</th>"
                f"<th>Verification</th></tr></thead><tbody>{rows}</tbody></table>",
            )
        if getattr(proof_appendix, "unmeasured_claims", None):
            rows = "".join(
                f"<tr><td>{escape(claim.claim)}</td><td>{escape(claim.metric_gap)}</td>"
                f"<td>{escape(claim.why_it_matters)}</td></tr>"
                for claim in proof_appendix.unmeasured_claims
            )
            proof_parts.append(
                '<h3>Unmeasured claims</h3><table class="data"><thead><tr>'
                f"<th>Claim</th><th>Gap</th><th>Why it matters</th></tr></thead><tbody>{rows}</tbody></table>",
            )
        if getattr(proof_appendix, "assumptions", None):
            items = "".join(f"<li>{escape(str(item))}</li>" for item in proof_appendix.assumptions)
            proof_parts.append(
                f'<div class="callout warn"><b>Assumptions</b><ul>{items}</ul></div>'
            )
        if getattr(proof_appendix, "evidence_warnings", None):
            items = "".join(
                f"<li>{escape(str(item))}</li>" for item in proof_appendix.evidence_warnings
            )
            proof_parts.append(
                f'<div class="callout"><b>Evidence warnings</b><ul>{items}</ul></div>'
            )
        proof_parts.append("</section>")
        proof_html = "".join(proof_parts)

    # --- Section: IC Gate detail -----------------------------------
    gate_rows = "".join(
        f"<tr><td>{escape(c.name)}</td>"
        f"<td>{_status_pill(c.status, data_gap=getattr(c, 'data_gap', False))}</td>"
        f"<td>{escape(str(c.actual))}</td>"
        f"<td>{escape(str(c.threshold))}</td>"
        f'<td style="font-size:0.88em;color:var(--text-secondary)">{escape(c.message)}</td></tr>'
        for c in scorecard.checks
    )
    gate_html: list[str] = [
        '<section class="card" id="gate"><h2 class="section-title">IC gate detail</h2>',
        '<table class="data"><thead><tr><th>Check</th><th>Status</th>'
        "<th>Actual</th><th>Threshold</th><th>Note</th></tr></thead>"
        f"<tbody>{gate_rows}</tbody></table>",
    ]
    if scorecard.blocking_failures:
        items = "".join(f"<li>{escape(m)}</li>" for m in scorecard.blocking_failures)
        if getattr(scorecard, "evidence_status", "sufficient") == "insufficient":
            gate_html.append(
                '<div class="callout warn"><b>Evidence to collect before IC</b> '
                "(missing data, not negative findings)"
                f"<ul>{items}</ul></div>"
            )
        else:
            gate_html.append(
                f'<div class="callout danger"><b>Blocking failures</b><ul>{items}</ul></div>'
            )
    if scorecard.warnings_list:
        items = "".join(f"<li>{escape(m)}</li>" for m in scorecard.warnings_list)
        gate_html.append(f'<div class="callout warn"><b>Warnings</b><ul>{items}</ul></div>')
    gate_html.append("</section>")

    target_rows = "".join(
        "<tr>"
        f"<td>{escape(target.metric_id)}</td>"
        f"<td>{escape(str(target.baseline if target.baseline is not None else 'n/a'))}</td>"
        f"<td>{target.target_value}</td>"
        f"<td>{escape(target.by_period)}</td>"
        f"<td>{escape(target.condition_kind)}</td>"
        f"<td>{escape(target.linked_incentive or '')}</td>"
        "</tr>"
        for target in (target_conditions or [])
    )
    targets_html = [
        '<section class="card" id="target-conditions">'
        '<h2 class="section-title">Impact targets as investment conditions</h2>'
    ]
    if target_rows:
        targets_html.append(
            '<table class="data"><thead><tr><th>Metric</th><th>Baseline</th>'
            "<th>Target</th><th>By period</th><th>Condition</th>"
            f"<th>Linked incentive</th></tr></thead><tbody>{target_rows}</tbody></table>"
        )
    elif suggested := _suggested_conditions(expected_impact):
        from impact_vision.impact.expected_impact import CONDITION_LABELS

        rows_html = "".join(
            f"<tr><td>{escape(CONDITION_LABELS.get(c['type'], c['type']))}</td><td>{escape(c['text'])}</td>"
            f"<td>{escape(c['timing'])}</td><td>{escape(c['basis'])}</td></tr>" for c in suggested)
        targets_html.append(
            f'<p class="section-lede">{escape(_CONDITIONS_LEDE)}</p>'
            '<table class="data"><thead><tr><th>Type</th><th>Suggested condition</th><th>When</th>'
            f"<th>Why</th></tr></thead><tbody>{rows_html}</tbody></table>"
        )
    else:
        targets_html.append(
            '<div class="callout warn">No binding impact targets were set as '
            "investment conditions.</div>"
        )
    targets_html.append("</section>")

    # --- Section: Recommendation ----------------------------------
    rec_html = (
        '<section class="card" id="rec">'
        '<h2 class="section-title">Recommendation</h2>'
        + (f'<div class="callout {"ok" if gate2["state"] == "ready" else "danger" if gate2["state"] == "fails_thesis" else "warn"}" '
           f'style="font-size:1.02em"><b>{escape(gate2["label"])}</b> — {escape(_GATE2_REC[gate2["state"]])}</div>'
           + (f'<p class="verdict-note"><b>Note:</b> {escape(gate2["note"])}</p>' if gate2.get("note") else "")
           + f'<p class="muted">Fund thesis checks: {escape(scorecard.display_status)}</p>'
           if gate2 else
           f'<div class="callout {_rec_tone(scorecard)}" style="font-size:1.02em"><b>{scorecard.display_status}</b> '
           f"— {escape(scorecard.recommendation)}</div>")
        + "</section>"
    )

    toc_items = [
        *([("impact2", "Expected impact")] if expected_impact else []),
        ("thesis-fit", "1. Thesis fit"),
        ("five-d", "2. 5-Dimension"),
        ("sdg", "3. SDG alignment"),
        ("dd-gw", "4. DD & greenwashing"),
        ("gate", "5. IC gate detail"),
        ("target-conditions", "6. Impact target conditions"),
        ("rec", "7. Recommendation"),
    ]
    if proof_appendix is not None:
        toc_items.append(("proof", "8. Proof of rigor"))
    toc = render_toc(toc_items)

    body = (
        '<div class="page">'
        f"{toc}"
        '<div class="memo-main">'
        f"{hero}"
        f"{render_kpi_strip(kpis)}"
        f"{_impact_html(expected_impact) if expected_impact else ''}"
        f"{''.join(thesis_html)}"
        f"{''.join(five_d_html)}"
        f"{''.join(sdg_html)}"
        f"{''.join(extras_html)}"
        f"{''.join(gate_html)}"
        f"{''.join(targets_html)}"
        f"{rec_html}"
        f"{proof_html}"
        f"{render_footer('Review before submission. Not investment advice. ' + _stamp_text(assessment.methodology), ai_disclosure=_ai_disclosure(assessment))}"
        "</div>"
        "</div>"
    )
    return wrap_document(
        lang=lang,
        title=f"IC Memo — {company.name or 'Unnamed'}",
        body_html=body,
    )


def render_ic_memo(
    assessment: Assessment,
    scorecard: DealScorecard,
    thesis: FundThesis | None = None,
    *,
    output_format: Literal["markdown", "html", "docx", "pptx"] = "markdown",
    path: str | Path | None = None,
    **kwargs,
) -> str | Path:
    """Single entry point — returns the rendered string or written file path.

    Supported formats: ``markdown`` (default), ``html``, ``docx``, ``pptx``.
    """
    if output_format == "html":
        html = render_ic_memo_html(assessment, scorecard, thesis, **kwargs)
        if path:
            p = Path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(html, encoding="utf-8")
            return p
        return html

    md = render_ic_memo_markdown(assessment, scorecard, thesis, **kwargs)
    if output_format == "markdown":
        if path:
            p = Path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(md, encoding="utf-8")
            return p
        return md
    if output_format == "docx":
        return render_ic_memo_docx(md, path or "ic_memo.docx")
    if output_format == "pptx":
        return render_ic_memo_pptx(assessment, scorecard, thesis, path or "ic_memo.pptx",
                                   expected_impact=kwargs.get("expected_impact"))
    raise ValueError(f"Unknown output_format: {output_format}")
