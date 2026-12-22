"""Import reported (not independently verified) KPIs from CSV or the first nonempty XLSX sheet.

Match an IRIS+ ID or unique catalogue name and a value, with optional period and unit.
The latest comparable period wins, regardless of file order. An undated value remains
eligible only without a dated series; mixed cadences or inconsistent units exclude
that KPI. Conflicting values are rejected by period, with no fallback to an older
value if the newest period conflicts. Percentage-formatted Excel numbers and "25%"
both use percentage points (25). Never guess the scale of an unmarked fraction.

Sheets may be long (one value column) or wide (a column per year, or "Actual" and
"Target"). Targets, plans, forecasts and periods that have not started are withheld
as ``not_actual``; a period still running never beats a completed one unless it is
marked actual. Quantities in another scale of the metric's unit ("12 ktCO2e",
"1.8 GWh", "45 thousand") are converted and keep their original value and unit.
"45.000" may be 45 or 45,000, so it is withheld. Each of these leaves a warning.

ImportResult.metrics contains the selected inputs. Its legacy series retains parsed
(period, value) pairs, including conflicts, for review only. Observations add source,
sheet, row and unit. quality() is a bounded internal summary: counts cover all rows,
but at most 50 warnings and 50 selected inputs are shown. Superseded history and
identical duplicates are not rejected rows.
"""
from __future__ import annotations

import csv
import io
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from impact_vision.impact.company_record import _period_key
from impact_vision.impact.doc_structure import ColumnLabel, document_as_of, is_target_word, read_label, year_status

SPREADSHEET_SUFFIXES = (".csv", ".xlsx")
_METRIC_HEADERS = ("iris id", "iris+ id", "iris", "metric id", "id", "metric", "indicator", "kpi", "metric name",
                   "indicator name", "name")
_VALUE_HEADERS = ("value", "amount", "result", "actual", "reported value", "figure", "total")
_PERIOD_HEADERS = ("period", "year", "fiscal year", "fy", "reporting period", "date")
_UNIT_HEADERS = ("unit", "units", "uom")
_PERCENT_UNITS = {"%", "percent", "percentage", "pct", "percentage points"}
_LIMIT = 50
# Decided while reading a row; every other warning is recomputed when files are merged.
_ROW_CODES = {"unknown_metric", "invalid_value", "not_actual", "unit_converted"}
_MESSAGES = {
    "unknown_metric": "Unknown ID or ambiguous metric name. Supply an ID from the IRIS+ catalogue.",
    "invalid_value": "Missing, non-finite or unsupported value. Check the cell and its format.",
    "not_actual": "Use an actual reported observation, not a target, estimate or forecast.",
    "missing_period": "No period supplied. Dated observations take precedence.",
    "invalid_period": "Period not recognized. Use YYYY, FY2025, 2025-Q1, 2025-H1 or an ISO month/date.",
    "mixed_periods": "Incompatible reporting periods. Supply one consistent cadence per metric.",
    "unit_conflict": "Units differ or are missing on some rows. Confirm the unit and percentage scale.",
    "value_conflict": "Different values for the same reporting period. Reconcile before scoring.",
    "unit_converted": "Converted to the metric's unit. The original value and unit are recorded.",
    "incomplete_period": "The reporting period is not complete. A completed period takes precedence.",
    "caller_override": "Explicit caller input replaces spreadsheet data.",
}


@dataclass(frozen=True)
class Observation:
    metric_id: str
    value: Any
    period: str
    unit: str
    source: str
    sheet: str
    row: int
    period_key: tuple[str, int]
    running: bool = False  # the period had not ended and the figure is not marked actual
    original_value: Any = None  # as written, when the value was converted
    original_unit: str = ""

    def details(self) -> dict[str, Any]:
        out = {"metric_id": self.metric_id, "value": self.value, "period": self.period, "unit": self.unit,
               "source": self.source, "sheet": self.sheet, "row": self.row}
        if self.original_value is not None:
            out |= {"original_value": self.original_value, "original_unit": self.original_unit}
        return out


