"""Machine-readable exports of an impact report (W2.8).

One place for the three data formats an analyst opens next to the HTML/PDF:

* :func:`to_json` – the report payload with ``schema_version`` and an
  optional ``slim`` mode that drops evidence chains, catalog definitions and
  duplicated keys (the pig-farm payload shrinks ~6x, 160 KB to 27 KB).
* :func:`to_csv` – one tidy row per figure. ``Value`` keeps the display
  string (``2.3/5.0``) and ``Numeric`` / ``Max`` / ``Unit`` carry the number,
  so a spreadsheet can sort and chart without parsing text.
* :func:`write_xlsx` – a workbook with frozen headers, autofilters, sized
  columns, real numeric cells and a Methodology sheet.
"""
from __future__ import annotations

import copy
import csv
import io
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"

DIMENSIONS = ("what", "who", "how_much", "contribution", "risk")

# Keys that only matter for the full audit trail (or are duplicates).
_SLIM_DROP_TOP = ("sdg_alignment",)
_SLIM_DROP_SDG = ("evidence_chain", "scoring_basis")
_SLIM_GAP_KEEP = (
    "core_metric_set_basis", "core_metric_set_size", "metrics_reported",
    "metrics_missing", "coverage_percentage", "missing_by_dimension", "recommendations",
)

_NUMBER = re.compile(r"^\s*([-+]?\d[\d,]*(?:\.\d+)?)\s*(%|[^\d\s].*)?$")


def parse_number(value: Any) -> tuple[float | None, str]:
    """Split ``"1,200 tCO2e"`` into ``(1200.0, "tCO2e")``; non-numbers give ``(None, "")``."""
    if isinstance(value, bool):
        return None, ""
    if isinstance(value, (int, float)):
        return float(value), ""
    match = _NUMBER.match(str(value or ""))
    if not match:
        return None, ""
    try:
        number = float(match.group(1).replace(",", ""))
    except ValueError:
        return None, ""
    return number, (match.group(2) or "").strip()


def _num(value: Any) -> float | None:
    return parse_number(value)[0]


# ---------------------------------------------------------------- JSON


def slim_report(data: dict) -> dict:
    """A compact copy of *data* for pipelines: scores, claims and gaps without
    evidence chains, IRIS+ definitions or duplicated keys."""
    out = {k: copy.deepcopy(v) for k, v in data.items() if k not in _SLIM_DROP_TOP}
    for alignment in out.get("sdg_alignments", []) or []:
        for key in _SLIM_DROP_SDG:
            alignment.pop(key, None)
    gap = out.get("gap_analysis")
    if isinstance(gap, dict):
        slim_gap = {k: gap[k] for k in _SLIM_GAP_KEEP if k in gap}
        slim_gap["reported"] = [
            {"id": m.get("id"), "name": m.get("name"), "value": m.get("value", "")}
            for m in gap.get("reported", [])
        ]
        slim_gap["missing"] = [{"id": m.get("id"), "name": m.get("name")} for m in gap.get("missing", [])]
        out["gap_analysis"] = slim_gap
    fd = out.get("five_dimensions")
    if isinstance(fd, dict):
        fd.pop("overall_provenance", None)
        for name in DIMENSIONS:
            if isinstance(fd.get(name), dict):
                fd[name].pop("provenance", None)
    # Methodology 2.0 blocks: keep the numbers, drop factor tables and quotes.
    ei = out.get("expected_impact")
    if isinstance(ei, dict):
        ei["outcomes"] = [{k: o.get(k) for k in ("kind", "unit", "stakeholder", "p10", "p50", "p90",
                                                  "uncertainty", "evidence_level")} for o in ei.get("outcomes", [])]
        ei.pop("targets", None)
    neg = out.get("negative_impacts")
    if isinstance(neg, dict):
        out["negative_impacts"] = {"material_count": neg.get("material_count"), "items": [
            {k: r.get(k) for k in ("id", "score", "band", "controlled")} for r in neg.get("items", [])]}
    gw = out.get("greenwashing")
    if isinstance(gw, dict) and isinstance(gw.get("claims_review"), dict):
        review = gw["claims_review"]
        gw["claims_review"] = {"score": review.get("score"), "flagged": review.get("flagged"),
                               "top": [{"risk": c.get("risk"), "text": str(c.get("text", ""))[:120]}
                                       for c in review.get("claims", [])[:3]]}
    for claim in out.get("impact_claims", []) or []:
        if isinstance(claim, dict):
            claim.pop("entities", None)
    return out


