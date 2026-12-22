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
    stamp = expected_impact.get("methodology")
    version = stamp.get("methodology_version") if isinstance(stamp, dict) else None
    out = ["## Expected impact" + (f" (methodology {version})" if version else "")]
    eq = expected_impact.get("evidence_quality") or {}
    comp = expected_impact.get("data_completeness_pct")
    out.append(f"- **Evidence quality**: {eq.get('score', 0)}/100 ({eq.get('label', '')})"
               + (f" · **data completeness** {comp:.0f}%" if comp is not None else ""))
    for o in expected_impact.get("outcomes") or []:
        kind, stakeholder = o["kind"].title(), o["stakeholder"]
        label = "" if kind.casefold() == str(stakeholder).casefold() else f" ({stakeholder})"
        out.append(f"- **{kind}**{label}: P50 **{_sig2(o['p50'])}** {o['unit']} "
                   f"(P10 {_sig2(o['p10'])} – P90 {_sig2(o['p90'])}; {o['uncertainty']} uncertainty)")
    if expected_impact.get("outcomes"):
        out.append("P50 is the modelled median. P10 to P90 covers the middle 80% of modelled values. "
                   "These estimates do not establish observed change.")
    if not expected_impact.get("outcomes"):
        out.append("- No quantified outcome in the documents yet.")
    plan = expected_impact.get("evidence_plan") or []
    if plan:
        out.append("")
        out.append("**Evidence plan**")
        out += [f"{i}. {item['action']} — {item['why']}" for i, item in enumerate(plan[:3], 1)]
    out.append("")
    return out


