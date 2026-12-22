"""Document structure the sentence extractors can't see (roadmap v8 W2.1).

Pitch decks put their best numbers in tables. A sentence-based extractor sees
``| Patients treated | 18,000 | 31,000 |`` as noise, so :func:`tables_to_sentences`
rewrites each table row as a sentence that says what the row says::

    | Metric           | 2023   | 2024   | 2028 target |
    | Patients treated | 18,000 | 31,000 | 90,000      |
    →  31,000 patients treated in 2024 (18,000 in 2023).
       Projected figure or target for 2028: 90,000 patients treated.

The latest completed year leads whatever the column order, earlier years follow
in brackets, and a row whose label starts with a count noun ("Patients
treated", "Farmers reached") puts the number first, the way the claim
extractors expect it. Target, plan, forecast and budget columns, and years that
start after the document's own date (today when it has none), are never results:
they get a sentence of their own that ``quantity_roles.is_forward_looking``
recognises.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

_ROW = re.compile(r"^\s*\|(.+)\|\s*$")
_SEPARATOR = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_NUMBER = re.compile(r"^[~≈<>]?\s*[$€£]?\s*\d[\d,]*(?:\.\d+)?\s*(?:%|[kKmM]|million|bn)?\b")
_COUNT_NOUNS = ("patients", "students", "households", "farmers", "smallholders", "customers", "clients", "users",
                "employees", "staff", "workers", "people", "individuals", "families", "beneficiaries", "learners",
                "borrowers", "jobs", "loans", "trees", "tenants", "residents", "children", "women", "girls")

# --------------------------------------------------------------------------- column labels

_SPLIT_YEAR = re.compile(r"(?<![\d,.])(?:FY\s?)?((?:19|20)?\d{2})\s?[/-]\s?((?:19|20)?\d{2})(?![\d,./-])", re.I)
_FISCAL_YEAR = re.compile(r"\bFY\s?['’]?((?:19|20)\d{2}|\d{2})\s?([AEFBP])?\b", re.I)
_CALENDAR_YEAR = re.compile(r"(?<![\d,.])(?:CY\s?)?((?:19|20)\d{2})(?:\s?([AEFBP])\b)?(?![\d,]*\d)", re.I)
_MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
_MONTHS.update({name.lower(): i for i, name in enumerate(calendar.month_abbr) if name})
_MONTHS["sept"] = 9
_MONTH = r"(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?"
_YEAR_ENDED = re.compile(r"\b(?:(?:fiscal|financial|full)\s+)?(?:year|FY|YE|(?:12|twelve)\s+months)\s*(?:ended|ending|end|to)?\s+"
                         r"(?:\d{1,2}(?:st|nd|rd|th)?\s+)?" + _MONTH + r"(?:\s+\d{1,2}(?:st)?,)?(?=\s+(?:19|20)\d{2})", re.I)
_CJK_WORDS = ((r"目標|目标|計劃|计划|預測|预测|預算|预算|預計|预计|規劃|规划", " target "),
              (r"實際|实际|實績|实绩|已完成|完成", " actual "), (r"基線|基线", " baseline "),
              (r"年度|財年|财年|年", " year "), (r"數值|数值", " value "))
_TARGET_WORDS = {"target", "targets", "targeted", "forecast", "forecasts", "forecasted", "projection", "projections",
                 "projected", "goal", "goals", "planned", "expected", "estimate", "estimated", "outlook"}
_WEAK_TARGET_WORDS = {"plan", "plans", "budget", "budgets", "budgeted"}  # also ordinary column topics
_ACTUAL_WORDS = {"actual", "actuals", "achieved", "achievement", "achievements", "result", "results", "reported",
                 "realised", "realized", "outturn", "audited", "unaudited", "observed", "measured", "historical"}
_FILLER = {"value", "values", "figure", "figures", "number", "total", "amount", "for", "by", "end", "of", "the", "at",
           "as", "in", "our", "full", "year", "annual", "fiscal", "financial", "calendar", "revised", "original",
           "approved", "latest", "current", "stated", "only"}
_UNIT_WORDS = re.compile(
    r"^(?:usd|eur|gbp|hkd|cny|rmb|inr|kes|[$€£]|%|'?000s?|thousands?|millions?|billions?|k|m|mn|bn|"
    r"[kmg]?t(?:onnes?)?(?:co2e?)?|kgco2e?|[kmgt]wh|people|ha|hectares)$", re.I)
_UNIT_HEADERS = {"unit", "units", "uom", "unit of measure", "單位", "单位"}


@dataclass(frozen=True)
class ColumnLabel:
    """A heading that only says *when* or *on what basis* ("FY24", "2028 target", "Actual")."""

    year: int = 0         # calendar year the period ends in; 0 = no year
    fiscal: bool = False
    basis: str = ""       # actual | target | baseline | partial | ""
    period: str = ""      # the year as printed
    unit: str = ""
    weak: bool = False    # "Plan" / "Budget": a target only beside a year or an actual


def _full_year(text: str) -> int:
    return int(text) if len(text) == 4 else 2000 + int(text)


def read_label(text: object) -> ColumnLabel | None:
    """Parse a heading made only of a year and/or a basis; None when it names anything else.

    "Target group", "Health plan members" and "Q1 2024" are topics, not labels.
    """
    raw = re.sub(r"[*_`]", " ", str(text or "")).replace("–", "-").replace("—", "-").strip()
    if not raw or len(raw) > 60:
        return None
    rest, year, fiscal, period, suffix = raw, 0, False, "", ""
    ended = _YEAR_ENDED.search(rest)
    if ended:
        fiscal = not re.search(r"\bdec", ended.group(0), re.I)
        rest = rest[:ended.start()] + " " + rest[ended.end():]
    rest = re.sub(r"\b31(?:st)?\s+dec(?:ember)?\b", " ", rest, flags=re.I)
    rest = re.sub(r"\b((?:19|20)\d{2})-12-31\b", r"\1", rest)
    m = _SPLIT_YEAR.search(rest)
    if m and (len(m[1]) == 4 or m[0].lower().startswith("fy")) and _full_year(m[2]) == _full_year(m[1]) + 1:
        year, fiscal, period = _full_year(m[2]), True, m[0]
    elif m := _FISCAL_YEAR.search(rest):
        year, fiscal, period, suffix = _full_year(m[1]), True, m[0], m[2] or ""
    elif m := _CALENDAR_YEAR.search(rest):
        year, period, suffix = int(m[1]), m[0], m[2] or ""
    if m and year:
        rest = rest[:m.start()] + " " + rest[m.end():]
        if suffix:
            period = period[:-1]
    for pattern, word in _CJK_WORDS:
        rest = re.sub(pattern, word, rest)
    rest = re.sub(r"\b(?:year[\s-]to[\s-]date|YTD)\b", " partial ", rest, flags=re.I)
    rest = re.sub(r"^\s*to[\s-]date\s*$", " actual ", rest, flags=re.I)
    words = [w for w in re.split(r"[\s()\[\],;:/.-]+", rest) if w]
    if not year and words and words[-1].lower() == "year":
        return None  # "Target year" holds a year, not a figure
    kinds: set[str] = {"target"} if suffix and suffix.upper() != "A" else {"actual"} if suffix else set()
    unit, strong = "", bool(kinds & {"target"})
    for printed in words:
        word = printed.lower()
        if word in _TARGET_WORDS:
            kinds.add("target")
            strong = True
        elif word in _WEAK_TARGET_WORDS:
            kinds.add("target")
        elif word in _ACTUAL_WORDS:
            kinds.add("actual")
        elif word in {"baseline", "partial"}:
            kinds.add(word)
        elif _UNIT_WORDS.match(word) and not unit:
            unit = printed
        elif word not in _FILLER:
            return None
    if not year and not kinds:
        return None
    basis = next((k for k in ("target", "partial", "baseline", "actual") if k in kinds), "")
    return ColumnLabel(year, fiscal, basis, period.strip(), unit, basis == "target" and not strong)


def is_target_word(text: object) -> bool:
    """Is the whole cell a designation such as "Target", "2027 forecast" or "Planned"?"""
    label = read_label(text)
    return label is not None and label.basis == "target"


# --------------------------------------------------------------------------- dates

_DATE = (r"(?:(?P<iso>(?:19|20)\d{2}-\d{2}(?:-\d{2})?)|(?:(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+)?(?P<month>" + _MONTH
         + r")(?:\s+(?P<day2>\d{1,2})(?:st|nd|rd|th)?,)?,?\s+(?P<year>(?:19|20)\d{2}))")
# "Launch date: March 2019" or "serving Kenya since March 2019" is history, not the document's date.
_LABELLED_DATE = re.compile(
    r"(?:^|[|,;(–—·]\s*)(?:(?:report(?:ing)?|document|publication|issue)\s+date|dated?|as\s+(?:of|at)|last\s+updated|"
    r"updated|published|prepared|issued)\s*(?:on|in)?\s*[:\-–—]?\s*" + _DATE, re.I)
_AS_OF_DATE = re.compile(r"\bas\s+(?:of|at)\s+" + _DATE, re.I)
_DATE_LINE = re.compile(r"^" + _DATE + r"$", re.I)
_TITLE_DATE = re.compile(r"(?:[|,(–—·-]|\b(?:deck|report|update|memo|presentation|pitch|sheet|kpis?))\s*" + _DATE + r"\)?$", re.I)
_YEARLY_REPORT = re.compile(r"\b(?:annual|impact|sustainability|esg)\s+report\b", re.I)


def _date_of(m: re.Match[str]) -> date | None:
    """A month without a day means the end of that month."""
    if m["iso"]:
        parts = [int(p) for p in m["iso"].split("-")]
        year, month, day = parts[0], parts[1], parts[2] if len(parts) > 2 else 0
    else:
        year, month = int(m["year"]), _MONTHS[m["month"].lower().rstrip(".")]
        day = int(m["day"] or m["day2"] or 0)
    try:
        return date(year, month, day or calendar.monthrange(year, month)[1])
    except (ValueError, calendar.IllegalMonthError):
        return None


def document_as_of(text: str, today: date | None = None) -> date:
    """The date the document gives for itself near its start, never later than today.

    Only a labelled date, a date on a line of its own, a date closing the title
    or the year of an annual report counts; a date inside a sentence does not.
    """
    now = today or date.today()
    found: list[date] = []
    lines = [ln for raw in (text or "").splitlines() if (ln := raw.strip(" #*_\t"))][:40]
    for i, line in enumerate(lines):
        if line.startswith("|") or len(line) > 160:
            continue
        m = _LABELLED_DATE.search(line) if len(line) <= 80 and not line.endswith(".") else None
        m = m or (_DATE_LINE.match(line) if i < 5 else None)
        m = m or (_TITLE_DATE.search(line) or _AS_OF_DATE.search(line) if i < 2 and not line.endswith(".") else None)
        if m:
            if day := _date_of(m):
                found.append(day)
        elif i < 3 and len(line) <= 80 and _YEARLY_REPORT.search(line):
            rest = _YEARLY_REPORT.sub(" ", line)
            for year in (_SPLIT_YEAR, _FISCAL_YEAR, _CALENDAR_YEAR):
                if y := year.search(rest):
                    found.append(date(_full_year(y[2] if year is _SPLIT_YEAR else y[1]), 12, 31))
                    break
    return min(max(found), now) if found else now


def year_status(year: int, fiscal: bool, as_of: date) -> str:
    """complete | partial | future. Fiscal year-ends other than December have passed by October."""
    if year > as_of.year:
        return "future"
    if year < as_of.year or (as_of.month, as_of.day) == (12, 31) or (fiscal and as_of.month >= 10):
        return "complete"
    return "partial"


# --------------------------------------------------------------------------- tables

def _cells(line: str) -> list[str] | None:
    m = _ROW.match(line)
    return [c.strip() for c in m.group(1).split("|")] if m else None


def _lower_first(label: str) -> str:
    return label[0].lower() + label[1:]


def _with_unit(value: str, unit: str, noun_led: bool) -> str:
    if not unit or re.search(r"[^\W\d_]|%", value):
        return value
    if re.fullmatch(r"(?:in\s+)?(?:'?000s?|thousands?)", unit, re.I):
        return f"{value} thousand"
    if noun_led and not re.fullmatch(r"millions?|billions?|bn|mn|k|m", unit, re.I):
        return value  # "4,000 students enrolled" already says what is counted
    return f"{unit}{value}" if unit in "$€£" else f"{value}{unit}" if unit == "%" else f"{value} {unit}"


def _plain_sentence(label: str, noun_led: bool, header: list[str], values: list[str]) -> str:
    """A row without periods: every column, as "heading: value"."""
    cols = [f"{h}: {v}" if h else v for h, v in zip(header, values) if v]
    if noun_led and len(cols) == 1:
        return f"{next(v for v in values if v)} {_lower_first(label)}."
    return f"{label}: " + "; ".join(cols) + "."


_DESIGNATION = r"(?:targets?|forecasts?|projections?|goals?|plan(?:ned)?|projected|budget|目標|目标|預測|预测)"
# "Students enrolled (target)", "Students enrolled – 2028 target", "Student target"; not "progress vs target".
_ROW_TARGET = re.compile(
    r"^(?:planned|projected|forecast(?:ed)?|budgeted)\s|"
    r"(?:[(\[,:]|\s[-–—])\s*(?:\d{4}\s+)?" + _DESIGNATION + r"(?:\s+\d{4})?\s*[)\]]?$|"
    r"(?<!\bof)(?<!\bvs)(?<!\bvs\.)(?<!\bon)(?<!\bto)(?<!\bversus)(?<!\bagainst)\s(?:target|forecast|projection)$", re.I)
_VALUE_IS_TARGET = re.compile(r"\s*[(\[]\s*" + _DESIGNATION + r"\s*[)\]]\s*$|\s+" + _DESIGNATION + r"\s*$", re.I)
_TARGET_IN_BRACKETS = re.compile(r"\s*[(\[]\s*" + _DESIGNATION + r"\s*[:=]?\s*([^)\]]*\d[^)\]]*)[)\]]", re.I)


def _row_sentences(label: str, header: list[str], values: list[str], as_of: date) -> list[str]:
    label = re.sub(r"[*_`]", "", label).strip().rstrip(":")
    header = [re.sub(r"[*`]", "", h).strip() for h in header]
    values = [re.sub(r"[*`]", "", v).strip() for v in values]
    header += [""] * (len(values) - len(header))
    numeric = [i for i, v in enumerate(values) if v and _NUMBER.match(v)]
    if not label or not numeric:
        return []
    noun_led = label.split()[0].lower() in _COUNT_NOUNS
    labels = [read_label(h) for h in header]
    dated_table = any(x and (x.year or x.basis == "actual" or (x.basis == "target" and not x.weak)) for x in labels)
    if not dated_table:
        labels = [None if x and x.weak else x for x in labels]
    row_label = read_label(label)
    row_target = bool(_ROW_TARGET.search(label)) or any(
        is_target_word(v) for i, v in enumerate(values) if v and i not in numeric) or (
        row_label is not None and (row_label.basis == "target" or year_status(
            row_label.year, row_label.fiscal, as_of) == "future"))
    unit = next((v for h, v in zip(header, values) if h.lower() in _UNIT_HEADERS), "")

    targets: list[tuple[ColumnLabel, str, str]] = []
    done: list[tuple[ColumnLabel, str]] = []
    partial: list[tuple[ColumnLabel, str]] = []
    baseline: list[str] = []
    topics: list[int] = []
    moved: set[int] = set()  # numeric cells restated as targets
    for i in numeric:
        found = labels[i]
        x = found or ColumnLabel()
        value = values[i]
        if beside := _TARGET_IN_BRACKETS.search(value):  # "4,000 (target 5,000)"
            value = value[:beside.start()] + value[beside.end():]
            values[i] = value
            targets.append((x, _with_unit(beside[1].strip(), x.unit or unit, noun_led), ""))
        marked = _VALUE_IS_TARGET.search(value)
        value = _with_unit(value[:marked.start()] if marked else value, x.unit or unit, noun_led)
        status = year_status(x.year, x.fiscal, as_of) if x.year else "complete"
        if row_target or x.basis == "target" or status == "future" or marked:
            targets.append((x, value, f"{header[i]}: " if header[i] and not found and len(numeric) > 1 else ""))
            moved.add(i)
        elif found is None:
            topics.append(i)
        elif x.basis == "baseline" and not x.year:
            baseline.append(value)
        elif x.basis == "partial" or (status == "partial" and x.basis != "actual"):
            partial.append((x, value))
        else:
            done.append((x, value))

    out: list[str] = []
    has_years = any(x.year for x, _ in done + partial)
    if not has_years and not (targets and done and not topics):
        # No year to order by: name every remaining column, targets kept apart.
        keep = [i for i, v in enumerate(values) if v and i not in moved and not (targets and is_target_word(v))]
        if any(i in numeric for i in keep) and not row_target:
            out.append(_plain_sentence(label, noun_led, [header[i] for i in keep], [values[i] for i in keep]))
    else:
        # An undated "Actual" is the current figure; otherwise the latest completed year.
        done.sort(key=lambda p: (p[0].year or 9999, p[0].basis == "actual"))
        partial.sort(key=lambda p: p[0].year)
        (x, value), earlier = (done[-1], done[:-1]) if done else (partial.pop(), [])
        when = f" in {x.period}" if x.year else ""
        notes = [f"{v} in {p.period}" if p.year else v for p, v in reversed(earlier)]
        notes += [f"{v} at baseline" for v in baseline]
        notes += [f"{v} in {p.period or 'the current year'}, year not complete" for p, v in partial]
        if not done:
            notes.insert(0, "year not complete")
        body = f"{value} {_lower_first(label)}{when}" if noun_led else f"{label}: {value}{when}"
        out.append(body + (f" ({', '.join(notes)})" if notes else "") + ".")
    for x, value, topic in targets:
        what = f"{value} {_lower_first(label)}" if noun_led and not topic else f"{label}: {topic}{value}"
        out.append(f"Projected figure or target{f' for {x.period}' if x.year else ''}: {what}.")
    if has_years or targets:
        for h, v in zip(header, values):  # units are used above; notes and sources stay readable
            if (re.search(r"[^\W\d_]{4}", v) and not _NUMBER.match(v) and h.lower() not in _UNIT_HEADERS
                    and read_label(v) is None and v not in " ".join(out)):
                out.append(f"{h}: {v.rstrip('.')}." if h else f"{v.rstrip('.')}.")
    return out


def tables_to_sentences(text: str, *, as_of: date | None = None) -> str:
    """Replace pipe tables with sentences for each data row; other text is unchanged.

    ``as_of`` decides which years are still to come (default: the document's
    own date, else today).
    """
    if "|" not in (text or ""):
        return text or ""
    as_of = as_of or document_as_of(text)
    lines = text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        header = _cells(lines[i])
        if header and i + 1 < len(lines) and _SEPARATOR.match(lines[i + 1]):
            j = i + 2
            rows: list[str] = []
            converted = False
            while j < len(lines) and (row := _cells(lines[j])) is not None:
                sentences = _row_sentences(row[0], header[1:], row[1:], as_of)
                converted = converted or bool(sentences)
                # A row with no figure ("| Region | Kenya |") keeps its own words.
                rows.extend([f"- {s}" for s in sentences] or [lines[j]])
                j += 1
            out.extend(rows if converted else lines[i:j])
            i = j
            continue
        out.append(lines[i])
        i += 1
    return "\n".join(out)


def pipe_table(rows: list[list[str]]) -> list[str]:
    """Rows of cells (from Word or PowerPoint) as the lines of one pipe table.

    A first row that already holds figures is data, so it gets an empty header.
    """
    grid = [[re.sub(r"\s+", " ", (c or "").replace("|", "/")).strip() for c in row] for row in rows]
    grid = [row for row in grid if any(row)]
    if not grid:
        return []
    width = max(map(len, grid))
    if width == 1 or len(grid) == 1:
        return [c for row in grid for c in row if c]  # a frame around text, not a table
    grid = [row + [""] * (width - len(row)) for row in grid]
    if any(_NUMBER.match(c) and read_label(c) is None for c in grid[0][1:]):
        grid.insert(0, [""] * width)
    lines = ["| " + " | ".join(row) + " |" for row in grid]
    return [lines[0], "|" + "---|" * width, *lines[1:]]


@dataclass(frozen=True)
class TableCell:
    """One grid position. ``origin`` is False where a merged cell continues."""

    text: str
    origin: bool = True


def merged_table(rows: list[list[TableCell]]) -> list[str]:
    """Pipe-table lines for a grid that may contain merged cells.

    A merged heading or row label applies to everything it spans, so it is
    repeated; a merged figure is stated once. Equal values in separate cells
    are separate values and are always kept.
    """
    rows = [r for r in rows if any(c.text.strip() for c in r)]
    out: list[str] = []
    while rows and len(rows[0]) > 1 and all(not c.origin for c in rows[0][1:]):
        out.append(rows.pop(0)[0].text.strip())  # a title merged across the whole table
    if not rows:
        return out
    head = [c.text for c in rows[0]]
    body = rows[1:]
    spans = any(not c.origin for c in rows[0][1:])
    if spans and body and (not body[0][0].text.strip() or not body[0][0].origin):
        # Two-line heading: "2024" across "Actual" and "Target".
        head = [a if a.strip() == c.text.strip() else f"{a} {c.text}".strip() for a, c in zip(head, body[0])]
        body = body[1:]
    grid = [head] + [[c.text if c.origin or j == 0 else "" for j, c in enumerate(row)] for row in body]
    return out + pipe_table(grid)


def prepare_text(text: str) -> str:
    """Everything a document needs before sentence extraction."""
    return tables_to_sentences(text)


__all__ = ["ColumnLabel", "TableCell", "document_as_of", "is_target_word", "merged_table", "pipe_table", "prepare_text",
           "read_label", "tables_to_sentences", "year_status"]