@dataclass
class ImportResult:
    metrics: dict[str, Any] = field(default_factory=dict)
    series: dict[str, list[tuple[str, Any]]] = field(default_factory=dict)
    unmatched: list[str] = field(default_factory=list)
    rows: int = 0
    source: str = ""
    observations: list[Observation] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    selected: dict[str, Observation] = field(default_factory=dict)

    def warn(self, code: str, obs: Observation, *, excluded: bool = True, message: str = "") -> None:
        entry = {
            "code": code, "metric_id": obs.metric_id, "source": obs.source, "sheet": obs.sheet,
            "row": obs.row, "message": message or _MESSAGES[code], "excluded": excluded,
        }
        # What was withheld or converted stays readable.
        entry |= {k: v for k, v in obs.details().items() if k not in entry and v not in (None, "")}
        self.warnings.append(entry)

    def notices(self, limit: int = 5) -> list[str]:
        """Converted, ambiguous and withheld figures in words, for the report's own warnings."""
        rows = [w for w in self.warnings if w["message"] != _MESSAGES.get(w["code"])]
        plans = [w for w in rows if w["code"] == "not_actual"]
        rows = sorted((w for w in rows if w["code"] != "not_actual"),
                      key=lambda w: (not w["excluded"], w["source"], w["row"]))
        out = [f"Spreadsheet {w['source']}, row {w['row']}, {w['metric_id']}: {w['message']}"[:400] for w in rows[:limit]]
        if len(rows) > limit:
            out.append(f"{len(rows) - limit} more spreadsheet figures were withheld or converted; "
                       "see Spreadsheet checks in the technical report.")
        if plans:
            w = plans[0]
            out.append(f"{len(plans)} spreadsheet figure{'s' if len(plans) != 1 else ''} not used as results: targets, "
                       f"plans, forecasts or periods that had not started (e.g. {w['source']}, row {w['row']}, "
                       f"{w['metric_id']}: {w['message']})"[:400])
        return out

    def quality(self) -> dict[str, Any]:
        """Internal report metadata only; one decision per rejected row."""
        def bounded(item: dict[str, Any]) -> dict[str, Any]:
            return {k: v[:180] if isinstance(v, str) else v for k, v in item.items()}

        # Show exclusions before informational warnings, regardless of upload order.
        warnings = sorted(self.warnings, key=lambda w: (not w["excluded"], w["source"], w["row"], w["code"]))
        return {
            "rows": self.rows, "selected_count": len(self.selected),
            "excluded_count": sum(w["excluded"] for w in warnings), "warning_count": len(warnings),
            "warnings": [bounded(w) for w in warnings[:_LIMIT]],
            "selected": [bounded(o.details()) for o in list(self.selected.values())[:_LIMIT]],
        }


@dataclass
class _Row:
    number: int
    cells: list[Any]
    sheet: str = ""
    percents: set[int] = field(default_factory=set)

    def get(self, index: int | None) -> Any:
        return self.cells[index] if index is not None and index < len(self.cells) else None


def _rows(path: Path) -> list[_Row]:
    if path.suffix.lower() == ".csv":
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        if not raw.strip():
            return []
        try:
            delimiter = csv.Sniffer().sniff(raw[:2048], delimiters=",;\t").delimiter
        except csv.Error:  # ragged rows; still report a missing value rather than dropping the file
            header = raw.strip().splitlines()[0]
            delimiter = max(",;\t", key=header.count)
        reader = csv.reader(io.StringIO(raw), delimiter=delimiter)
        return [_Row(i, cells) for i, cells in enumerate(reader, 1) if any(c.strip() for c in cells)]
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    out: list[_Row] = []
    try:
        for ws in wb.worksheets:
            for i, cells in enumerate(ws.iter_rows(), 1):
                values = [c.value for c in cells]
                if not any(v is not None and str(v).strip() for v in values):
                    continue
                # Quoted/escaped percent signs are literals, not scaling instructions.
                percents = {j for j, c in enumerate(cells)
                            if "%" in re.sub(r'"[^"]*"|\\.|_.|\*.', "", c.number_format or "")}
                out.append(_Row(i, values, ws.title, percents))
            if out:
                break
    finally:
        wb.close()
    return out


