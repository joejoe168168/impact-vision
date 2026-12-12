"""Import reported (not independently verified) KPIs from CSV or the first nonempty XLSX sheet.

Match an IRIS+ ID or unique catalogue name and a value, with optional period and unit.
The latest comparable period wins, regardless of file order. An undated value remains
eligible only without a dated series; mixed cadences or inconsistent units exclude
that KPI. Conflicting values are rejected by period, with no fallback to an older
value if the newest period conflicts. Percentage-formatted Excel numbers and "25%"
both use percentage points (25). Never guess the scale of an unmarked fraction.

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
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from impact_vision.impact.company_record import _period_key

SPREADSHEET_SUFFIXES = (".csv", ".xlsx")
_METRIC_HEADERS = ("iris id", "iris+ id", "iris", "metric id", "id", "metric", "indicator", "kpi", "metric name",
                   "indicator name", "name")
_VALUE_HEADERS = ("value", "amount", "result", "actual", "reported value", "figure", "total")
_PERIOD_HEADERS = ("period", "year", "fiscal year", "fy", "reporting period", "date")
_UNIT_HEADERS = ("unit", "units", "uom")
_PERCENT_UNITS = {"%", "percent", "percentage", "pct", "percentage points"}
_LIMIT = 50
_MESSAGES = {
    "unknown_metric": "Unknown ID or ambiguous metric name. Supply an ID from the IRIS+ catalogue.",
    "invalid_value": "Missing, non-finite or unsupported value. Check the cell and its format.",
    "not_actual": "Use an actual reported observation, not a target, estimate or forecast.",
    "missing_period": "No period supplied. Dated observations take precedence.",
    "invalid_period": "Period not recognized. Use YYYY, FY2025, 2025-Q1, 2025-H1 or an ISO month/date.",
    "mixed_periods": "Incompatible reporting periods. Supply one consistent cadence per metric.",
    "unit_conflict": "Units differ or are missing on some rows. Confirm the unit and percentage scale.",
    "value_conflict": "Different values for the same reporting period. Reconcile before scoring.",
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

    def details(self) -> dict[str, Any]:
        return {"metric_id": self.metric_id, "value": self.value, "period": self.period, "unit": self.unit,
                "source": self.source, "sheet": self.sheet, "row": self.row}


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

    def warn(self, code: str, obs: Observation, *, excluded: bool = True) -> None:
        self.warnings.append({
            "code": code, "metric_id": obs.metric_id, "source": obs.source, "sheet": obs.sheet,
            "row": obs.row, "message": _MESSAGES[code], "excluded": excluded,
        })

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
        result.warnings.extend(w for w in imp.warnings if w["code"] in {"unknown_metric", "invalid_value", "not_actual"})
    return _resolve(result, overrides or set())


def import_metrics(path: str | Path) -> ImportResult:
    """Read a spreadsheet; unknown IDs and non-unique catalogue names never score."""
    from impact_vision.impact.database import get_metric_store

    p = Path(path)
    rows = _rows(p)
    result = ImportResult(source=p.name)
    if not rows:
        return result
    headers = [str(h or "").strip().lower() for h in rows[0].cells]
    mi, vi = _find(headers, _METRIC_HEADERS), _find(headers, _VALUE_HEADERS)
    pi, ui = _find(headers, _PERIOD_HEADERS), _find(headers, _UNIT_HEADERS)
    if mi is None or vi is None:
        mi, vi, pi, ui = 0, 1, 2, 3  # no header: metric, value[, period[, unit]]
        headers = []
    else:
        rows = rows[1:]
    store = get_metric_store()
    by_name: dict[str, str] = {}
    for metric in store.all_metrics():
        key = metric.name.strip().casefold()
        by_name[key] = metric.id if key not in by_name else ""  # require ID on name collisions
    result.rows = len(rows)
    for row in rows:
        label = str(row.get(mi) or "").strip()
        head = label.split()[0].rstrip(":") if label else ""
        match = store.get(head) or store.get(by_name.get(label.casefold(), ""))
        raw_period = row.get(pi)
        if isinstance(raw_period, datetime):
            raw_period = raw_period.date()
        period = str(raw_period).strip() if raw_period is not None else ""
        fiscal = pi is not None and bool(headers) and headers[pi] in {"fiscal year", "fy"}
        key = _period_key(f"FY{period}" if fiscal and period.isdigit() else period)
        unit = " ".join(str(row.get(ui) or "").split())
        value, unit = _value(row.get(vi), unit, vi in row.percents, match.reporting_format if match else "")
        obs = Observation(match.id if match else "", value, period, unit, p.name, row.sheet, row.number, key)
        if not match:
            result.unmatched.append(label)
            result.warn("unknown_metric", obs)
        elif match.id == "OI6525" and not _reported_count(row, headers, vi, label, p.name):
            result.warn("not_actual", obs)
        elif value is None:
            result.warn("invalid_value", obs)
        else:
            result.observations.append(obs)
    return _resolve(result, set())


__all__ = ["ImportResult", "Observation", "SPREADSHEET_SUFFIXES", "import_metrics", "merge_imports"]