def _impact_html(expected_impact: dict, lang: str = "en") -> str:
    from impact_vision.impact.i18n_phrasebook import localize
    from impact_vision.impact.report_templates.decision_report import _outcome_label, _who
    from impact_vision.impact.report_templates.review_design import review_label

    rows = "".join(
        f"<tr><td>{escape(_outcome_label(o, lang))}"
        + (f" · {escape(_who(o['stakeholder'], lang))}" if o['stakeholder'] != o['unit'] else "")
        + "</td>"
        f"<td class='num'><b>{_sig2(o['p50'])}</b></td><td class='num'>{_sig2(o['p10'])} – {_sig2(o['p90'])}</td>"
        f"<td>{escape(localize(o['unit'], lang))}</td><td>{escape(o['uncertainty'])}</td></tr>"
        for o in expected_impact.get("outcomes") or [])
    table = (
        f'<p class="section-lede">{review_label("forecast", lang)}</p>'
        '<table class="data"><thead><tr><th>Outcome</th><th class="num">P50</th>'
        '<th class="num">P10 – P90</th><th>Unit</th><th>Uncertainty</th></tr></thead>'
        f'<tbody>{rows}</tbody></table>' if rows else
        '<div class="callout warn">No quantified outcome in the documents yet.</div>'
    )
    plan = "".join(
        f'<li><div><b>{escape(i["action"])}</b><span class="muted">{escape(i["why"])}</span></div></li>'
        for i in expected_impact.get("evidence_plan") or []
    )
    return (
        '<section class="card" id="impact2"><h2 class="section-title">Expected impact</h2>'
        + table + (f'<h3>Evidence plan</h3><ol class="worklist">{plan}</ol>' if plan else "")
        + "</section>"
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
    if gate2:
        out.append("These fund thesis checks are separate from the expected-impact gate shown above.")
        out.append("")
    out.append("| Check | Status | Actual | Threshold | Note |")
    out.append("|---|---|---|---|---|")
    for c in scorecard.checks:
        out.append(f"| {c.name} | {c.status} | {c.actual} | {c.threshold} | {c.message} |")
    out.append("")

    if scorecard.blocking_failures:
        out.append("### Thesis thresholds not met" if gate2 else "### Blocking failures")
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
_DOCX_INK = "112E43"
_DOCX_BRAND = "08665E"
_DOCX_MUTED = "485F6B"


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
    """Use native tables with repeated headers and room for explanatory text."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Emu, Pt

    header, body = rows[0], rows[1:]
    table = doc.add_table(rows=0, cols=len(header))
    table.autofit = False
    widths = {
        "Dimension": (19, 12, 18, 51),
        "SDG": (42, 13, 17, 28),
        "Check": (22, 11, 15, 19, 33),
        "Type": (17, 39, 18, 26),
    }.get(header[0], ())
    if len(widths) == len(header):
        section = doc.sections[0]
        available = section.page_width - section.left_margin - section.right_margin
        for column, pct in zip(table.columns, widths, strict=True):
            column.width = Emu(available * pct // 100)
    margins = OxmlElement("w:tblCellMar")
    for side in ("top", "left", "bottom", "right"):
        edge = OxmlElement(f"w:{side}")
        edge.set(qn("w:w"), "80" if side in ("top", "bottom") else "100")
        edge.set(qn("w:type"), "dxa")
        margins.append(edge)
    table._tbl.tblPr.append(margins)
    for index, values in enumerate([header, *body]):
        row = table.add_row()
        props = row._tr.get_or_add_trPr()
        props.append(OxmlElement("w:cantSplit"))
        if not index:
            props.append(OxmlElement("w:tblHeader"))
        for col, cell in enumerate(row.cells):
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.keep_with_next = not index
            if header[col] in {"Score", "Targets matched", "Baseline", "Target", "Value"}:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            value = values[col] if col < len(values) else ""
            _docx_runs(p, value, size=10, color="FFFFFF" if not index else _DOCX_INK)
            if not index:
                for run in p.runs:
                    run.bold = True
                _docx_shade(cell, _DOCX_INK)
            elif index % 2:
                _docx_shade(cell, "EFF4F5")


def _docx_page_footer(doc, label: str) -> None:  # noqa: ANN001
    """Keep the report type and review status visible on detached pages."""
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    section = doc.sections[0]
    width = section.page_width - section.left_margin - section.right_margin
    head, foot = section.header.paragraphs[0], section.footer.paragraphs[0]
    for p in (head, foot):
        # Do not inherit Word's centre tab, which would defeat right alignment.
        p.style = "Normal"
        p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
        p.paragraph_format.space_after = Pt(0)
    brand = head.add_run("IMPACT VISION")
    brand.bold = True
    brand.font.size = Pt(9)
    brand.font.color.rgb = RGBColor.from_string(_DOCX_BRAND)
    _docx_runs(head, f"\t{label}", size=9, color=_DOCX_INK)
    _docx_runs(foot, "Working document for review", size=9, color=_DOCX_MUTED)
    for prefix, code in (("\tPage ", "PAGE"), (" of ", "NUMPAGES")):
        _docx_runs(foot, prefix, size=9, color=_DOCX_MUTED)
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), code)
        foot._p.append(field)


def docx_house_style(doc, footer_label: str, *, marking: dict[str, Any] | None = None) -> None:  # noqa: ANN001
    """Shared A4 layout for the IC memo and editable DD questionnaire."""
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    from impact_vision.impact.ai_provenance import mark_docx

    mark_docx(doc, marking)
    doc.core_properties.title = footer_label[:255]
    doc.core_properties.subject = "Working document for review"
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.top_margin = section.bottom_margin = Cm(2.2)
    section.header_distance = section.footer_distance = Cm(1)
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string(_DOCX_INK)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.08
    normal.paragraph_format.widow_control = True
    for name, size in (("Title", 22), ("Heading 1", 15), ("Heading 2", 12),
                       ("Heading 3", 11), ("Intense Quote", 11)):
        style = doc.styles[name]
        for rule in style.element.xpath("./w:pPr/w:pBdr"):
            rule.getparent().remove(rule)
        for fonts in style.element.xpath("./w:rPr/w:rFonts"):
            for theme in ("asciiTheme", "hAnsiTheme"):
                fonts.attrib.pop(qn("w:" + theme), None)
        style.font.name = "Calibri"
        style.font.size = Pt(size)
        style.font.bold = name != "Intense Quote"
        style.font.italic = False
        color = _DOCX_INK if name in ("Title", "Heading 1") else _DOCX_BRAND
        style.font.color.rgb = RGBColor.from_string(color)
        fmt = style.paragraph_format
        fmt.keep_with_next = name != "Intense Quote"
        fmt.keep_together = True
        fmt.left_indent = fmt.right_indent = Pt(0)
        fmt.space_before = Pt(0 if name == "Title" else 5 if name == "Intense Quote" else 11)
        fmt.space_after = Pt(6)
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
        from docx.shared import Pt
    except ImportError as exc:
        raise ImportError(
            "Word export requires the optional dependency 'python-docx'. "
            "Install with: pip install python-docx"
        ) from exc

    doc = Document()
    docx_house_style(doc, "Investment committee memo", marking=marking)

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
        elif line.startswith("- **IC gate result**:"):
            p = doc.add_paragraph(style="Intense Quote")
            _docx_runs(p, line[2:], size=12)
        elif line.startswith(("- **Date**:", "- **Fund**:", "- **Sector**:",
                              "- **Proposed deal size**:", "- **Fund thesis checks**:", "- **Note**:")):
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(2)
            _docx_runs(p, line[2:], size=10, color=_DOCX_MUTED)
        elif line.startswith("- "):
            text = line[2:].removeprefix("❌ ").removeprefix("⚠️ ")
            _docx_runs(doc.add_paragraph(style="List Bullet"), text)
        elif num_match:
            _docx_runs(doc.add_paragraph(style="List Number"), num_match.group(1))
        elif line.startswith("> "):
            _docx_runs(doc.add_paragraph(style="Intense Quote"), line[2:])
        elif after_rule:
            # Closing disclosure / provenance lines: small, grey, italic.
            _docx_runs(doc.add_paragraph(), line.strip("*"), size=9, color=_DOCX_MUTED, italic=True)
        elif re.fullmatch(r"\*\*[^*]+\*\*", line):
            doc.add_heading(line[2:-2], level=2)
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
    from impact_vision.impact.report_templates.review_design import review_head, review_label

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

    hero = render_hero(
        eyebrow="Investment Committee Memo",
        title=escape(company.name or "Unnamed Company"),
        meta=meta,
        tags=(company.impact_themes or [])[:6],
    )

    # --- KPI strip --------------------------------------------------
    kpis: list[dict] = []
    if expected_impact:
        eq = expected_impact.get("evidence_quality") or {}
        completeness = expected_impact.get("data_completeness_pct")
        kpis.append({
            "label": "Evidence quality",
            "value": f"{escape(str(eq['score']))}/100" if eq.get("score") is not None else "—",
            "sub": escape(str(eq.get("label") or "")),
        })
        if completeness is not None:
            kpis.append({"label": review_label("completeness", lang), "value": f"{completeness:.0f}%"})
    if not gate2:
        kpis.append({
            "label": "IC Gate", "value": escape(scorecard.display_status),
            "sub": escape(scorecard.recommendation or ""),
        })
    if fd:
        kpis.append(
            {
                "label": "5D Overall",
                "value": f'<span class="{GRADE_CLASS.get(fd.overall_grade, "")}">'
                f'{fd.overall_score:.1f}<span style="font-size:0.55em;color:var(--text-muted)">/5</span></span>',
                "sub": escape(f"Grade {fd.overall_grade} · {fd.overall_provenance}"),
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
                "sub": escape(f"{top.goal_name} · {top.score:.0f}/100"),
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
            "sub": escape(greenwashing_classification or ""),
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
            f"({escape((thesis.strategy or '').replace('_', '-'))}, vintage {thesis.vintage_year}).</p>",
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
                f'<td style="font-size:0.88em;color:var(--text-secondary)">{escape((ds.notes or "").replace("=", " "))}</td>'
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
            f"{escape(a.provenance)} ({escape(a.scoring_basis.replace('_', ' '))})</td></tr>"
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
        band = "green" if dd_coverage_pct >= 70 else "orange"  # a gap in the documents, not a finding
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
        f'<p class="section-lede">{review_label("check_note", lang)}</p>' if gate2 else "",
        '<table class="data"><thead><tr><th>Check</th><th>Status</th>'
        "<th>Actual</th><th>Threshold</th><th>Note</th></tr></thead>"
        f"<tbody>{gate_rows}</tbody></table>",
    ]
    # With an evidence plan above, the shortfalls in this table are not repeated as "evidence".
    plan_shown = bool(gate2) and getattr(scorecard, "evidence_status", "sufficient") == "insufficient"
    if scorecard.blocking_failures and not plan_shown:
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

    # Present the decision before the diagnostics. Keep missing evidence distinct from
    # negative findings, and use only the supplied gate's reasons and explanatory note.
    tone = ({"ready": "ok", "evidence_plan": "warn", "fails_thesis": "danger"}[gate2["state"]]
            if gate2 else _rec_tone(scorecard))
    decision = gate2["label"] if gate2 else scorecard.display_status
    action = _GATE2_REC[gate2["state"]] if gate2 else (scorecard.recommendation or "")
    reasons = "".join(f"<li>{escape(str(reason))}</li>" for reason in (gate2 or {}).get("reasons", []))
    note = (gate2 or {}).get("note")
    rec_html = (
        f'<section class="review-strip {tone}" id="rec">'
        '<h2>Recommendation</h2>'
        f'<p class="decision">{escape(decision)}</p>'
        f'<p>{escape(action)}</p>'
        + (f'<div class="drivers"><b>{review_label("reasons", lang)}</b><ul>{reasons}</ul></div>'
           if reasons else "")
        + (f'<p class="verdict-note"><b>Note:</b> {escape(str(note))}</p>' if note else "")
        + f'<p class="scope-note">{review_label("gate_scope", lang)}</p></section>'
    )
    sections = [
        ("rec", "Recommendation", rec_html),
        *([("impact2", "Expected impact", _impact_html(expected_impact, lang))] if expected_impact else []),
        ("thesis-fit", "Thesis fit", "".join(thesis_html)),
        ("target-conditions", "Impact target conditions", "".join(targets_html)),
        ("gate", "IC gate detail", "".join(gate_html)),
        ("dd-gw", "DD &amp; greenwashing", "".join(extras_html)),
        ("five-d", "5-Dimension", "".join(five_d_html)),
        ("sdg", "SDG alignment", "".join(sdg_html)),
    ]
    if proof_html:
        sections.append(("proof", "Proof of rigor", proof_html))
    toc = render_toc([(anchor, f"{i}. {title}") for i, (anchor, title, _) in enumerate(sections, 1)])
    body = (
        '<div class="page ic-paper">'
        f"{toc}"
        '<div class="memo-main">'
        f"{hero}{rec_html}{render_kpi_strip(kpis)}"
        + "".join(content for _, _, content in sections[1:])
        + render_footer(
            "Review before submission. Not investment advice. " + escape(_stamp_text(assessment.methodology)),
            ai_disclosure=_ai_disclosure(assessment),
        )
        + "</div></div>"
    )
    return wrap_document(
        lang=lang,
        title=f"IC Memo — {company.name or 'Unnamed'}",
        body_html=body,
        extra_head=review_head(),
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