def _find(headers: list[str], options: tuple[str, ...]) -> int | None:
    for opt in options:
        if opt in headers:
            return headers.index(opt)
    for i, h in enumerate(headers):
        if any(h.startswith(opt) for opt in options):
            return i
    return None


def _reported_count(row: _Row, headers: list[str], vi: int, label: str, source: str) -> bool:
    """Only historical KPI columns qualify; reject explicit non-actual designations."""
    if not headers or headers[vi] not in _VALUE_HEADERS:
        return False
    basis = {"basis", "status", "record kind", "value type", "scenario", "observation type", "type"}
    for i, heading in enumerate(headers):
        if heading.replace("_", " ") in basis:
            status = str(row.get(i) or "").strip().casefold()
            if status not in {"actual", "actuals", "reported", "observed", "measured", "historical"}:
                return False
    # Labels and source notes can explicitly disqualify an otherwise numeric count.
    context = " ".join([source, row.sheet, label, *(str(c or "") for c in row.cells)]).replace("_", " ")
    return not re.search(
        r"\b(?:targets?|forecasts?|forecasted|projections?|projected|estimated?|estimates|budgets?|"
        r"budgeted|planned|provisional|proxies|proxy|modelled|modeled|ytd|year.to.date)\b|目標|目标|預測|预测|估算",
        context, flags=re.I,
    )


def _value(raw: Any, unit: str, excel_percent: bool, reporting_format: str) -> tuple[Any, str]:
    """Return None for a rejected cell. Only Excel percentage formatting scales a number."""
    if raw is None:
        return None, unit
    text = str(raw).strip()
    if not text or text.casefold() in {"n/a", "na", "null", "none", "#n/a", "-", "—"}:
        return None, unit
    marked = text.endswith("%")
    scaled = excel_percent and isinstance(raw, (int, float))
    if unit.casefold() in _PERCENT_UNITS:
        unit = "%"
    if marked or scaled:
        if unit and unit != "%":
            return None, unit
        unit = "%"
    number = text.removesuffix("%").strip()
    if "," in number and re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?", number):
        number = number.replace(",", "")
    try:
        value = float(number)
    except ValueError:
        fmt = reporting_format.casefold()
        if not marked and (fmt.startswith(("text", "selection", "describe", "date"))
                           or (fmt == "yes/no" and text.casefold() in {"yes", "no", "true", "false"})):
            return text, unit
        return None, unit
    if scaled and math.isfinite(value):
        value = float(Decimal(str(value)) * 100)
    return (value if math.isfinite(value) else None), unit


# "45.000" is 45 in English notation and 45,000 in much of Europe.
_AMBIGUOUS_NUMBER = re.compile(r"[+-]?[1-9]\d{0,2}(?:\.\d{3})+")
_SCALE_UNITS = tuple((re.compile(r"(.*?)(?<![\w'’])(?:in\s+)?" + words + r"(?!\w)\s*(?:of\s+)?(.*)", re.I), factor)
                     for words, factor in ((r"(?:['’]?000['’]?s?|thousands?|k)", 1_000), (r"(?:millions?|mn)", 1_000_000),
                                           (r"(?:billions?|bn)", 1_000_000_000)))
_CO2_UNIT = re.compile(r"(?P<mass>[a-z]*?)(?P<gas>co2(?:-?e(?:q|quiv|quivalents?)?)?)?", re.I)
_TONNES = {"t": "1", "tonne": "1", "tonnes": "1", "ton": "1", "tons": "1", "metricton": "1", "metrictons": "1",
           "metrictonne": "1", "metrictonnes": "1", "kt": "1000", "kilotonne": "1000", "kilotonnes": "1000",
           "kiloton": "1000", "kilotons": "1000", "megatonne": "1000000", "megatonnes": "1000000",
           "mmt": "1000000", "gt": "1000000000", "kg": "0.001", "kilogram": "0.001", "kilograms": "0.001",
           "g": "0.000001", "gram": "0.000001", "grams": "0.000001"}
