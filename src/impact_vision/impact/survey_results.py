"""Survey results from a CSV: customer voice with its uncertainty, offline.

``analyse_survey`` reads one row per respondent and reports NPS, first access,
change in quality of life, challenges and how many stay unresolved. Every number
carries its own ``n``. Free text and respondent IDs are never copied out.

**Small groups.** A figure based on fewer than ``min_n`` people is hidden, and
so are figures that would let a reader work it out: with one hidden group,
overall minus the visible groups gives it away, so another is hidden too
(complementary suppression). It also covers a second breakdown that splits the
same people. See :func:`_hidden_groups`.

**Margin of error** is the 95% normal approximation for a simple random sample.
It says nothing about who was never asked, so the report states the sampling
method next to it.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from collections.abc import Callable, Iterable
from datetime import date
from pathlib import Path
from typing import Any

KIND = "survey_result"
MIN_N = 10
Z = 1.96
SAMPLING = ("random", "census", "convenience", "unknown")
MEASURES = ("nps", "first_access", "qol_better", "qol_much_better", "qol_worse", "challenge", "unresolved")
# Lean Data question IDs (stakeholder_voice) and plain headers. ld_q1 asks whether the
# person had a similar option BEFORE, so "yes" there means it was not first access.
_HEADERS: dict[str, tuple[str, ...]] = {
    "nps": ("nps", "ld_q5_recommendation", "recommend", "likelihood_to_recommend"),
    "first_access": ("first_access",),
    "had_access_before": ("ld_q1_first_access", "had_access_before", "access_before"),
    "qol": ("quality_of_life", "qol", "ld_q3_quality_of_life"),
    "challenge": ("challenge", "challenges", "ld_q6_challenges", "had_challenge"),
    "resolved": ("resolved", "challenge_resolved", "issue_resolved"),
    "respondent": ("respondent_id", "respondent", "id"),
    "consent": ("consent",),
}
_YES = {"yes", "y", "true", "1", "是", "有"}
_NO = {"no", "n", "false", "0", "否", "沒有", "没有"}
_QOL = {
    "1": 1, "got worse": 1, "got much worse": 1, "very much worse": 1, "much worse": 1,
    "2": 2, "slightly worse": 2, "got slightly worse": 2,
    "3": 3, "no change": 3, "stayed the same": 3,
    "4": 4, "slightly improved": 4, "slightly better": 4,
    "5": 5, "greatly improved": 5, "very much improved": 5, "much better": 5,
}


def _norm(header: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", header.strip().casefold()).strip("_")


def _yes_no(raw: str) -> bool | None:
    word = raw.strip().casefold()
    return True if word in _YES else False if word in _NO else None


def _nps(raw: str) -> int | None:
    try:
        score = float(raw)
    except ValueError:
        return None
    return int(score) if score in range(11) else None


def _challenge(raw: str) -> bool | None:
    """Yes/no, or the Lean Data multi-select where "None" means no challenge."""
    known = _yes_no(raw)
    if known is not None:
        return known
    named = [p for p in re.split(r"[;,|]", raw) if p.strip()]
    if not named:
        return None
    return not all(p.strip().casefold() in {"none", "no challenge", "no challenges"} for p in named)


_READERS: dict[str, Callable[[str], Any]] = {
    "nps": _nps, "first_access": _yes_no, "had_access_before": _yes_no,
    "qol": lambda raw: _QOL.get(raw.strip().casefold()), "challenge": _challenge, "resolved": _yes_no,
}


def _columns(headers: list[str], given: dict[str, str]) -> dict[str, str]:
    unknown = set(given) - set(_HEADERS)
    if unknown:
        raise ValueError(f"Unknown field {', '.join(sorted(unknown))}; use {', '.join(_HEADERS)}")
    by_name = {_norm(h): h for h in headers}
    found = {}
    for field, header in given.items():
        if header not in headers:
            raise ValueError(f"The file has no column {header!r}")
        found[field] = header
    for field, names in _HEADERS.items():
        if field not in found and (hit := next((by_name[n] for n in names if n in by_name), None)):
            found[field] = hit
    if "first_access" in found and "had_access_before" in found:
        if "first_access" not in given and "had_access_before" in given:
            del found["first_access"]
        else:
            del found["had_access_before"]
    return found


# ------------------------------------------------------------------ statistics


def _share(flags: Iterable[bool | None]) -> dict[str, Any]:
    """A percentage with its margin. None where the normal approximation doesn't hold."""
    known = [f for f in flags if f is not None]
    n, hits = len(known), sum(1 for f in known if f)
    if not n:
        return {"n": 0, "value": None, "moe": None}
    p = hits / n
    moe = Z * math.sqrt(p * (1 - p) / n) * 100 if min(hits, n - hits) >= 5 else None
    return {"n": n, "value": round(p * 100, 1), "moe": round(moe, 1) if moe is not None else None}