def _stamp(data: dict) -> dict[str, str]:
    from impact_vision.impact.methodology import methodology_stamp

    return data.get("methodology") or methodology_stamp()


def methodology_rows() -> list[tuple[str, str]]:
    """Methodology sheet: fixed evidence/standards notes + rows generated from the YAML."""
    from impact_vision.impact.methodology import methodology_appendix

    fixed = {topic: text for topic, text in METHODOLOGY}
    return [
        ("Evidence", fixed["Evidence"]),
        *methodology_appendix(),
        ("Gap analysis", fixed["Gap analysis"]),
        ("IC gate", fixed["IC gate"]),
        ("Standards", fixed["Standards"]),
        ("Schema", fixed["Schema"]),
    ]


def _ai(data: dict):  # type: ignore[no-untyped-def]
    from impact_vision.impact.ai_provenance import ai_provenance_for_report

    return ai_provenance_for_report(data)


def to_json(data: dict, *, slim: bool = False, indent: int | None = 2) -> str:
    payload = slim_report(data) if slim else dict(data)
    payload = {"schema_version": SCHEMA_VERSION, "export_mode": "slim" if slim else "full", **payload}
    payload["ai_provenance"] = _ai(data).model_dump(mode="json")
    payload["methodology"] = _stamp(data)
    return json.dumps(payload, indent=indent, default=str, ensure_ascii=False)


# ---------------------------------------------------------------- CSV

CSV_HEADER = ["Section", "Metric", "Value", "Details", "Numeric", "Max", "Unit"]


def csv_rows(data: dict) -> list[list[Any]]:
    """Rows shared by the CSV export and the XLSX "All figures" sheet."""
    company = data.get("company", {}) or {}
    rows: list[list[Any]] = [
        ["Company", "Name", company.get("name", ""), "", None, None, ""],
        ["Company", "Generated", data.get("generated_at", ""), "", None, None, ""],
        ["Company", "AI disclosure", _ai(data).disclosure, "", None, None, ""],
        ["Company", "Methodology", _stamp(data)["methodology_version"], f"config {_stamp(data)['config_hash']}",
         None, None, ""],
    ]
    fd = data.get("five_dimensions")
    if fd:
        rows.append(["5D", "Overall Grade", fd.get("overall_grade", ""),
                     f"{fd.get('overall_score')}/5.0", fd.get("overall_score"), 5, "score"])
        for name in DIMENSIONS:
            dim = fd.get(name) or {}
            if dim:
                rows.append(["5D", dim.get("dimension", name), f"{dim.get('score')}/5.0",
                             dim.get("notes", ""), dim.get("score"), 5, "score"])
    for a in data.get("sdg_alignments", []) or []:
        if a.get("score", 0) > 0:
            rows.append(["SDG", f"SDG {a['goal']}", f"{a['score']}/100",
                         f"{a.get('confidence', '')} | metrics: {','.join(a.get('matched_metrics', [])[:3])}",
                         a["score"], 100, "score"])
    gw = data.get("greenwashing") or {}
    if "overall_score" in gw:
        rows.append(["Greenwashing", "Risk score", f"{gw['overall_score']}/100",
                     gw.get("classification", ""), gw["overall_score"], 100, "risk"])
    ga = data.get("gap_analysis")
    if ga:
        rows.append(["Gap", "Coverage", f"{ga.get('coverage_percentage')}%", "",
                     ga.get("coverage_percentage"), 100, "%"])
        for m in ga.get("missing", []):
            rows.append(["Gap", m["id"], "MISSING", m.get("name", ""), None, None, ""])
        for m in ga.get("reported", []):
            number, unit = parse_number(m.get("value", ""))
            rows.append(["Gap", m["id"], m.get("value", ""), m.get("name", ""), number, None, unit])
    for claim in data.get("impact_claims", []) or []:
        rows.append(["Claim", claim.get("category", "intent"), claim.get("text", ""),
                     "metrics: " + ",".join(str(m) for m in claim.get("mapped_metrics", [])),
                     None, None, ""])
    return rows + _decision_rows(data)