_ENERGY = {"wh": "0.000001", "kwh": "0.001", "mwh": "1", "gwh": "1000", "twh": "1000000"}


@lru_cache(maxsize=1)
def _canonical_units() -> dict[str, str]:
    """The unit the claim mapper stores each metric in, so sheet and document values compare."""
    from impact_vision.impact.claim_metric_mapper import _rules

    return {r["metric_id"]: r["canonical_unit"] for r in _rules().get("rules", []) if r.get("canonical_unit")}


def _to_metric_unit(value: float, unit: str, metric: Any) -> tuple[float, str, str]:
    """``(value, unit, problem)`` in the unit the metric is reported in; unknown units are left alone."""
    factor = Decimal(1)
    canonical = _canonical_units().get(metric.id, "")
    fmt = metric.reporting_format.casefold()
    rest = unit
    if not unit or unit == "%" or re.search(r"\bper\b|/", unit, re.I):  # a rate has no scale to undo
        return value, unit, ""
    for pattern, scale in _SCALE_UNITS:
        if m := pattern.fullmatch(unit):
            factor *= scale
            rest = f"{m[1].strip(' (')} {m[2].strip(' )')}".strip()
            break
    compact = re.sub(r"\bof\b|[\s_.()]", "", rest).replace("₂", "2")
    if canonical == "tCO2e" or "metric tons of co2" in fmt:
        if (m := _CO2_UNIT.fullmatch(compact)) and m["mass"]:
            mass = m["mass"]
            if mass in {"MT", "mt"}:
                return value, unit, (f"“{unit}” can mean metric tons or million tonnes, so this value is not used. "
                                     "Write tCO2e, ktCO2e or MtCO2e.")
            found = "1000000" if mass == "Mt" else _TONNES.get(mass.casefold())
            if found:
                factor *= Decimal(found)
                gas = (m["gas"] or "co2e").casefold()
                rest = "tCO2" if gas == "co2" else "tCO2e"
    elif canonical == "MWh" or (metric.name.startswith("Energy ") and fmt.startswith("unit of measure")):
        if compact.casefold() in _ENERGY and not compact.startswith("mW"):  # mWh is a milliwatt-hour
            factor *= Decimal(_ENERGY[compact.casefold()])
            rest = "MWh"
    if factor == 1:
        return value, rest, ""
    return float(Decimal(str(value)) * factor), rest, ""


def _number_text(value: Any) -> str:
    return f"{value:,.6f}".rstrip("0").rstrip(".") if isinstance(value, (int, float)) else str(value)


@dataclass(frozen=True)
class _Column:
    """A column that holds figures. ``label`` is its year and basis when the heading states them."""

    index: int
    label: ColumnLabel | None = None
    period: str = ""
    unit: str = ""


@dataclass
class _Layout:
    metric: int
    values: list[_Column]
    period: int | None
    unit: int | None
    headers: list[str]
    first_row: int  # index of the first data row


_MONTH_HEADING = re.compile(r"(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*[\s'’-]*((?:19|20)?\d{2})", re.I)
_MONTH_NUMBER = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _text(cell: Any) -> str:
    if isinstance(cell, datetime):
        cell = cell.date()
    return " ".join(str(cell).split()) if cell is not None else ""


def _heading_period(heading: str) -> str:
    """"Q1 2024", "2024-03-31" or "Jan-24" as a period the importer can order; "" otherwise."""
    if _period_key(heading)[0]:
        return heading
    if m := _MONTH_HEADING.fullmatch(heading):
        year = m[2] if len(m[2]) == 4 else f"20{m[2]}"
        return f"{year}-{_MONTH_NUMBER[m[1][:3].lower()]:02d}"
    return ""