def _net_promoter(scores: Iterable[int | None]) -> dict[str, Any]:
    known = [s for s in scores if s is not None]
    n = len(known)
    if not n:
        return {"n": 0, "value": None, "moe": None}
    up, down = sum(s >= 9 for s in known), sum(s <= 6 for s in known)
    p, d = up / n, down / n
    moe = Z * math.sqrt((p + d - (p - d) ** 2) / n) * 100 if n >= 30 else None
    return {"n": n, "value": round((p - d) * 100, 1), "moe": round(moe, 1) if moe is not None else None,
            "promoters": round(p * 100, 1), "detractors": round(d * 100, 1)}


def _measure(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    if name == "nps":
        return _net_promoter(r["nps"] for r in rows)
    if name.startswith("qol_"):
        test: Callable[[int], bool] = {"qol_better": lambda v: v >= 4, "qol_much_better": lambda v: v == 5,
                                       "qol_worse": lambda v: v <= 2}[name]
        return _share(None if r["qol"] is None else test(r["qol"]) for r in rows)
    if name == "unresolved":  # of the people who had a challenge and said whether it was resolved
        return _share(None if r["resolved"] is None else not r["resolved"] for r in rows if r["challenge"])
    return _share(r[name] for r in rows)


def _base(name: str, rows: list[dict[str, Any]]) -> frozenset[int]:
    """Who stands behind a measure: the row numbers that count towards its n."""
    if name == "respondents":
        return frozenset(r["row"] for r in rows)
    if name == "unresolved":
        return frozenset(r["row"] for r in rows if r["challenge"] and r["resolved"] is not None)
    field = "qol" if name.startswith("qol_") else name
    return frozenset(r["row"] for r in rows if r[field] is not None)


# ------------------------------------------------------------------ disclosure


Bases = dict[str, dict[str, frozenset[int]]]


def _blocks(groups: dict[str, frozenset[int]], others: dict[str, frozenset[int]]) -> list[tuple[set[str], set[str]]]:
    """Smallest sets of people that both breakdowns split exactly, as (groups, other groups)."""
    blocks: list[tuple[set[str], set[str]]] = []
    for g, people in groups.items():
        if not people:
            continue
        mine, theirs = {g}, {o for o, them in others.items() if them & people}
        for block in [b for b in blocks if b[1] & theirs]:
            blocks.remove(block)
            mine, theirs = mine | block[0], theirs | block[1]
        blocks.append((mine, theirs))
    return blocks


def _hidden_groups(bases: Bases, everyone: frozenset[int], min_n: int,
                   already: dict[str, set[str]] | None = None) -> dict[str, set[str]]:
    """Groups to hide per breakdown, for one measure.

    ``bases`` maps breakdown -> group -> the people behind that figure. Start by
    hiding every group under ``min_n``. Then take each set of people whose total a
    reader can work out: everyone, and, where a second breakdown splits the same
    set exactly, that set too. The hidden groups inside it are known *together* by
    subtraction, so there must be at least two, with ``min_n`` people or more
    between them. While that fails, hide the next smallest group. Hiding one can
    expose another, so repeat until nothing changes. Breakdowns are checked in
    pairs; combinations of three or more are not.
    """
    hidden = {d: {g for g, people in groups.items() if len(people) < min_n} | set((already or {}).get(d, ()))
              for d, groups in bases.items()}
    total_known = len(everyone) >= min_n

    def fix() -> bool:
        for dim, groups in bases.items():
            for other in [None, *(o for o in bases if o != dim)]:
                others = bases[other] if other else {"": everyone}
                off = hidden[other] if other else (set() if total_known else {""})
                blocks = _blocks(groups, others)
                known = [b for b in blocks if not b[1] & off]
                rest = [b for b in blocks if b[1] & off]
                if rest and total_known:  # everyone minus the visible blocks
                    known.append((set().union(*(b[0] for b in rest)), set().union(*(b[1] for b in rest))))
                for mine, theirs in known:
                    secret = mine & hidden[dim]
                    if not secret or (len(secret) > 1 and sum(len(groups[g]) for g in secret) >= min_n):
                        continue
                    visible = min(mine - secret, key=lambda g: (len(groups[g]), g), default=None)
                    if visible is not None:
                        hidden[dim].add(visible)
                        return True
                    if other and (shown := theirs - off):
                        hidden[other].add(min(shown, key=lambda o: (len(others[o]), o)))
                        return True
        return False

    while fix():
        pass
    return hidden


# -------------------------------------------------------------------- analysis


def parse_benchmarks(items: Iterable[str], source: str) -> dict[str, Any]:
    """``["nps=42"]`` plus where it comes from. There are no built-in benchmarks."""
    values: dict[str, float] = {}
    for item in items:
        name, _, raw = item.partition("=")
        if name.strip() not in MEASURES:
            raise ValueError(f"Unknown benchmark {name.strip()!r}; use {', '.join(MEASURES)}")
        try:
            value = float(raw)
        except ValueError:
            raise ValueError(f"Benchmark {item!r} should look like nps=42") from None
        low = -100 if name.strip() == "nps" else 0
        if not low <= value <= 100:
            raise ValueError(f"Benchmark {item!r} is outside {low} to 100")
        values[name.strip()] = value
    if values and not source.strip():
        raise ValueError("A benchmark needs its source: publisher, title and year")
    return {"values": values, "source": source.strip()} if values else {}


def analyse_survey(text: str, *, title: str = "Survey results", segments: Iterable[str] = (), columns:
                   dict[str, str] | None = None, invited: int | None = None, min_n: int = MIN_N,
                   sampling: str = "unknown", method: str = "", fieldwork: str = "",
                   benchmark: dict[str, Any] | None = None) -> dict[str, Any]:
    """Aggregate a CSV export. The result holds no respondent-level data and no hidden figure."""
    if sampling not in SAMPLING:
        raise ValueError(f"sampling must be one of {', '.join(SAMPLING)}")
    if min_n < 5:
        raise ValueError("The minimum group size can't be below 5")
    if benchmark and not str(benchmark.get("source") or "").strip():
        raise ValueError("A benchmark needs its source: publisher, title and year")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    headers = [h for h in reader.fieldnames or [] if h]
    if not headers:
        raise ValueError("The file has no header row")
    cols = _columns(headers, dict(columns or {}))
    if not set(cols) & set(_READERS):
        raise ValueError("No survey question found. Name the columns, for example --column nps='Q5 score'")
    wanted = list(dict.fromkeys(segments))
    for s in wanted:
        if s not in headers:
            raise ValueError(f"The file has no column {s!r}")
        if s == cols.get("respondent"):
            raise ValueError("The respondent ID can't be a segment")
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    excluded = {"no_consent": 0, "duplicate": 0, "empty": 0}
    unreadable: dict[str, int] = {}
    for number, raw in enumerate(reader):
        cell = {k: (raw.get(h) or "").strip() for k, h in cols.items()}
        if "consent" in cols and _yes_no(cell["consent"]) is not True:
            excluded["no_consent"] += 1
            continue
        if not any(cell.get(f) for f in _READERS):
            excluded["empty"] += 1
            continue
        if cell.get("respondent"):
            if cell["respondent"] in seen:
                excluded["duplicate"] += 1
                continue
            seen.add(cell["respondent"])
        row: dict[str, Any] = {"row": number}
        for field, read in _READERS.items():
            row[field] = read(cell[field]) if cell.get(field) else None
            if cell.get(field) and row[field] is None:
                unreadable[field] = unreadable.get(field, 0) + 1
        if "had_access_before" in cols:
            row["first_access"] = None if row["had_access_before"] is None else not row["had_access_before"]
        row["segments"] = {s: " ".join((raw.get(s) or "").split())[:80] for s in wanted}
        rows.append(row)
    if invited is not None and invited < len(rows):
        raise ValueError(f"{len(rows)} people answered but only {invited} were invited. Check the count")
    asked = [m for m in MEASURES if _asked(m, cols)]
    everyone = _base("respondents", rows)
    overall = {}
    for m in asked:
        result = _measure(m, rows)
        overall[m] = result if result["n"] >= min_n else {"hidden": True}
    split = {s: _groups(rows, s) for s in wanted}
    by_people = _hidden_groups({s: {g: _base("respondents", people) for g, people in groups.items()}
                                for s, groups in split.items()}, everyone, min_n)
    by_measure: dict[str, dict[str, set[str]]] = {}
    for m in asked:
        by_measure[m] = _hidden_groups(
            {s: {g: _base(m, people) for g, people in groups.items()} for s, groups in split.items()},
            _base(m, rows), min_n, by_people)
    tables = []
    for s, groups in split.items():
        lines = []
        for g, people in sorted(groups.items(), key=lambda kv: (kv[0] == "", kv[0].casefold())):
            if g in by_people[s]:
                lines.append({"group": g, "hidden": True})
                continue
            lines.append({"group": g, "hidden": False, "n": len(people), "measures": {
                m: {"hidden": True} if g in by_measure[m][s] else _measure(m, people) for m in asked}})
        tables.append({"segment": s, "groups": lines, "any_hidden": bool(by_people[s]) or any(
            by_measure[m][s] for m in asked)})
    bench = {m: v for m, v in ((benchmark or {}).get("values") or {}).items() if "value" in overall.get(m, {})}
    return {
        "title": title, "as_of": date.today().isoformat(), "fieldwork": fieldwork.strip(), "method": method.strip(),
        "sampling": sampling, "min_n": min_n, "n": len(rows), "invited": invited,
        "response_rate": round(len(rows) / invited * 100, 1) if invited else None,
        "asked": asked, "missing": [m for m in MEASURES if m not in asked], "overall": overall, "segments": tables,
        "had_access_before": "had_access_before" in cols,
        "excluded": excluded, "unreadable": unreadable,
        "benchmark": {"values": bench, "source": (benchmark or {})["source"]} if bench and benchmark else None,
    }


def _asked(measure: str, cols: dict[str, str]) -> bool:
    if measure.startswith("qol_"):
        return "qol" in cols
    if measure == "first_access":
        return "first_access" in cols or "had_access_before" in cols
    if measure == "unresolved":
        return "challenge" in cols and "resolved" in cols
    return measure in cols


def _groups(rows: list[dict[str, Any]], segment: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        out.setdefault(r["segments"][segment], []).append(r)
    return out


def analyse_survey_file(path: str | Path, **kwargs: Any) -> dict[str, Any]:
    return analyse_survey(Path(path).read_text(encoding="utf-8-sig"), **kwargs)


# --------------------------------------------------------------------- record


def _store() -> Any:
    from impact_vision.impact.state_store import get_state_store

    return get_state_store()


def save_survey(company: str, result: dict[str, Any]) -> None:
    """Keep the aggregate on the company record, so the LP report can cite it."""
    from impact_vision.impact.company_record import require_company

    require_company(company)
    key = json.dumps([company, result["title"], result["fieldwork"] or result["as_of"]], ensure_ascii=False)
    _store().put("default", KIND, key, {"company": company, "result": result})


def surveys_for(company: str) -> list[dict[str, Any]]:
    store = _store()
    found = [r for k in store.keys("default", KIND) if (r := store.get("default", KIND, k))]
    return sorted((r["result"] for r in found if r["company"] == company), key=lambda r: str(r["as_of"]))


# --------------------------------------------------------------------- render


def render_survey_report(result: dict[str, Any], *, company: str = "", lang: str = "en", theme: str = "") -> str:
    from impact_vision.impact.ai_provenance import machine_marking, mark_html
    from impact_vision.impact.report_templates.decision_report import _env, design_css, monogram
    from impact_vision.impact.report_templates.design.strings import normalize_lang, translator

    lang = normalize_lang(lang)
    html = _env().get_template("survey_results.html.j2").render(
        v=result, company=company, css=design_css(), t=translator(lang), lang=lang,
        monogram=monogram(company or result["title"]), theme=theme if theme in {"light", "dark"} else "")
    return mark_html(html, machine_marking())


__all__ = ["MEASURES", "MIN_N", "SAMPLING", "analyse_survey", "analyse_survey_file", "parse_benchmarks",
           "render_survey_report", "save_survey", "surveys_for"]