def _outcome_label(outcome: dict) -> str:
    kind = str(outcome.get("kind", "")).capitalize()
    who = outcome.get("stakeholder") or ""
    return f"{kind} · {who}" if who else kind


def _decision_rows(data: dict) -> list[list[Any]]:
    """What the IC reads first: gate, expected impact range, evidence plan, harms, contribution."""
    rows: list[list[Any]] = []
    ei = data.get("expected_impact") or {}
    gate = ei.get("gate") or {}
    if gate:
        rows.append(["Expected impact", "IC gate", gate.get("label", ""), "; ".join(gate.get("reasons") or []),
                     None, None, ""])
    for o in ei.get("outcomes") or []:
        label = _outcome_label(o)
        detail = f"{o.get('uncertainty', '')} uncertainty · evidence level {o.get('evidence_level', '')}"
        for point in ("p10", "p50", "p90"):
            rows.append(["Expected impact", f"{label} {point.upper()}", round(float(o[point]), 1), detail,
                         round(float(o[point]), 1), None, o.get("unit", "")])
    eq = ei.get("evidence_quality") or {}
    if eq:
        rows.append(["Expected impact", "Evidence quality", f"{eq.get('score')}/100", eq.get("label", ""),
                     eq.get("score"), 100, "score"])
    if ei.get("data_completeness_pct") is not None:
        rows.append(["Expected impact", "Data completeness", f"{ei['data_completeness_pct']}%",
                     "share of the sector's core metrics reported", ei["data_completeness_pct"], 100, "%"])
    stamp = ei.get("methodology") or {}
    if stamp:
        rows.append(["Expected impact", "Methodology", stamp.get("methodology_version", ""),
                     f"config {stamp.get('config_hash', '')} · {stamp.get('status', '')}".rstrip(" ·"),
                     None, None, ""])
    for i, item in enumerate(gate.get("plan") or [], 1):
        rows.append(["Evidence plan", f"Step {i}", item.get("action", ""), item.get("why", ""), None, None, ""])
    for item in (data.get("negative_impacts") or {}).get("items") or []:
        control = "control described" if item.get("controlled") else "no control described"
        rows.append(["Negative impact", item.get("impact", ""), item.get("band", ""),
                     f"severity {item.get('severity')} × likelihood {item.get('likelihood')} · {control} · "
                     f"affects {item.get('stakeholder', '')}", item.get("score"), 9, "score"])
    for h in (data.get("exclusions") or {}).get("hits") or []:
        rows.append(["Exclusion", h.get("label", ""), "FAILS" if h.get("kind") == "involvement"
                     and h.get("severity") == "mandatory" else "to confirm", h.get("sentence", ""), None, None, ""])
    for f in ei.get("plausibility") or []:
        rows.append(["Figure to check", f.get("kind", ""), f.get("action", ""), f.get("sentence", ""),
                     f.get("value"), f.get("limit"), ""])
    for c in data.get("figure_conflicts") or []:
        rows.append(["Figure conflict", c.get("metric_id", ""), " vs ".join(c.get("values") or []),
                     f"{c.get('name', '')} · the documents give two values".strip(" ·"),
                     c.get("difference_pct"), 100, "% apart"])
    split = data.get("contribution_split") or {}
    for side in ("enterprise", "investor"):
        block = split.get(side) or {}
        if "score" in block:
            rows.append(["Contribution", side.capitalize(), f"{block['score']}/100",
                         f"evidence level {block['evidence_level']}" if "evidence_level" in block else "",
                         block["score"], 100, "score"])
    return rows