def _is_number(cell: Any) -> bool:
    return bool(re.fullmatch(r"[^\w]*\d[\d,. ]*%?", _text(cell)))


def _layout(rows: list[_Row], known: Any) -> _Layout | None:
    """Find the heading row (a title may come first) and what each column holds."""
    for n, row in enumerate(rows[:10]):
        texts = [_text(c) for c in row.cells]
        first = next((t for t in texts if t), "")
        if first.lower() not in _METRIC_HEADERS and known(first):
            return None  # data has started: there is no heading row
        following = rows[n + 1].cells if n + 1 < len(rows) else []
        sub = [_text(c) for c in following]
        if sub and not sub[0] and any(sub) and all(read_label(c) for c in sub if c):
            # Two-line heading: "2024" (merged) above "Actual" and "Target".
            above, joined = "", []
            for i in range(max(len(texts), len(sub))):
                here = texts[i] if i < len(texts) else ""
                below = sub[i] if i < len(sub) else ""
                above = here or above
                joined.append(f"{above} {below}".strip() if below else here)
            texts, skip = joined, 2
        else:
            skip = 1
        headers = [t.lower() for t in texts]
        dated: dict[int, _Column] = {}
        for i, text in enumerate(texts):
            label, period = read_label(text), _heading_period(text)
            if label and (label.year or label.basis):
                dated[i] = _Column(i, label, label.period, label.unit)
            elif period:
                dated[i] = _Column(i, None, period)
        rest = ["" if i in dated else h for i, h in enumerate(headers)]
        mi = _find(rest, _METRIC_HEADERS)
        if mi is None and dated and 0 not in dated and not any(
                _is_number(c) for i, c in enumerate(texts) if i not in dated) and (
                len(dated) > 1 or any(c.label and c.label.basis for c in dated.values())):
            mi = 0  # "指標 | 目標 | 實際", or an empty corner above the metric names
        if mi is None or (n and rest[mi] and rest[mi] not in _METRIC_HEADERS):
            continue
        rest[mi] = ""
        vi = _find(rest, _VALUE_HEADERS)
        columns = [dated[i] for i in sorted(dated)]
        if vi is not None:
            in_brackets = re.search(r"[(\[]([^)\]]+)[)\]]", texts[vi])
            columns.append(_Column(vi, unit=in_brackets[1].strip() if in_brackets else ""))
            rest[vi] = ""
        if columns:
            return _Layout(mi, columns, _find(rest, _PERIOD_HEADERS), _find(rest, _UNIT_HEADERS), headers, n + skip)
    return None


def _period_state(key: tuple[str, int], as_of: date) -> str:
    """complete | partial | future for a recognised period; undated figures count as complete."""
    kind, n = key
    if kind in {"year", "fiscal year"}:
        return year_status(n, kind == "fiscal year", as_of)
    if kind in {"quarter", "half-year"}:
        year, part = divmod(n, 10)
        months = 3 if kind == "quarter" else 6
        start = date(year, (part - 1) * months + 1, 1)
        end = date(year + (part * months == 12), part * months % 12 + 1, 1)
        return "future" if start > as_of else "partial" if end > as_of else "complete"
    if kind == "month":
        start = date.fromordinal(n)
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        return "future" if start > as_of else "partial" if end > as_of else "complete"
    return "future" if kind == "date" and n > as_of.toordinal() else "complete"


