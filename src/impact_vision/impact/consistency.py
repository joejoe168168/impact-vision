"""Do the documents give two different figures for the same thing?

When a deck states "42,000 households" on one page and "24,000 households" on
another, the first value used to win and the second vanished. A reviewer
looks for exactly this, so :func:`find_conflicts` keeps every reported value
per IRIS+ metric and reports the ones that disagree.

Two figures are a conflict when they map to the same metric, differ by more
than the tolerance in ``methodology/v2.yaml`` (``consistency``), and are not
explained by time: when the two sentences name different years, or only one
names a year ("24,000 in 2023" against "42,000 households"), the difference
reads as growth, not a contradiction. Targets and derived values are never
compared.

A KPI spreadsheet is a document too: its reported figures are compared with
the claims for the same period, and never with each other (``metric_import``
already withholds a sheet that contradicts itself).
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Iterable

if TYPE_CHECKING:
    from impact_vision.impact.metric_import import ImportResult

_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_SPLIT_YEAR = re.compile(r"\b(?:FY\s?(?:20)?|20)(\d{2})/(?:20)?(\d{2})\b", re.I)
_FISCAL_YEAR = re.compile(r"\bFY\s?['’]?(?:20)?(\d{2})\b", re.I)
# "31,000 patients in 2024 (18,000 in 2023)": the brackets hold history, not the period of the claim.
_HISTORY = re.compile(r"\([^()]*\d[^()]*\b(?:in|from)\s+(?:FY\s?)?[\d/]{2,7}\b[^()]*\)", re.I)


def _claim(claim: Any) -> tuple[str, str, int | None]:
    get = claim.get if isinstance(claim, dict) else lambda k, d=None: getattr(claim, k, d)
    return str(get("text", "") or ""), str(get("category", "") or ""), get("source_page")


def _years(text: str) -> set[str]:
    """The years a sentence reports on. A fiscal year counts as the year it ends in."""
    def read(part: str) -> set[str]:
        found: set[str] = set()

        def split(m: re.Match[str]) -> str:
            if (int(m[1]) + 1) % 100 != int(m[2]):
                return m[0]
            found.add(f"20{m[2]}")
            return " "

        rest = _SPLIT_YEAR.sub(split, part)
        return found | {f"20{y}" for y in _FISCAL_YEAR.findall(rest)} | set(_YEAR.findall(rest))

    return read(_HISTORY.sub(" ", text)) or read(text)


def _sheet_rows(imported: ImportResult) -> list[tuple[str, dict[str, Any]]]:
    """Annual or undated numeric figures the spreadsheets report as results."""
    from datetime import date

    from impact_vision.impact.metric_import import _number_text

    overridden = {w["metric_id"] for w in imported.warnings if w["code"] == "caller_override"}
    out = []
    for obs in imported.observations:
        kind, n = obs.period_key
        if kind in {"year", "fiscal year"}:
            years = {str(n)}
        elif kind == "date" and (day := date.fromordinal(n)).month == 12 and day.day == 31:
            years = {str(day.year)}
        elif kind or obs.period:
            continue  # a quarter or month is not comparable with an annual claim
        else:
            years = set()
        if obs.metric_id in overridden or isinstance(obs.value, bool) or not isinstance(obs.value, (int, float)):
            continue
        shown = _number_text(obs.value)
        place = ", ".join(p for p in (obs.source, f"sheet {obs.sheet}" if obs.sheet else "", f"row {obs.row}") if p)
        written = (f" (written as {_number_text(obs.original_value)} {obs.original_unit})"
                   if obs.original_value is not None else "")
        out.append((obs.metric_id, {
            "value": float(obs.value), "display": f"{shown} {obs.unit}".strip(), "unit": obs.unit, "sheet": True,
            "sentence": f"{place}: {obs.metric_id} = {shown} {obs.unit}".strip()
                        + (f" in {obs.period}" if obs.period else "") + written,
            "page": None, "years": years}))
    return out


def _comparable(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """At least one side is a document claim, and a sheet's stated unit is the claim's unit."""
    if a["sheet"] and b["sheet"]:
        return False
    if a["sheet"] == b["sheet"]:
        return True
    sheet, claim = (a, b) if a["sheet"] else (b, a)
    if not claim["unit"]:  # a count: "people", "students" and no unit all name it, a share or a rate does not
        return not re.search(r"%|/|\bper\b", sheet["unit"])
    return not sheet["unit"] or sheet["unit"].casefold() == claim["unit"].casefold()


def find_conflicts(claims: Iterable[Any], imported: ImportResult | None = None) -> list[dict[str, Any]]:
    """Metrics the documents (and *imported* spreadsheets) report with materially different values."""
    from impact_vision.impact.claim_metric_mapper import map_claim_metrics
    from impact_vision.impact.expected_impact import params

    cfg = params().get("consistency") or {}
    tolerance = float(cfg.get("tolerance", 0.10))
    seen: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        text, category, page = _claim(claim)
        if not text or category in {"commitment", "intent"}:
            continue
        for mapping in map_claim_metrics(text):
            if mapping.derived:
                continue
            rows = seen.setdefault(mapping.metric_id, [])
            if all(r["sentence"] != text.strip(" -•*\t") for r in rows):
                rows.append({"value": float(mapping.value), "display": mapping.display, "unit": mapping.unit,
                             "sheet": False, "sentence": text.strip(" -•*\t"),
                             "page": page, "years": _years(text)})
    for metric_id, row in _sheet_rows(imported) if imported is not None else []:
        if metric_id in seen:
            seen[metric_id].append(row)

    conflicts: list[dict[str, Any]] = []
    for metric_id, rows in seen.items():
        if len(rows) < 2:
            continue
        by_period: dict[frozenset[str], list[dict[str, Any]]] = {}
        for r in rows:
            by_period.setdefault(frozenset(r["years"]), []).append(r)
        best_pair: tuple[dict[str, Any], dict[str, Any]] | None = None
        best_diff = 0.0
        for group in by_period.values():
            if len(group) < 2:
                continue
            for i, a in enumerate(group):
                for b in group[i + 1:]:
                    low, high = (a, b) if a["value"] <= b["value"] else (b, a)
                    if high["value"] <= 0 or not _comparable(a, b):
                        continue
                    diff = (high["value"] - low["value"]) / high["value"]
                    if diff > tolerance and diff > best_diff:
                        best_diff = diff
                        best_pair = (low, high)
        if best_pair is None:
            continue
        low, high = best_pair
        conflicts.append({
            "metric_id": metric_id,
            "values": [low["display"], high["display"]],
            "difference_pct": round(100 * best_diff),
            "sources": [{"value": r["display"], "sentence": r["sentence"], "page": r["page"]} for r in (low, high)],
        })
    conflicts.sort(key=lambda c: -c["difference_pct"])
    return conflicts[: int(cfg.get("max_items", 5))]


def plan_items(conflicts: list[dict[str, Any]], names: dict[str, str] | None = None) -> list[dict[str, str]]:
    """Evidence-plan entry for the largest conflict: settle it before anything else."""
    names = names or {}
    out = []
    for c in conflicts[:1]:
        label = names.get(c["metric_id"]) or c["metric_id"]
        out.append({
            "action": f"Reconcile the two figures given for {label}: {c['values'][0]} and {c['values'][1]}.",
            "why": f"The documents disagree by {c['difference_pct']}%, so every number built on this one is in doubt.",
            "kind": "reconcile",
        })
    return out


# --------------------------------------------------------------------------- plausibility

@lru_cache(maxsize=1)
def _populations() -> dict[str, tuple[str, int, int]]:
    """Lower-cased name or alias → (display name, population, year)."""
    import yaml

    from impact_vision.impact._paths import data_path

    path = data_path("population.yaml")
    if not path.exists():
        return {}
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out: dict[str, tuple[str, int, int]] = {}
    for row in [*(doc.get("regions") or []), *(doc.get("countries") or [])]:  # a country wins over a region
        entry = (str(row["name"]), int(row["population"]), int(row["year"]))
        for name in (row["name"], row.get("iso3", ""), *(row.get("aliases") or [])):
            text = str(name)
            # Short lower-case Latin strings ("Chad" is fine, "Fiji" is fine, "us" is not) would match by accident.
            if text and (len(text) > 3 or text.isupper() or not text.isascii()):
                out[text.lower()] = entry
    return out


def population_of(geography: str) -> tuple[str, int, int] | None:
    """Population of the place a company names, or None when it is not one known country or region."""
    geo = (geography or "").strip().lower()
    if not geo:
        return None
    table = _populations()
    if geo in table:
        return table[geo]
    # "Rural Kenya", "Kenya (14 counties)": one known place named inside the text.
    hits = {entry for name, entry in table.items() if len(name) > 3 and re.search(rf"\b{re.escape(name)}\b", geo)}
    return next(iter(hits)) if len(hits) == 1 else None


def plausibility_flags(inputs: Any, geography: str = "") -> list[dict[str, Any]]:
    """Figures that cannot be right, or that the calculation had to cap.

    *inputs* is ``expected_impact.OutcomeInputs``. Each flag names the figure,
    the limit it breaks and the sentence it came from. ``doubt`` flags widen
    the range of the figure they concern; ``note`` flags only inform.
    """
    from impact_vision.impact.expected_impact import params

    cfg = params().get("plausibility") or {}
    flags: list[dict[str, Any]] = []
    reach, depth, tonnes = inputs.reach, inputs.depth, inputs.tco2e_per_year
    place = population_of(geography)
    if reach is not None and place is not None:
        name, people, year = place
        if reach.value > people * float(cfg.get("max_reach_share_of_population", 1.0)):
            flags.append({
                "kind": "reach_exceeds_population", "severity": "doubt", "figure": "reach",
                "value": reach.value, "limit": people, "place": name, "year": year, "sentence": reach.text,
                "action": f"Check the reach figure: {reach.value:,.0f} {reach.noun} is more than the population of "
                          f"{name} ({people:,.0f}).",
            })
    if depth is not None and (depth.raw_value or 0) > 1.0:
        flags.append({
            "kind": "depth_capped", "severity": "note", "figure": "depth", "value": depth.raw_value, "limit": 1.0,
            "sentence": depth.text,
            "action": f"Say what the {depth.raw_value:.0%} change is a percentage of; the calculation counts it as 100%.",
        })
    cap = cfg.get("max_tco2e_per_usd_1m")
    if tonnes is not None and inputs.ask_usd and cap:
        per_million = tonnes.value / (inputs.ask_usd / 1_000_000)
        if per_million > float(cap):
            flags.append({
                "kind": "tonnes_per_usd", "severity": "doubt", "figure": "tonnes", "value": per_million,
                "limit": float(cap), "sentence": tonnes.text,
                "action": f"Check the emissions figure: {tonnes.value:,.0f} tCO2e against a US${inputs.ask_usd:,.0f} "
                          f"raise is {per_million:,.0f} tonnes per US$1m.",
            })
    return flags


def plausibility_plan_items(flags: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Evidence-plan entry for the first figure in doubt."""
    return [{"action": f["action"],
             "why": "A figure that cannot be right makes every number built on it unreliable.",
             "kind": "plausibility"} for f in flags if f["severity"] == "doubt"][:1]


__all__ = ["find_conflicts", "plan_items", "plausibility_flags", "plausibility_plan_items", "population_of"]