# Excel reads a CSV as the local code page unless it starts with a byte-order
# mark, which turns Chinese claims into mojibake. Write CSV files with this.
CSV_ENCODING = "utf-8-sig"
# Keep tabs and line breaks; replace controls and code points not permitted in XML cells.
_INVALID_CELL_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


_NEGATIVE_NUMBER = re.compile(r"-\d[\d,]*(?:\.\d+)?%?")


def _formula_like(text: str) -> bool:
    """True when a spreadsheet could read *text* as an expression. A plain negative number is not one."""
    if _NEGATIVE_NUMBER.fullmatch(text):
        return False
    if text[:1] in ("\t", "\r"):
        return True
    # Check compatibility forms too, without changing the source spelling.
    for ch in unicodedata.normalize("NFKC", text):
        if ch.isspace() or unicodedata.category(ch) in {"Cc", "Cf"}:
            continue
        return ch in "=+-@"
    return False


def _csv_cell(value: Any) -> Any:
    """Quote expression-like text at the CSV boundary only. Do not stringify numbers."""
    if not isinstance(value, str):
        return value
    text = _INVALID_CELL_TEXT.sub(" ", value)
    return "'" + text if _formula_like(text) else text


def _keep_as_text(cell: Any) -> None:
    """Store a string cell as text, and keep it text when someone edits it.

    openpyxl types a leading ``=`` as a formula. ``quotePrefix`` is the
    workbook form of a typed apostrophe: without it, Excel evaluates the text
    as soon as the cell is re-entered.
    """
    if isinstance(cell.value, str):
        cell.data_type = "s"
        if _formula_like(cell.value):
            cell.quotePrefix = True


def text_only(values: Any) -> Any:
    """A CSV row (list or dict) whose text cannot run as a formula. Use at the ``writerow`` call."""
    if isinstance(values, dict):
        return {key: _csv_cell(value) for key, value in values.items()}
    return [_csv_cell(value) for value in values]


def text_only_workbook(workbook: Any) -> Any:
    """Store every string cell as text. Call before saving a workbook that has no formulas of its own."""
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                _keep_as_text(cell)
    return workbook


def to_csv(data: dict) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_HEADER)
    for row in csv_rows(data):
        writer.writerow([_csv_cell(cell) for cell in row])
    return buf.getvalue()


# ---------------------------------------------------------------- XLSX

METHODOLOGY = (
    ("Evidence", "Claims are extracted from the documents and graded on the NESTA standards of "
                 "evidence (1–5); quantities are mapped to IRIS+ metric IDs only when unit and "
                 "context are unambiguous. Forward-looking commitments are never mapped."),
    ("5 Dimensions", "Scores (1–5) for What, Who, How Much, Contribution and Risk come from "
                     "reported metrics where available and from document text otherwise."),
    ("SDGs", "Scores (0–100) combine goal-specific metric coverage and inference from the "
             "business and impact themes; cross-cutting metrics count at reduced weight. "
             "'Material' marks goals the business model directly drives."),
    ("Gap analysis", "Coverage is the share of the sector's IRIS+ core metric set the company "
                     "reports."),
    ("Greenwashing", "Risk (0–100) weights claim–metric gaps (30%), missing negative impacts "
                     "(20%), vague language (20%), selective reporting (15%) and lack of "
                     "verification (15%). 60+ is flagged for review."),
    ("IC gate", "Applies the fund thesis thresholds. Failures caused by missing data are "
                "reported as insufficient evidence, not as a negative finding."),
    ("Standards", "IRIS+ 5.3c catalog, IMP Five Dimensions, UN SDG framework (17 goals, "
                  "169 targets)."),
    ("Schema", f"Export schema version {SCHEMA_VERSION}. Numeric cells are numbers; "
               "'—' marks values that were not reported."),
)