def _resolve(result: ImportResult, overrides: set[str]) -> ImportResult:
    """Resolve original observations, not each file's pre-selected winner."""
    groups: dict[str, list[Observation]] = defaultdict(list)
    for obs in result.observations:
        groups[obs.metric_id].append(obs)
    for mid, rows in sorted(groups.items()):
        rows.sort(key=lambda o: (o.period_key, o.source, o.sheet, o.row, o.period, o.unit, str(o.value)))
        result.series[mid] = [(o.period, o.value) for o in rows]
        candidates = []
        has_dated = any(o.period_key[0] for o in rows)
        for obs in rows:
            if mid in overrides:
                result.warn("caller_override", obs)
            elif obs.period and not obs.period_key[0]:
                result.warn("invalid_period", obs)
            elif not obs.period and has_dated:
                result.warn("missing_period", obs)
            else:
                candidates.append(obs)
        if any(not o.running for o in candidates):
            for obs in candidates:
                if obs.running:
                    result.warn("incomplete_period", obs)
            candidates = [o for o in candidates if not o.running]
        if not candidates:
            continue
        problem = ""
        if len({o.period_key[0] for o in candidates}) > 1:
            problem = "mixed_periods"
        elif len({o.unit for o in candidates}) > 1:
            problem = "unit_conflict"
        if problem:
            for obs in candidates:
                result.warn(problem, obs)
            continue
        # A disputed latest value must never revive a superseded historical one.
        conflicts = {a.period_key for a, b in zip(candidates, candidates[1:])
                     if a.period_key == b.period_key and a.value != b.value}
        for obs in candidates:
            if obs.period_key in conflicts:
                result.warn("value_conflict", obs)
        last = candidates[-1]
        if last.period_key in conflicts:
            continue
        if not last.period:
            result.warn("missing_period", last, excluded=False)
        if last.running:
            result.warn("incomplete_period", last, excluded=False)
        result.selected[mid] = last
        result.metrics[mid] = last.value
    return result


def merge_imports(imports: list[ImportResult], *, overrides: set[str] | None = None) -> ImportResult:
    """Resolve all files as one input. Caller-supplied values have explicit precedence."""
    result = ImportResult()
    for imp in imports:
        result.rows += imp.rows
        result.unmatched.extend(imp.unmatched)
        result.observations.extend(imp.observations)
        # Recompute all selection decisions across files. Keep parsing errors only.
        result.warnings.extend(w for w in imp.warnings if w["code"] in _ROW_CODES)
    return _resolve(result, overrides or set())