def _table(ws, headers: list[str], rows: list[list[Any]], *, widths: dict[int, float] | None = None,
           formats: dict[int, str] | None = None, start_row: int = 1) -> None:
    import textwrap

    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.page import PageMargins

    def lines(text: str, width: float) -> int:
        # Print engines do not reliably autofit wrapped rows. Allow for wide CJK
        # characters, word breaks and explicit line breaks without altering text.
        size = max(4, int(width - 2))
        return sum(max(1, len(textwrap.wrap(
            "".join("xx" if unicodedata.east_asian_width(c) in ("W", "F") else c for c in line),
            width=size,
        ))) for line in text.split("\n"))

    navy, blue = "233B50", "336B87"
    header_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor=navy)
    separator = Border(right=Side(style="thin", color="FFFFFF"))
    body_font = Font(name="Calibri", size=10, color="203446")
    label_font = Font(name="Calibri", size=10, bold=True, color=navy)
    stripe = PatternFill("solid", fgColor="F1F6F9")
    highlight = PatternFill("solid", fgColor="DCEBF2")
    text_align = Alignment(horizontal="left", vertical="center", wrap_text=True)
    # Leave a gutter between a right-aligned number and the following free-text cell.
    after_number = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
    number_align = Alignment(horizontal="right", vertical="center", indent=1)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    sizes = {}
    for col, title in enumerate(headers, 1):
        width = (widths or {}).get(col)
        if width is None:
            longest = max((len(str(row[col - 1] or "")) for row in rows[:500]), default=0)
            width = min(max(12, len(title) + 4, longest + 2), 48)
        sizes[col] = width
        ws.column_dimensions[get_column_letter(col)].width = width
        cell = ws.cell(row=start_row, column=col, value=title)
        cell.font, cell.fill = header_font, header_fill
        cell.alignment = center
        if col < len(headers):
            cell.border = separator
    header_lines = max(lines(title, sizes[col] - 3) for col, title in enumerate(headers, 1))
    ws.row_dimensions[start_row].height = 14 * header_lines + 6

    summary = ws.title == "Summary"
    for r, row in enumerate(rows, start_row + 1):
        focus = (summary and row[0] in ("IC gate", "Expected impact (P50)")) or (
            ws.title == "5 Dimensions" and row[0] == "Overall")
        row_lines = 1
        for col, value in enumerate(row, 1):
            if isinstance(value, str):
                value = _INVALID_CELL_TEXT.sub(" ", value)
            cell = ws.cell(row=r, column=col, value=value)
            numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
            cell.font = label_font if col == 1 or focus else body_font
            if focus:
                cell.fill = highlight
            elif (r - start_row) % 2 == 0:
                cell.fill = stripe
            cell.alignment = number_align if numeric else text_align
            if isinstance(value, str):
                # Document text is data, even if it resembles a spreadsheet formula or error.
                _keep_as_text(cell)
                if formats and col - 1 in formats:
                    cell.alignment = after_number
                row_lines = max(row_lines, lines(value, sizes[col] - 2 * cell.alignment.indent))
            if numeric and formats and col in formats:
                fmt = formats[col]
                if fmt == "#,##0.##" and float(value).is_integer():
                    fmt = "#,##0"
                if fmt == "#,##0.0" and 0 < abs(value) < 0.05:
                    fmt = "0.0E+00"  # don't show a small, nonzero percentile as zero
                if summary:
                    if row[0] == "Claims extracted":
                        fmt = "#,##0"
                    elif row[0] == "Core metric coverage (%)":
                        fmt = '0.0"%"'  # already in percentage points, not a fraction
                    elif row[0] == "Expected impact (P50)":
                        fmt = "#,##0.0"
                cell.number_format = fmt
            if summary and row[0] == "IC gate" and col == 2:
                cell.alignment = center
        ws.row_dimensions[r].height = min(409, 14 * row_lines + (6 if focus else 0))

    last_col = get_column_letter(len(headers))
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.45, bottom=0.45, header=0.18, footer=0.18)
    ws.print_options.horizontalCentered = True
    ws.print_title_rows = f"1:{start_row}"
    ws.print_area = f"A1:{last_col}{start_row + len(rows)}"
    ws.oddHeader.left.text = "Impact Vision"
    ws.oddHeader.right.text = "&A"
    ws.oddFooter.left.text = "Internal screening only. Not independent assurance."
    ws.oddFooter.right.text = "&P / &N"
    for part in (ws.oddHeader.left, ws.oddHeader.right, ws.oddFooter.left, ws.oddFooter.right):
        part.font, part.size, part.color = "Calibri,Regular", 9, blue
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    ws.auto_filter.ref = f"A{start_row}:{last_col}{start_row + max(len(rows), 1)}"
    if summary:
        ws.sheet_properties.tabColor = navy
        for r in (1, 2):
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(headers))
            lead = ws.cell(r, 1)
            lead.font = Font(name="Calibri", size=14 if r == 1 else 10, bold=r == 1,
                             color=navy if r == 1 else blue)
            lead.alignment = text_align
            width = sum(sizes.values()) * (0.65 if r == 1 else 1)
            height = (19 if r == 1 else 14) * lines(str(lead.value), width) + 6
            ws.row_dimensions[r].height = min(409, height)
    elif ws.title == "Methodology":
        ws.sheet_properties.tabColor = blue