def import_metrics(path: str | Path, *, as_of: date | None = None) -> ImportResult:
    """Read a spreadsheet; unknown IDs and non-unique catalogue names never score.

    ``as_of`` decides which periods are still to come (default: a date the
    sheet states above its heading row, else today).
    """
    from impact_vision.impact.database import get_metric_store

    p = Path(path)
    rows = _rows(p)
    result = ImportResult(source=p.name)
    if not rows:
        return result
    store = get_metric_store()
    by_name: dict[str, str] = {}
    for metric in store.all_metrics():
        name_key = metric.name.strip().casefold()
        by_name[name_key] = metric.id if name_key not in by_name else ""  # require ID on name collisions

    def find_metric(label: str) -> Any:
        head = label.split()[0].rstrip(":") if label else ""
        return store.get(head) or store.get(by_name.get(label.casefold(), ""))

    layout = _layout(rows, find_metric)
    if layout is None:  # no header: metric, value[, period[, unit]]
        layout = _Layout(0, [_Column(1)], 2, 3, [], 0)
    else:
        titles = "\n".join(_text(c) for row in rows[:layout.first_row] for c in row.cells if c is not None)
        as_of = as_of or document_as_of(titles)
        rows = rows[layout.first_row:]
    as_of = as_of or date.today()
    headers, pi, ui = layout.headers, layout.period, layout.unit
    columns = layout.values
    figures = {c.index for c in columns} | {i for i in (layout.metric, pi, ui) if i is not None}
    fiscal = pi is not None and bool(headers) and headers[pi] in {"fiscal year", "fy"}
    result.rows = len(rows)

    def key_of(period: str) -> tuple[tuple[str, int], str]:
        key = _period_key(f"FY{period}" if fiscal and period.isdigit() else period)
        label = None if key[0] else read_label(period)
        if label and label.year:  # "FY24", "2024/25", "2027 target"
            return ("fiscal year" if label.fiscal else "year", label.year), label.basis
        return key, label.basis if label else ""

    for row in rows:
        name = _text(row.get(layout.metric))
        match = find_metric(name)
        row_period, sheet_unit = _text(row.get(pi)), _text(row.get(ui))
        blank = Observation(match.id if match else "", None, row_period, sheet_unit, p.name, row.sheet, row.number,
                            key_of(row_period)[0])
        if not match:
            result.unmatched.append(name)
            result.warn("unknown_metric", blank)
            continue
        # "PI4060 (target)": what is left of the label once the metric itself is taken out.
        extra = re.sub(re.escape(match.name), " ", name.removeprefix(match.id), flags=re.I).strip(" :()[]–—-")
        others = [read_label(c) for i, c in enumerate(row.cells) if i not in figures and isinstance(c, str)]
        row_target = is_target_word(extra) or any(x and x.basis == "target" for x in others)
        row_actual = any(x and x.basis == "actual" for x in others)
        filled = [c for c in columns if _text(row.get(c.index))]
        read: list[tuple[_Column, str, tuple[str, int], str]] = []
        for column in columns:
            period = column.period or row_period
            key, basis = key_of(period)
            if column.label:
                if column.label.year:
                    key = ("fiscal year" if column.label.fiscal else "year", column.label.year)
                basis = column.label.basis or basis
            read.append((column, period, key, "target" if row_target else basis))
        # In a wide row only the newest reported column has to be filled in.
        reported = [r for r in read if r[3] != "target" and _period_state(r[2], as_of) != "future"]
        newest = max(reported, key=lambda r: r[2][1])[0] if reported else None
        for column, period, key, basis in read:
            raw = row.get(column.index)
            if filled and column not in filled and column is not newest:
                continue
            if not filled and column is not (newest or columns[0]):
                continue
            unit = sheet_unit or column.unit
            percent = column.index in row.percents
            value, unit = _value(raw, unit, percent, match.reporting_format)
            obs = replace(blank, value=value, period=period, unit=unit, period_key=key)
            written = _text(raw)
            state = _period_state(key, as_of)
            if basis == "target":
                result.warn("not_actual", obs, message=(
                    f"{written} is marked as a target, plan or forecast{f' ({period})' if period else ''}, "
                    "so it is not used as a result.") if written else "")
            elif match.id == "OI6525" and not _reported_count(row, headers, column.index, name, p.name):
                result.warn("not_actual", obs)
            elif match.id != "OI6525" and state == "future" and written:
                # The worker-safety gate does its own, stricter period check on OI6525.
                result.warn("not_actual", obs, message=(
                    f"{written} is for {period}, which had not started on {as_of.isoformat()}, "
                    "so it is not used as a result."))
            elif value is None:
                result.warn("invalid_value", obs)
            elif basis == "baseline" and not key[0]:
                result.warn("missing_period", obs, message=f"{written} is a baseline without a date, so it is not used.")
            elif (isinstance(raw, str) and unit != "%" and isinstance(value, float)
                  and _AMBIGUOUS_NUMBER.fullmatch(written)):
                result.warn("invalid_value", replace(obs, value=written), message=(
                    f"“{written}” can be read as {_number_text(value)} or {written.replace('.', ',')}, so it is not "
                    "used. Write it without a thousands separator."))
            else:
                problem = ""
                if isinstance(value, float):
                    new_value, new_unit, problem = _to_metric_unit(value, unit, match)
                    changed = new_value != value
                    obs = replace(obs, value=new_value, unit=new_unit, original_value=value if changed else None,
                                  original_unit=unit if changed else "")
                if problem:
                    result.warn("invalid_value", obs, message=problem)
                    continue
                if obs.original_value is not None:
                    result.warn("unit_converted", obs, excluded=False, message=(
                        f"{_number_text(value)} {unit} converted to {_number_text(obs.value)} {obs.unit}".strip() + "."))
                running = state == "partial" and basis != "actual" and not row_actual and match.id != "OI6525"
                result.observations.append(replace(obs, running=running))
    return _resolve(result, set())


__all__ = ["ImportResult", "Observation", "SPREADSHEET_SUFFIXES", "import_metrics", "merge_imports"]