def build_workbook(data: dict):  # type: ignore[no-untyped-def]
    """Return an ``openpyxl.Workbook`` for *data* (raises ImportError without openpyxl)."""
    from openpyxl import Workbook

    wb = Workbook()
    from impact_vision.impact.ai_provenance import ai_provenance_for_report, machine_marking, mark_xlsx

    mark_xlsx(wb, machine_marking(ai_provenance_for_report(data)))
    company = data.get("company", {}) or {}
    decision = data.get("decision") or {}
    fd = data.get("five_dimensions") or {}
    ei = data.get("expected_impact") or {}
    gate = ei.get("gate") or {}
    plan = gate.get("plan") or []
    outcomes = ei.get("outcomes") or []
    head = outcomes[0] if outcomes else None
    eq = ei.get("evidence_quality") or {}
    gw = data.get("greenwashing") or {}
    ga = data.get("gap_analysis") or {}

    def percentile(value: Any) -> str:
        number = float(value)
        return f"{number:.1E}" if 0 < abs(number) < 0.05 else f"{number:,.1f}"

    ws = wb.active
    ws.title = "Summary"
    summary = [
        ["Company", company.get("name", "")],
        ["Sector", company.get("sector", "")],
        ["Geography", company.get("geography", "")],
        ["Generated", data.get("generated_at", "")],
        ["Standard", data.get("catalog_version", "")],
        ["IC gate", gate.get("label") or decision.get("display_status")
         or (decision.get("overall_status") or "").upper()],
        ["Recommendation", (plan[0].get("action", "") if plan else "") or decision.get("recommendation", "")],
        *([["Expected impact (P50)", round(float(head["p50"]), 1)],
           ["Expected impact range (P10 – P90)",
            f"{percentile(head['p10'])} – {percentile(head['p90'])} {head.get('unit', '')}"],
           ["Expected impact unit", f"{head.get('unit', '')} · {_outcome_label(head)}"]] if head else []),
        *([["Evidence quality (0–100)", _num(eq.get("score"))]] if eq else []),
        ["5D overall (1–5)", _num(fd.get("overall_score"))],
        ["5D grade", fd.get("overall_grade", "")],
        ["Greenwashing risk (0–100)", _num(gw.get("overall_score"))],
        ["Core metric coverage (%)", _num(ga.get("coverage_percentage"))],
        ["Claims extracted", len(data.get("impact_claims", []) or [])],
        ["AI disclosure", _ai(data).disclosure],
        ["Methodology version", _stamp(data)["methodology_version"]],
        *([["Expected-impact methodology", (ei.get("methodology") or {}).get("methodology_version", "")]]
          if ei.get("methodology") else []),
        ["Methodology config hash", _stamp(data)["config_hash"]],
        ["Export schema", SCHEMA_VERSION],
    ]
    ws.append(["Impact assessment — " + _INVALID_CELL_TEXT.sub(" ", str(company.get("name", "")))])
    ws.append(["Internal screening only. “Verified” reflects source wording, not independent assurance. See Methodology."])
    _table(ws, ["Field", "Value"], summary, widths={1: 36, 2: 88}, start_row=3,
           formats={2: "0.0"})

    if fd:
        rows = []
        for name in DIMENSIONS:
            dim = fd.get(name) or {}
            if dim:
                rows.append([dim.get("dimension", name), _num(dim.get("score")),
                             dim.get("metrics_reported"), dim.get("metrics_available"),
                             dim.get("notes", "")])
        rows.append(["Overall", _num(fd.get("overall_score")), None, None, fd.get("overall_grade", "")])
        _table(wb.create_sheet("5 Dimensions"),
               ["Dimension", "Score (1–5)", "Metrics reported", "Metrics available", "Notes"],
               rows, widths={1: 19, 2: 16, 3: 20, 4: 20, 5: 67},
               formats={2: "0.0", 3: "#,##0", 4: "#,##0"})

    alignments = [a for a in data.get("sdg_alignments", []) or [] if a.get("score", 0) > 0]
    if alignments:
        rows = [[a["goal"], a.get("goal_name", ""), _num(a["score"]), a.get("confidence", ""),
                 "yes" if a.get("material") else "no",
                 ", ".join(a.get("matched_metrics", [])[:8]), ", ".join(a.get("matched_targets", [])[:8])]
                for a in alignments]
        _table(wb.create_sheet("SDG Alignment"),
               ["SDG", "Goal", "Score (0–100)", "Confidence", "Material", "Matched metrics",
                "Matched targets"], rows, widths={1: 9, 2: 34, 3: 16, 4: 15, 5: 13, 6: 28, 7: 26},
               formats={3: "0.0"})

    if ga:
        rows = []
        for m in ga.get("reported", []):
            number, unit = parse_number(m.get("value", ""))
            rows.append(["Reported", m["id"], m.get("name", ""), number, unit, str(m.get("value", ""))])
        for m in ga.get("missing", []):
            rows.append(["Missing", m["id"], m.get("name", ""), None, "", "—"])
        _table(wb.create_sheet("Gap Analysis"),
               ["Status", "IRIS+ ID", "Metric", "Value", "Unit", "As reported"], rows,
               widths={1: 15, 2: 14, 3: 43, 4: 17, 5: 21, 6: 31}, formats={4: "#,##0.##"})

    claims = data.get("impact_claims", []) or []
    if claims:
        rows = [[c.get("category", ""), c.get("text", ""), _num(c.get("evidence_strength", c.get("evidence_level"))),
                 _num(c.get("confidence")), ", ".join(str(m) for m in c.get("mapped_metrics", [])),
                 c.get("extracted_by", "")]
                for c in claims]
        _table(wb.create_sheet("Claims"),
               ["Category", "Claim", "NESTA level", "Confidence", "Mapped metrics", "Extracted by"], rows,
               widths={1: 15, 2: 66, 3: 13, 4: 15, 5: 24, 6: 16}, formats={3: "0", 4: "0.00"})

    if outcomes:
        _table(wb.create_sheet("Expected impact"),
               ["Outcome", "Unit", "P10", "P50", "P90", "P90 / P10", "Uncertainty", "Evidence level (NESTA)",
                "Verified", "Source sentence"],
               [[_outcome_label(o), o.get("unit", ""), _num(o.get("p10")), _num(o.get("p50")), _num(o.get("p90")),
                 _num(o.get("spread")), o.get("uncertainty", ""), o.get("evidence_level"),
                 "yes" if o.get("verified") else "no", o.get("source", "")] for o in outcomes],
               widths={1: 19, 2: 20, 3: 15, 4: 15, 5: 15, 6: 11, 7: 15, 8: 14, 9: 12, 10: 36},
               formats={3: "#,##0.0", 4: "#,##0.0", 5: "#,##0.0", 6: "0.0", 8: "0"})
        shares = {(_outcome_label(o), d.get("factor")): d.get("share") for o in outcomes
                  for d in (o.get("all_drivers") or o.get("drivers") or [])}
        _table(wb.create_sheet("Impact factors"),
               ["Outcome", "Factor", "Median", "Spread (sigma)", "Basis", "Share of uncertainty"],
               [[_outcome_label(o), f.get("name", ""), _num(f.get("median")), _num(f.get("sigma")), f.get("why", ""),
                 _num(shares.get((_outcome_label(o), f.get("name"))))]
                for o in outcomes for f in o.get("factors") or []],
               widths={1: 23, 2: 24, 3: 14, 4: 16, 5: 52, 6: 19},
               formats={3: "#,##0.##", 4: "0.00", 6: "0.0%"})
    if plan:
        _table(wb.create_sheet("Evidence plan"), ["Step", "Evidence to collect", "Why it matters"],
               [[i, item.get("action", ""), item.get("why", "")] for i, item in enumerate(plan, 1)],
               widths={1: 8, 2: 80, 3: 70}, formats={1: "0"})
    negatives = (data.get("negative_impacts") or {}).get("items") or []
    if negatives:
        _table(wb.create_sheet("Negative impacts"),
               ["Potential negative impact", "Who is affected", "Severity (1–3)", "Likelihood (1–3)", "Score (1–9)",
                "Materiality", "Control described", "Company's words", "SFDR PAI / DNSH"],
               [[n.get("impact", ""), n.get("stakeholder", ""), n.get("severity"), n.get("likelihood"),
                 n.get("score"), n.get("band", ""), "yes" if n.get("controlled") else "no",
                 " | ".join(n.get("evidence") or []), n.get("pai") or n.get("dnsh") or ""] for n in negatives],
               widths={1: 30, 2: 19, 3: 12, 4: 13, 5: 10, 6: 14, 7: 13, 8: 32, 9: 21},
               formats={3: "0", 4: "0", 5: "0"})

    _table(wb.create_sheet("All figures"), CSV_HEADER, csv_rows(data),
           widths={1: 19, 2: 28, 3: 34, 4: 40, 5: 15, 6: 10, 7: 20},
           formats={5: "#,##0.##", 6: "0"})
    prov = _ai(data)
    # One table per sheet: a second table would move the frozen header and filter onto itself.
    _table(wb.create_sheet("AI provenance"), ["Field", "Value"], [list(r) for r in prov.as_rows()],
           widths={1: 28, 2: 100})
    if prov.records:
        _table(wb.create_sheet("AI figures"), ["Figure", "Stage", "Method", "Estimated", "Model", "Note"],
               [[r.figure, r.stage, r.method, "yes" if r.estimated else "no", r.model, r.note]
                for r in prov.records],
               widths={1: 34, 2: 16, 3: 18, 4: 15, 5: 18, 6: 42})
    _table(wb.create_sheet("Methodology"), ["Topic", "How it is calculated"],
           [list(row) for row in methodology_rows()] + [
               ["AI use", prov.disclosure],
               ["Interpretation", "P10, P50 and P90 are modelled percentiles, not measured outcomes. "
                "Summary P50 and All figures round to tenths; see Expected impact for unrounded cells. "
                "A verification signal records what the source says. Check the underlying evidence "
                "before relying on any claim."],
           ], widths={1: 27, 2: 102})
    return wb


def write_xlsx(data: dict, path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    build_workbook(data).save(str(out))
    return out


__all__ = [
    "CSV_ENCODING",
    "CSV_HEADER",
    "SCHEMA_VERSION",
    "build_workbook",
    "csv_rows",
    "parse_number",
    "slim_report",
    "to_csv",
    "to_json",
    "write_xlsx",
]
