"""Methodology 2.0 — expected impact with ranges (roadmap v8 Wave 1).

v1 scores describe disclosure. This module answers the IC questions:

* **How much change?**  ``reach × depth × duration × (1 − deadweight) ×
  attribution × probability of success`` (Impact Multiple of Money
  structure), in natural units: depth-weighted years of the counted
  stakeholder (not always an individual), tCO2e for climate.
* **How sure are we?**  Every factor is a lognormal whose spread follows the
  NESTA evidence level of the claim it came from; a seeded Monte Carlo gives
  P10 / P50 / P90. Evidence quality (0–100) is reported beside impact and
  never multiplied into it.
* **What would change our mind?**  The factors that carry most of the
  uncertainty, each with the action that narrows it and by how much.
* **Gate 2.0.**  Ready / Evidence plan required / Fails thesis — failing only
  on something *found* (greenwashing finding, exclusion), never on something
  missing.

All parameters live in ``data/methodology/v2.yaml``.
"""
from __future__ import annotations

import hashlib
import math
import re
from dataclasses import asdict, dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable

import yaml

from impact_vision.impact._paths import data_path
from impact_vision.impact.quantity_roles import (
    change_direction,
    is_avoided_tonnage,
    is_denied,
    is_forward_looking,
    is_need_or_market,
    is_own_workforce,
    later_count,
    split_result_from_plan,
    year_of,
)

V2_FILE = ("methodology", "v2.yaml")


@lru_cache(maxsize=2)
def _load(path: str) -> tuple[dict[str, Any], str]:
    raw = Path(path).read_bytes()
    return yaml.safe_load(raw.decode("utf-8")) or {}, hashlib.sha256(raw).hexdigest()[:12]


def methodology_mode() -> str:
    """"2" (expected impact drives the verdict) unless IMPACT_VISION_METHODOLOGY_VERSION=1."""
    import os

    return "1" if os.environ.get("IMPACT_VISION_METHODOLOGY_VERSION", "").strip().startswith("1") else "2"


def headline(block: dict[str, Any] | None) -> dict[str, Any] | None:
    """The one number for tiles and summaries: people impact first, else climate."""
    outcomes = (block or {}).get("outcomes") or []
    if not outcomes:
        return None
    o = outcomes[0]
    return {k: o[k] for k in ("kind", "unit", "stakeholder", "p10", "p50", "p90", "uncertainty")}


def params() -> dict[str, Any]:
    return _load(str(data_path(*V2_FILE)))[0]


def stamp() -> dict[str, str]:
    cfg, digest = _load(str(data_path(*V2_FILE)))
    return {"methodology_version": str(cfg.get("version", "2")), "config_hash": digest,
            "status": str(cfg.get("status", ""))}


# --------------------------------------------------------------------------- parsing

# Left boundary so a year or a decimal does not bleed in ("2023 120 students" is 120, not 2,023,120);
# a regular, non-breaking or thin space separates thousands only in the "d ddd" shape.
_SP = "[ \u00a0\u2009\u202f]"
_NUM = (r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{1,3}(?:" + _SP + r"\d{3})+(?!\d)"
        r"|\d+(?:\.\d+)?)\s*(k|thousand|million|mn|m)?")
_PEOPLE = (
    "households", "household", "people", "persons", "individuals", "patients", "students", "learners",
    "pupils", "children", "farmers", "smallholders", "customers", "clients", "borrowers", "homes",
    "tenants", "residents", "beneficiaries", "women", "girls", "members", "users", "families",
    "businesses", "smes", "entrepreneurs", "elderly", "older people", "seniors", "villagers",
)
_PEOPLE_RE = re.compile(
    _NUM + r"\s+(?:[a-z][\w-]*\s+){0,3}?(" + "|".join(re.escape(p) for p in _PEOPLE) + r")\b", re.I)
# Chinese: "3,200 名長者" / "3200名长者" / "一萬二千名長者"
_ZH_DIGITS = "〇零一二兩两三四五六七八九十百千萬万億亿"
_PEOPLE_ZH = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|[" + _ZH_DIGITS + r"]+)\s*(萬|万|億|亿)?\s*(?:多|余|餘)?\s*[名位個个戶户]\s*(長者|长者|學生|学生|病人|患者|農民|农民|居民|用戶|用户|婦女|妇女|兒童|儿童|養殖戶|养殖户|漁民|渔民|農戶|农户|漁戶|渔户)")
# "2,700 户" / "1300多戶": a household count with no noun after the measure word.
_HOUSEHOLDS_ZH = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|[" + _ZH_DIGITS + r"]+)\s*(萬|万|億|亿)?\s*(?:多|余|餘)?\s*([戶户])(?![口籍外])(?!\s*(?:養殖戶|养殖户|農戶|农户|漁戶|渔户))")
_CHANGE_WORDS = (r"higher|lower|more|less|fewer|increase[sd]?|reduction|reduced|reducing|decrease[sd]?|cut|"
                 r"improve(?:d|ment)?|gain(?:ed)?|uplift|ris(?:e|en)|rose|grew|growth|drop(?:ped)?|fell|"
                 r"fall(?:en)?|declin(?:e|ed)|lowered|sav(?:ed|ings)|down|up|better|faster")
_DEPTH_RE = [
    re.compile(r"(\d+(?:\.\d+)?)\s*%\s*(?:" + _CHANGE_WORDS + r")\b", re.I),
    re.compile(r"\b(?:" + _CHANGE_WORDS + r")\b[^.%]{0,60}?\bby\s+(\d+(?:\.\d+)?)\s*%", re.I),
    re.compile(r"\b(?:" + _CHANGE_WORDS + r")\s+(?:about\s+|around\s+|nearly\s+)?(\d+(?:\.\d+)?)\s*%", re.I),
    re.compile(r"(\d+(?:\.\d+)?)\s*%\s*(?:比|較|较)?[^。]{0,12}(?:低|高|減少|减少|下降|提升|改善)"),
    re.compile(r"(?:低|高|減少|减少|下降|提升|改善)\s*(\d+(?:\.\d+)?)\s*%"),
]
_EFFECT_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:standard deviations?|sd)\b", re.I)
_CO2_RE = re.compile(_NUM + r"\s*(?:t|tonnes|tons|metric tons)\b\s*(?:of\s+)?(?:co2e?|co₂e?|carbon)", re.I)
_CO2_UNIT_RE = re.compile(_NUM + r"\s*(?:tco2e?|tco₂e?)\b", re.I)
# "1.2 万吨二氧化碳当量" / "3,000 噸 CO2e"
_CO2_ZH = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(萬|万|億|亿)?\s*(?:公噸|公吨|噸|吨)\s*(?:的)?\s*"
                     r"(?:二氧化碳當量|二氧化碳当量|二氧化碳|CO2e?|CO₂e?)", re.I)
# A purpose clause is a goal, not a result: "USD 10m to reach 1 million students".
_GOAL_BEFORE = re.compile(
    r"\b(?:to|will|would|could|can|aims?\s+to|plans?\s+to|in\s+order\s+to)\s+"
    r"(?:reach|serve|connect|enrol+|train|cover|support|benefit|onboard|help|impact|scale\s+to|grow\s+to|"
    r"expand\s+to)\s+(?:(?:up\s+to|over|more\s+than|another|an\s+additional|at\s+least|a\s+further)\s+)?$",
    re.I)
# A running total is not an annual rate: "avoided 20,000 tCO2e since launch".
_CUMULATIVE = re.compile(
    r"\b(?:since\s+(?:launch|inception|20\d\d|we\s+started|founding)|cumulative(?:ly)?|to[\s-]date|so\s+far|"
    r"life-?time|life-?span|(?:its|their|the|project|asset|useful)\s+(?:\d+[- ]year\s+)?life|\d+[- ]year\s+life|"
    r"over\s+(?:a\s+|the\s+|its\s+)?\d+\s+years|in\s+total\s+since|over\s+(?:the\s+)?(?:past|last)\s+(?:\d+|two|three|four|five|six|ten)\s+years)\b"
    r"|累計|累计|至今|自成立以來|自成立以来", re.I)
# Prefixed dollar signs first (R$, S$, A$ are not US dollars); a bare "$" must not follow a letter.
_CURRENCY = (
    r"(usd|us\$|hkd|hk\$|r\$|brl|s\$|sgd|a\$|aud|c\$|cad|nz\$|nzd|(?<![a-z])\$|eur|€|gbp|£|myr|rm|kes|inr|₹|cop|"
    r"php|idr|cny|rmb|jpy|mxn|zar|ngn|ghs|thb|vnd|bdt|pkr|chf)\s*")
_ASK_RE = re.compile(_CURRENCY + r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(m|mn|million|k|bn|billion)?\b", re.I)
_MONEY_BEFORE = re.compile(r"(?<![a-z])" + _CURRENCY + r"$|[¥₦₱₫]\s*$", re.I)
_CURRENCY_ALIASES = {"US$": "USD", "HK$": "HKD", "R$": "BRL", "S$": "SGD", "A$": "AUD", "C$": "CAD", "NZ$": "NZD",
                     "$": "USD", "€": "EUR", "£": "GBP", "RM": "MYR", "₹": "INR", "RMB": "CNY"}


_ZH_VALUE = {"〇": 0, "零": 0, "一": 1, "二": 2, "兩": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7,
             "八": 8, "九": 9}
_ZH_UNIT = {"十": 10, "百": 100, "千": 1000}
_ZH_BIG = {"萬": 10_000, "万": 10_000, "億": 100_000_000, "亿": 100_000_000}
# Contexts where a count is accounts or traffic, not people served.
_NOT_SERVED = re.compile(r"\b(?:registered|sign[- ]?ups?|signed\s+up|downloads?|downloaded|visits?|visitors|"
                         r"page\s*views|impressions|followers|waitlist(?:ed)?)\b", re.I)

# The stakeholder can be the source of a count, not its unit ("complaints
# from clients"). Match the role of this quantity, not an entire sentence:
# a neighbouring served population is still eligible.
_EVENT = (r"complaints?|grievances?|tickets?|incidents?|accidents?|injur(?:y|ies)|concerns?|"
          r"fatalit(?:y|ies)|deaths?|disputes?|defaults?|evictions?|refunds?|claims?|feedback")
_OBJECT = (rf"{_EVENT}|accounts?|visits?|applications?|transactions?|orders?|loans?|"
           r"payments?|sessions?|calls?|requests?|cases?|surveys?|downloads?|subscriptions?")
_BRIDGE = re.compile(
    rf"\b(?:{_OBJECT}|from|by|for|among(?:st)?|to|per|against|across|with|involving|"
    r"affecting|about|between|within|towards?|dollars?|euros?|tonnes?|kg|kwh|years?|months?)\b", re.I)
_EVENT_BEFORE = re.compile(
    rf"\b(?:(?:{_EVENT})\s*(?:[:–—-]\s*)?(?:(?:were|was|reported|filed|made|received|submitted|"
    r"affecting|affected|involving|involved|from|by|among|to|of|against|for|in|with)\s+){0,4}|"
    r"(?:injured|killed|harmed|displaced|evicted|excluded|denied)\s+)$", re.I)
_EVENT_AFTER = re.compile(
    rf"^\s*(?:(?:who|have|had|been|were|are|was|filed|lodged|raised|made|reported|submitted|"
    rf"opened|sent|experienced|suffered|sustained|with|a|an|serious|formal|workplace|support|occupational)\s+){{0,5}}"
    rf"(?:{_OBJECT}|complained|died|injured|killed|hurt|harmed|evicted|displaced|defaulted)\b"
    r"|^\s*(?:投訴|投诉|受傷|受伤|死亡|身亡)", re.I)


_DATE_OR_ID_PREFIX = re.compile(
    r"[a-z_]$|\b(?:OI|PI|OD|PD|PDIV|FP|ISO|GRI|IRIS\+?)[- :#]+$|"
    r"\b(?:\d{1,2}|(?:19|20)\d{2})[-/]\d{1,2}[-/]$|\b(?:19|20)\d{2}[-/]$", re.I)
_YEAR_PREFIX = re.compile(
    r"\b(?:in|during|as of|since|until|through|dated|fy|cy|q[1-4]|h[12]|(?:fiscal|calendar) year|"
    r"year end(?:ing|ed)?|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s+\d{1,2},?)?)\s*$", re.I)
_DOCUMENT_SUFFIX = re.compile(
    r"^\s+(?:(?:annual|occupational|health|and|safety|training|engagement|satisfaction|feedback|"
    r"compliance|impact|work|welfare|protection|performance|monitoring|registration)\s+){0,4}"
    r"(?:returns?|reports?|statements?|surveys?|reviews?|records?|registers?|logs?|polic(?:y|ies)|"
    r"permits?|licen[cs]es?|audits?|handbooks?|forms?|ledgers?|statistics|data|rosters?|census|"
    r"counts?|headcount|totals?|turnover|files?|certificates?)\b", re.I)


def _label_number(text: str, start: int, raw: str, end: int) -> bool:
    """Reject identifiers, date tails and year-qualified labels, not every year-shaped count."""
    before = text[max(0, start - 65):start]
    if _DATE_OR_ID_PREFIX.search(before):
        return True  # FY2025, PI4060, 2025-06-12, 31/12/2025
    if not re.fullmatch(r"(?:19|20)\d{2}", raw):
        return False  # "2,025 clients report ..." is explicitly a quantity.
    if _YEAR_PREFIX.search(before):
        return True
    after = text[end:end + 100]
    if re.match(r"^\s+report\s+(?:that\b|\d|better\b|higher\b|lower\b|improved\b)", after, re.I):
        return False  # clients report a result; "report" is a verb
    return bool(_DOCUMENT_SUFFIX.search(after))


def _people_counts(text: str) -> list[re.Match[str]]:
    return [m for m in _PEOPLE_RE.finditer(text) if not _label_number(text, m.start(), m.group(1), m.end())] + list(
        _PEOPLE_ZH.finditer(text)) + list(_HOUSEHOLDS_ZH.finditer(text))


def _non_reach(text: str, start: int, number_end: int, noun_start: int, end: int) -> bool:
    """Shared count-role guard for modeled reach and client metric mappings."""
    before, after = text[max(0, start - 96):start], text[end:end + 96]
    bridge = text[number_end:noun_start].strip()
    if (_MONEY_BEFORE.search(before) or _BRIDGE.search(bridge) or _NOT_SERVED.search(bridge)
            or re.search(r"\b(?:potential|prospective|intended|expected|planned|projected)\b", bridge, re.I)):
        return True
    if _EVENT_BEFORE.search(before) or _EVENT_AFTER.search(after):
        return True
    # A clinic may genuinely treat injured people. An injury tally alone is not reach.
    return bool(re.search(r"\b(?:injured|deceased|killed|displaced|evicted)\b", bridge, re.I)
                and not re.search(r"\b(?:treated|served|supported|helped|reached)\s*$", before, re.I))


def _zh_number(raw: str) -> float:
    """三千 → 3000, 一百二十 → 120, 十五 → 15, 一萬二千 → 12000, 一萬零五百 → 10500."""
    grand, total, digit = 0, 0, 0
    for ch in raw:
        if ch in _ZH_BIG:
            section = total + digit
            grand += (section or 1) * _ZH_BIG[ch]
            total, digit = 0, 0
        elif ch in _ZH_UNIT:
            total += (digit or 1) * _ZH_UNIT[ch]
            digit = 0
        elif ch in _ZH_VALUE:
            digit = digit * 10 + _ZH_VALUE[ch]
    return float(grand + total + digit)


def _number(raw: str, scale: str | None) -> float:
    if raw and raw[0] in _ZH_DIGITS:
        value = _zh_number(raw)
    else:
        value = float(re.sub(r"[, \u00a0\u2009\u202f]", "", raw))
    scale = (scale or "").lower()
    if scale in {"萬", "万"}:
        value *= 10_000
    elif scale in {"億", "亿"}:
        value *= 100_000_000
    if scale in {"k", "thousand"}:
        value *= 1_000
    elif scale in {"m", "mn", "million"}:
        value *= 1_000_000
    return value


@dataclass
class Figure:
    """One quantity read from one claim, with where it came from."""

    value: float
    text: str
    level: int = 1
    verified: bool = False
    noun: str = ""
    cumulative: bool = False   # a running total ("since launch"), not a yearly rate
    raw_value: float | None = None   # the figure as stated, when the calculation capped it
    effect_size: float | None = None  # standard deviations as stated ("0.21 SD"); value is the converted depth
    doubt: bool = False        # failed a plausibility check: its range is widened
    unclear: bool = False      # a change whose direction (better or worse) the sentence does not settle
    year: int | None = None    # the period the sentence ties the figure to
    context: bool = False      # under a "comparable / benchmark evidence" heading: someone else's figure


@dataclass
class OutcomeInputs:
    reach: Figure | None = None
    depth: Figure | None = None
    tco2e_per_year: Figure | None = None
    ask_usd: float | None = None
    ask_text: str = ""
    targets: list[str] = field(default_factory=list)
    sector: str = ""
    other_reach: list[Figure] = field(default_factory=list)  # largest figure for each other noun
    depth_basis: str = "assumed_missing"
    unlinked_outliers: list[Figure] = field(default_factory=list)
    adverse: list[Figure] = field(default_factory=list)  # stakeholder outcomes that got worse
    excluded_reach: list[Figure] = field(default_factory=list)
    # 2.4.0: figures and targets that are not the company's own, kept visible with the reason.
    context_reach: list[Figure] = field(default_factory=list)
    targets_set_aside: list[dict[str, str]] = field(default_factory=list)
    # Animals (opt-in separate track): results, the company's own commitments, others' figures.
    animals: list[Figure] = field(default_factory=list)
    animal_commitments: list[Figure] = field(default_factory=list)
    animal_context: list[Figure] = field(default_factory=list)


def _claim_fields(claim: Any) -> tuple[str, int, bool, str]:
    if isinstance(claim, dict):
        text, level = str(claim.get("text", "")), int(claim.get("evidence_strength") or 1)
        entities, category = claim.get("entities") or {}, str(claim.get("category", ""))
    else:
        text, level = claim.text, int(getattr(claim, "evidence_strength", 1) or 1)
        entities, category = getattr(claim, "entities", {}) or {}, getattr(claim, "category", "")
    signals = set(entities.get("evidence", []) or [])
    verified = bool(signals & {"third_party_verified", "audited", "certified"})
    if "controlled_evaluation" in signals:
        level = max(level, 3)
    elif "baseline_comparison" in signals:
        level = max(level, 2)
    return text, max(1, min(5, level)), verified, category


def _sentence_level(sentence: str) -> tuple[int, bool]:
    """Evidence level and verification of a raw sentence (for text not in claims)."""
    from impact_vision.impact.extractors.regex_extractor import evidence_signals

    signals = set(evidence_signals(sentence) or [])
    level = 3 if "controlled_evaluation" in signals else 2 if signals & {"baseline_comparison"} else 1
    return level, bool(signals & {"third_party_verified", "audited", "certified"})


_OTHER_METRIC = re.compile(
    rf"\b(?:{_EVENT}|revenue|profit|turnover|valuation|ebitda|sales|share price|tco2e?|emissions?|"
    r"water withdrawal|per kg)\b|營收|营收|利潤|利润|排放", re.I)
_COHORT = re.compile(r"\b(?:" + "|".join(_PEOPLE) + r")\b|長者|长者|學生|学生|病人|農民|农民|居民|用戶|用户|婦女|妇女|兒童|儿童", re.I)
_REFER_BACK = re.compile(r"\b(?:participants?|their|these|those|this cohort)\b|參加者|参加者|參與者|参与者|他們|他们", re.I)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
_STUDY_OUTCOMES = {
    "farmer": r"\b(?:yields?|harvests?|crop income)\b",
    "student": r"\b(?:test scores?|maths?|literacy|learning|reading|attendance|exam scores?)\b",
    "household": r"\b(?:household|energy (?:costs?|spend|bills?)|electricity (?:costs?|bills?))\b",
}
_COHORT_NAMES = {"smallholder": "farmer", "learner": "student", "pupil": "student", "home": "household"}


def _link_depth(inp: OutcomeInputs, candidates: list[Figure], document: str, files: dict[str, str]) -> None:
    """Prefer the reach claim, never a document-wide maximum. Allow an adjacent
    cohort reference or a single compatible controlled study in a one-cohort
    document. These are textual links for review, not proof of identical groups.
    """
    if not candidates:
        return
    reach = inp.reach
    if not reach:
        inp.depth, inp.depth_basis = candidates[0], "standalone"
        return
    inp.depth_basis = "assumed_unlinked"
    noun = reach.noun.rstrip("s")
    noun = _COHORT_NAMES.get(noun, noun)
    reach_text = reach.text.strip().lower()
    start = document.find(reach_text)
    for candidate in sorted(candidates, key=lambda c: c.text != reach.text):
        text = candidate.text.strip().lower()
        if _OTHER_METRIC.search(text) or files.get(candidate.text, "") != files.get(reach.text, ""):
            continue
        counts = _people_counts(text)
        groups = {m.group().rstrip("s") for m in _COHORT.finditer(text)}
        groups = {_COHORT_NAMES.get(group, group) for group in groups}
        if text == reach_text:
            if len(counts) == 1 and groups == {noun}:
                inp.depth, inp.depth_basis = candidate, "same_claim"
                return
            continue
        # A second reach count is a different population until reconciled.
        if counts or start < 0:
            continue
        end = start + len(reach_text)
        pos = document.find(text, end)
        if pos < 0:
            continue
        years, other_years = set(_YEAR.findall(reach_text)), set(_YEAR.findall(text))
        if years and other_years and not years.intersection(other_years):
            continue
        adjacent = not document[end:pos].strip(" \t\n\r.!?。-•*")
        # Household income is a welfare measure, not a count of households.
        # Keep this common adjacent proxy for estimates, but require review.
        if (adjacent and not inp.other_reach and len(candidates) == 1
                and noun in {"people", "person", "individual"} and groups == {"household"}
                and re.search(r"\bhousehold (?:income|expenditure|spending|savings)\b", text)):
            inp.depth, inp.depth_basis = candidate, "household_proxy"
            return
        if groups and groups != {noun}:
            continue
        topical = noun in _STUDY_OUTCOMES and re.search(_STUDY_OUTCOMES[noun], text)
        if adjacent and (groups or _REFER_BACK.search(text) or topical):
            inp.depth, inp.depth_basis = candidate, "adjacent_cohort"
            return
        if (not inp.other_reach and len(candidates) == 1 and (groups or topical)
                and _has_comparison(candidate)):
            inp.depth, inp.depth_basis = candidate, "cohort_study"
            return


# --- animals (2.4.0, opt-in separate track) -----------------------------------
_ANIMAL_NOUNS = (
    "laying hens", "bait fish", "feeder fish", "forage fish", "mandarin fish", "wild fish", "fingerlings", "fry",
    "fish", "shrimps", "shrimp", "prawns", "salmon", "carp", "tilapia", "hens", "chickens", "broilers", "birds",
    "ducks", "pigs", "sows", "piglets", "cattle", "cows", "calves", "animals", "insects",
)
_ANIMAL_NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
_ANIMAL_RE = re.compile(
    r"(?<![\d.,])" + _ANIMAL_NUM + r"\s*(?:(?:to|–|-)\s*" + _ANIMAL_NUM + r"\s*)?(k|thousand|million|mn|m|billion|bn)?"
    r"\s+(?:(?!(?:of|per|in|at|to|for|from|by|with|and|or|the|a|an|than|tonnes?|tons?|t|kg|g|mu|ha|hectares?|jin|"
    r"ponds?|percent|rmb|yuan|usd|us|eur|days?|years?|months?|hours?|minutes?)\b)[a-z][\w-]*\s+){0,3}?"
    r"(" + "|".join(re.escape(n) for n in _ANIMAL_NOUNS) + r")\b(?!\s*(?:per|/|feed|farm|farms|farming|farmers|"
    r"ponds?|meal|oil|prices?|output|production|tonnes?)\b)", re.I)
_ANIMAL_ZH = re.compile(
    r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(萬|万|億|亿)?\s*(?:多|余|餘)?\s*"
    r"(?:尾\s*(?:鳜鱼|鱖魚|饵料鱼|餌料魚|鱼苗|魚苗|鱼|魚)?|[只隻头頭]\s*(?:蛋鸡|蛋雞|鸡|雞|猪|豬|牛|鸭|鴨))")
# A modelled or industry-wide figure is not the company's measured result.
_ESTIMATE_WORDS = re.compile(r"\bestimat\w*|\bmodel(?:l)?ed\b|\bforecast\w*|\bprojected\b|\bpotential\b|"
                             r"\bcredible interval\b|\b80% CI\b|\breplicab\w*|【Estimate|估算|預計|预计|测算|測算", re.I)
# Industry- or country-wide totals ("China produced ~1 bn fish") describe the world, not the company.
_INDUSTRY_WORDS = re.compile(r"\b(?:national(?:ly)?|nationwide|china|industry|market|global(?:ly)?|worldwide|"
                             r"countrywide|total output|still live-fed)\b|全国|全國|行业|行業", re.I)
_SCALE_WORDS = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9}


def animal_track_enabled(flag: bool | None = None) -> bool:
    """Opt-in: the argument, else IMPACT_VISION_ANIMAL_TRACK, else methodology ``animal_outcomes.enabled``."""
    import os

    if flag is not None:
        return bool(flag)
    env = os.environ.get("IMPACT_VISION_ANIMAL_TRACK", "").strip().lower()
    if env:
        return env in {"1", "true", "yes", "on"}
    return bool((params().get("animal_outcomes") or {}).get("enabled", False))


# Animal work has its own verbs ("not yet improved welfare for", "never stunned any of the"),
# so the denial is read from the wording around the count, not from a list of verbs.
_ANIMAL_DENIED_BEFORE = re.compile(
    r"\b(?:not\s+yet|yet\s+to|unable\s+to|failed\s+to)\b[^.;!?]{0,60}$|"
    r"(?:\b(?:not|never)\b|n['’]t\b)[^.;!?]{0,40}\bany\s+of\s+(?:the|our|these)\s+$", re.I)
_ANIMAL_DENIED_AFTER = re.compile(r"^[^.;,!?]{0,20}\b(?:have|has|were|was|are|is)\s+(?:not\s+yet|yet\s+to|never)\b", re.I)


def _animals_denied(text: str, start: int, end: int) -> bool:
    return bool(is_denied(text, start) or _ANIMAL_DENIED_BEFORE.search(text[:start])
                or _ANIMAL_DENIED_AFTER.search(text[end:]))


def _animal_figures(text: str, level: int, verified: bool) -> list[Figure]:
    """Animal counts in *text*; a range ("0.4 to 10 billion") is read as its geometric mean."""
    out: list[Figure] = []
    if re.search(r"\bper\s+[\d,.]+\s*(?:k|m)?\s*(?:t|tonnes?|tons?|kg|mu|ha|hectares?)\b", text, re.I):
        return out  # a per-unit ratio sentence ("per 1,000 t converted: 0.4-10 bn bait fish")
    for m in _ANIMAL_RE.finditer(text):
        low_raw, high_raw, scale, noun = m.group(1), m.group(2), (m.group(3) or "").lower(), m.group(4).lower()
        factor = _SCALE_WORDS.get(scale, 1.0)
        low = float(low_raw.replace(",", "")) * factor
        value = low
        if high_raw:
            high = float(high_raw.replace(",", "")) * factor
            value = math.sqrt(max(low, 1e-9) * high) if high > low else low
        if value < 50:
            continue  # "3 fish per tank", a year, an index
        if re.search(r"\bper\b|/\s*(?:kg|t|tonne|fish)\b", text[m.end():m.end() + 30], re.I):
            continue  # a ratio ("bait fish avoided per 1,000 t"), not a count
        if _animals_denied(text, m.start(), m.end()):
            continue  # "have not yet helped any of the 10,000 chickens"
        out.append(Figure(value, text, level, verified, noun, raw_value=low if high_raw else None))
    for m in _ANIMAL_ZH.finditer(text):
        value = _number(m.group(1), m.group(2))
        if value >= 50 and not _animals_denied(text, m.start(), m.end()):
            noun = "fish" if "尾" in m.group(0) else "animals"
            out.append(Figure(value, text, level, verified, noun))
    return out


# --- whose target is it? (2.4.0) -------------------------------------------
_PAST_VERB = re.compile(
    r"\b(?:had|has\s+been|have\s+been|was|were|did|sold|reached|achieved|converted|completed|delivered|"
    r"served|grew|rose|fell|launched|reported\s+(?:that\s+)?\w+\s+had)\b", re.I)
_FUTURE_MARK = re.compile(
    r"\b(?:will|shall|targets?|targeting|aims?\s+to|plans?\s+to|intends?\s+to|goals?|commit(?:s|ted)?\s+to|"
    r"over\s+the\s+next|by\s+(?:the\s+end\s+of\s+)?(?:year|month|phase)\s+\d|by\s+(?:Y|FY|M)\d)", re.I)
_BY_YEAR = re.compile(r"\b(?:by|in|as\s+of|since)\s+(?:early\s+|mid[- ]?|late\s+|end[- ]of\s+)?((?:19|20)\d{2})\b", re.I)
_REPORTED_BY = re.compile(
    r"^(?P<subject>.{0,100}?)\b(?:reported|reports|announced|announces|said|says|stated|states|claimed|claims|"
    r"forecasts|projected|projects)\b(?:\s+that)?", re.I)
_LEADING_ACTOR = re.compile(
    r"^\s*(?P<subject>(?:[A-Z][\w&.'’-]*,?\s+){1,5}?)(?:will|plans?\s+to|aims?\s+to|targets?|expects?\s+to|"
    r"intends?\s+to)\b")
_OWN_SUBJECT = re.compile(
    r"\b(?:we|our|us|it|its|the\s+(?:company|programme|program|platform|fund|business|enterprise|project|team|"
    r"investee|start-?up|venture))\b", re.I)
_NOT_AN_ACTOR = {"by", "in", "over", "within", "the", "this", "our", "we", "it", "each", "a", "an", "at", "from",
                 "under", "with", "for", "to", "after", "before", "during", "year", "phase", "if", "once", "when"}


def _not_own_target(text: str, *, comparable: bool, company_name: str = "") -> str:
    """Why *text* is not the company's own forward target ("" when it is)."""
    cfg = params().get("stated_targets") or {}
    cmp_cfg = params().get("comparable_evidence") or {}
    if comparable and cmp_cfg.get("exclude_from_targets", True):
        return "comparable evidence"
    if cfg.get("exclude_past_facts", True) and not _FUTURE_MARK.search(text):
        import datetime

        this_year = datetime.date.today().year
        if _PAST_VERB.search(text) or any(int(y) < this_year for y in _BY_YEAR.findall(text)):
            return "past fact"
    if cfg.get("exclude_third_party", True):
        name = (company_name or "").strip().lower()
        for pattern in (_REPORTED_BY, _LEADING_ACTOR):
            m = pattern.search(text)
            if not m:
                continue
            subject = m.group("subject").strip(" ,:;-–—*|")
            first = subject.split()[0].lower().strip(",") if subject.split() else ""
            if not subject or first in _NOT_AN_ACTOR or _OWN_SUBJECT.search(subject):
                continue
            if name and name in subject.lower():
                continue
            return "third party"
    return ""


def states_improvement(text: str) -> bool:
    """Does the sentence report a change for the better, or tonnes avoided?"""
    for pattern in _DEPTH_RE:
        m = pattern.search(text)
        if m:
            return bool(change_direction(text, m.start(), m.end()) == "better")
    if _EFFECT_SIZE_RE.search(text):
        return True
    return any(is_avoided_tonnage(text, m.start(), m.end())
               for pattern in (_CO2_RE, _CO2_UNIT_RE, _CO2_ZH) for m in pattern.finditer(text))


def read_outcomes(claims: Iterable[Any], scoring_text: str = "", *, sector: str = "",
                  full_text: str = "", company_name: str = "") -> OutcomeInputs:
    """Pick the company's headline reach, depth of change and tCO2e from its claims.

    Only sentences that survive problem/market filtering count (so "25 million
    people in Kenya lack power" is context, not reach); targets are kept apart
    as ex-ante commitments. ``full_text`` is the whole document: the funding
    ask sits in the "ask / funding" section that ``scoring_text`` leaves out.
    """
    out = OutcomeInputs(sector=sector)
    scoring_lower = (scoring_text or "").lower()
    seen: set[str] = set()
    rows: list[tuple[str, int, bool, str]] = []
    files: dict[str, str] = {}
    for claim in claims:
        text, level, verified, category = _claim_fields(claim)
        key = text.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        if scoring_lower and key[:60] not in scoring_lower:
            continue  # problem statement / market context
        source = claim.get("source_file", "") if isinstance(claim, dict) else getattr(claim, "source_file", "")
        parts = split_result_from_plan(text)
        for part in parts:
            files[part] = source
            rows.append((part, level, verified, category if len(parts) == 1 else ""))
    # Sentences the regex extractor missed (bullets, Chinese) still count.
    for sentence in re.split(r"(?<=[.!?])\s+|(?<=[。！？])\s*|\n+", scoring_text or ""):
        sentence = sentence.strip(" -•*\t")
        key = sentence.lower()
        if len(sentence) < 12 or key in seen or any(key[:40] in r[0].lower() for r in rows):
            continue
        seen.add(key)
        level, verified = _sentence_level(sentence)
        rows.extend((part, level, verified, "") for part in split_result_from_plan(sentence))

    from impact_vision.impact.text_sections import SectionLocator

    locator = SectionLocator(full_text or scoring_text)
    exclude_context_reach = bool((params().get("comparable_evidence") or {}).get("exclude_from_reach", True))

    def add_target(sentence: str, comparable: bool) -> None:
        reason = _not_own_target(sentence, comparable=comparable, company_name=company_name)
        if reason:
            if all(t["text"] != sentence for t in out.targets_set_aside):
                out.targets_set_aside.append({"text": sentence, "reason": reason})
        elif sentence not in out.targets:
            out.targets.append(sentence)

    by_noun: dict[str, Figure] = {}
    depths: list[Figure] = []
    for text, level, verified, category in rows:
        comparable = locator.is_comparable(text)
        is_target = category in {"commitment", "intent"} or is_forward_looking(text)
        animal_figs = _animal_figures(text, level, verified)
        if animal_figs and (comparable or locator.in_context_role(text) or _ESTIMATE_WORDS.search(text)
                            or _INDUSTRY_WORDS.search(text)):
            out.animal_context.extend(animal_figs)
        elif is_target:
            if not _not_own_target(text, comparable=False, company_name=company_name):
                out.animal_commitments.extend(animal_figs)
        else:
            out.animals.extend(animal_figs)
        if is_target:
            add_target(text, comparable)
            continue
        for match in _people_counts(text):
            groups = match.groups()
            if match.re is _PEOPLE_RE and (groups[1] or "") == "m":
                between = text[match.end(2):match.start(3)].strip().lower()
                if between in {"of", "from", "to", "within", "near", "around", "away from"}:
                    continue  # "500 m of households" is metres, not 500 million
            value = _number(groups[0], groups[1] if len(groups) > 2 else None)
            noun = groups[-1].lower()
            if _GOAL_BEFORE.search(text[:match.start()]):
                add_target(text, comparable)  # what the money is meant to achieve, not what was achieved
                continue
            if _non_reach(text, match.start(), match.end(2) if groups[1] else match.end(1),
                          match.start(3), match.end()):
                if len(out.excluded_reach) < 10 and not any(f.text == text for f in out.excluded_reach):
                    out.excluded_reach.append(Figure(value, text, level, verified, noun))
                continue
            if value < 5 or is_own_workforce(text, match.start(), match.end()):
                continue  # "180 staff, including 85 women" is headcount, not people served
            if _NOT_SERVED.search(text[match.end():match.end() + 24]) or _NOT_SERVED.search(
                    text[max(0, match.start() - 24):match.start()]):
                continue  # accounts and traffic are not people served
            if is_denied(text, match.start()) or is_need_or_market(text, match.start(), match.end()):
                continue  # "have not yet treated any of the 50,000", "40 million people lack power"
            year = year_of(text, match.start(), match.end())
            later = later_count(text, match.end())
            if later:  # "8,000 farmers in 2023 and 5,000 in 2024": the latest year is the current reach
                value, year = _number(later[0], later[1]), later[2]
            if comparable:
                # Someone else's result (a comparable programme): context, not this company's reach.
                out.context_reach.append(Figure(value, text, level, verified, noun, context=True))
                if exclude_context_reach:
                    continue
            held = by_noun.get(noun)
            same_series = held is not None and held.text == text and year and held.year and year != held.year
            if held is None or (year > held.year if same_series and year and held.year else value > held.value):
                by_noun[noun] = Figure(value, text, level, verified, noun, context=comparable, year=year)
        depth_val = None
        direction = "unclear"
        for pattern in _DEPTH_RE:
            m = pattern.search(text)
            if m:
                depth_val = float(m.group(1)) / 100.0
                direction = change_direction(text, m.start(), m.end())
                break
        if depth_val is not None and direction == "worse":
            # A harm is never a benefit. Keep it when it is about the people served
            # or comes from an evaluation; a company cost going up is not one.
            if not comparable and not _OTHER_METRIC.search(text) and (
                    _COHORT.search(text) or _REFER_BACK.search(text) or level >= 3):
                out.adverse.append(Figure(depth_val, text, level, verified))
            depth_val = None
        effect = None
        if depth_val is None:
            m = _EFFECT_SIZE_RE.search(text)
            if m:
                # Standard deviations are not a percentage: one documented conversion, labelled as such.
                conv = params().get("effect_size_to_depth") or {}
                effect = float(m.group(1))
                depth_val = min(effect * float(conv.get("per_sd", 0.4)), float(conv.get("cap", 0.5)))
        if depth_val is not None and 0 < depth_val <= 5:
            stated, depth_val = depth_val, min(depth_val, 1.0)
            depths.append(Figure(depth_val, text, level, verified, raw_value=stated, effect_size=effect,
                                 context=comparable, unclear=direction == "unclear" and effect is None))
        for pattern in (_CO2_RE, _CO2_UNIT_RE, _CO2_ZH):
            for m in pattern.finditer(text):
                if _label_number(text, m.start(), m.group(1), m.end()):
                    continue
                if not is_avoided_tonnage(text, m.start(), m.end()) or re.search(
                        r"\bper\s+(?:kg|unit|item)", text, re.I):
                    continue
                value = _number(m.group(1), m.group(2))
                if comparable and exclude_context_reach:
                    continue  # another organisation's tonnes
                if out.tco2e_per_year is None or value > out.tco2e_per_year.value:
                    out.tco2e_per_year = Figure(value, text, level, verified, "tCO2e",
                                                cumulative=bool(_CUMULATIVE.search(text)))
    if by_noun:
        # Headline reach by stakeholder, not by size: beneficiary nouns before generic ones.
        generic = {str(n).lower() for n in (params().get("reach_noun_priority") or {}).get("generic", [])}
        ordered = sorted(by_noun.values(), key=lambda f: (f.noun in generic, -f.value))
        out.reach, out.other_reach = ordered[0], ordered[1:]
    _link_depth(out, depths, scoring_lower, files)
    out.unlinked_outliers = [
        d for d in depths if (d.raw_value or 0) > 1 and (out.reach is None or d is not out.depth)
    ]
    # The company's own targets first: sentences under a "Targets" / "Goals" heading.
    out.targets.sort(key=lambda t: not locator.in_targets(t))
    out.ask_usd, out.ask_text = _ask(full_text or scoring_text)
    return out


def _fx_to_usd(currency: str) -> float | None:
    """USD per unit of *currency*: the methodology table first, then the offline FX snapshot."""
    rate = (params().get("fx_to_usd") or {}).get(currency)
    if rate is not None:
        return float(rate)
    from impact_vision.impact.fx import StaticFXRateProvider

    snapshot = StaticFXRateProvider().rate(from_ccy=currency, to_ccy="USD")
    return float(snapshot) if snapshot else None


_ASK_ZH = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(萬|万|億|亿)\s*(港元|港幣|港币|美元|美金|人民幣|人民币|元)")
_ZH_CURRENCY = {"港元": "HKD", "港幣": "HKD", "港币": "HKD", "美元": "USD", "美金": "USD", "人民幣": "CNY", "人民币": "CNY",
                "元": "CNY"}
_ASKING = re.compile(r"\b(?:rais(?:e|ing)|seek(?:s|ing)?|ask(?:ing)?(?:\s+(?:is|for|of))?|looking\s+for|requesting|need(?:s|ing)?)\b"
                     r"|融資|融资|募集|集資|集资", re.I)
_NOT_ASK_BEFORE = re.compile(
    r"\b(?:valuations?|valued|pre-money|post-money|cap|revenues?|arr|sales|turnover|market|raised|closed|secured|completed|"
    r"received|invested|previous(?:ly)?|prior|earlier|to\s+date)\b[^.;,]{0,40}$|估值|已完成|已融", re.I)
_NOT_ASK_AFTER = re.compile(r"^\s*(?:pre-money|post-money|valuation|cap\b|in\s+revenue|revenue|arr\b|market|was\s+raised|raised)", re.I)


def _ask(text: str) -> tuple[float | None, str]:
    """The funding ask in USD ("HKD 25m Series A") using the illustrative FX table.

    The amount next to "raising" wins over other amounts on the line; a
    valuation, revenue or a round already closed is never the ask.
    """
    fallback: tuple[float, str] | None = None
    for line in re.split(r"\n+", text or ""):
        if not re.search(r"\b(raise|raising|ask|series|seed|round|funding|investment|seeking)\b|融資|融资|募集", line, re.I):
            continue
        found: list[tuple[int, int, str, float, str]] = []
        for m in _ASK_RE.finditer(line):
            scale = {"k": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9}.get((m.group(3) or "").lower(), 1)
            found.append((m.start(), m.end(), _CURRENCY_ALIASES.get(m.group(1).upper(), m.group(1).upper()),
                          float(m.group(2).replace(",", "")) * scale, m.group(0)))
        for m in _ASK_ZH.finditer(line):
            found.append((m.start(), m.end(), _ZH_CURRENCY[m.group(3)],
                          float(m.group(1).replace(",", "")) * (1e4 if m.group(2) in "萬万" else 1e8), m.group(0)))
        for start, end, currency, amount, label in sorted(found):
            before = re.split(r"[.;。；](?!\d)", line[:start])[-1]
            asking = None
            for asking in _ASKING.finditer(before):
                pass
            settled = _NOT_ASK_BEFORE.search(before)
            if _NOT_ASK_AFTER.search(line[end:]) or (settled and (asking is None or settled.start() > asking.start())):
                continue
            rate = _fx_to_usd(currency)
            if rate is None or amount * rate < 10_000:
                continue
            if asking:
                return amount * float(rate), label
            fallback = fallback or (amount * float(rate), label)
    return fallback or (None, "")


# --------------------------------------------------------------------------- simulation

@dataclass
class Factor:
    name: str
    median: float
    sigma: float
    why: str
    cap: float | None = None
    why_key: str = ""
    why_args: dict[str, Any] = field(default_factory=dict)


def _level_cfg(level: int) -> dict[str, Any]:
    levels: dict[int, dict[str, Any]] = params().get("evidence_levels") or {}
    return levels.get(level) or levels[1]


def _sigma(fig: Figure) -> float:
    sigma = float(_level_cfg(fig.level)["sigma"])
    if fig.verified:
        sigma *= float(params().get("verified_sigma_factor", 0.7))
    if fig.doubt:  # an implausible figure must not produce a narrow range
        sigma *= float((params().get("plausibility") or {}).get("sigma_multiplier", 1.5))
    return sigma


def _has_comparison(fig: Figure | None) -> bool:
    """Require an asserted evaluation on the change itself, not assurance on a count."""
    if fig is None or fig.level < int(params()["deadweight"]["netted_from_level"]):
        return False
    from impact_vision.impact.extractors.regex_extractor import evidence_signals

    return "controlled_evaluation" in evidence_signals(fig.text)


def _factors(inp: OutcomeInputs, primary: Figure, *, climate: bool, actual: bool = False) -> list[Factor]:
    p = params()
    who = "tCO2e" if climate else stakeholder_label(primary.noun)
    factors: list[Factor] = [Factor(
        "Reach" if not climate else "Tonnes per year", primary.value, _sigma(primary),
        f"{primary.value:,.0f} {who} reported (NESTA {primary.level}" + (", verified" if primary.verified else "") + ")",
        why_key="why_reported_verified" if primary.verified else "why_reported",
        why_args={"n": f"{primary.value:,.0f}", "who": who, "level": primary.level})]
    if primary.context:
        factors[0].why += " — from a comparable-evidence section, not this company's own result"
    if not climate and inp.other_reach:
        # C5b: the figures for other stakeholders stay visible on the basis line; they do not change the score.
        also = [{"n": f"{f.value:,.0f}", "who": stakeholder_label(f.noun)} for f in inp.other_reach[:3]]
        factors[0].why += "; also reported, not the headline: " + ", ".join(f"{a['n']} {a['who']}" for a in also)
        factors[0].why_args["also"] = also
    if not climate:
        if inp.depth is not None:
            factors.append(Factor("Depth of change", inp.depth.value, _sigma(inp.depth),
                                  (f"{inp.depth.value:.0%} change, converted from an effect size of "
                                   f"{inp.depth.effect_size:g} SD (NESTA {inp.depth.level})"
                                   if inp.depth.effect_size is not None else
                                   f"{inp.depth.value:.0%} change reported (NESTA {inp.depth.level})")
                                  + (" — from comparable evidence, not this company's result"
                                     if inp.depth.context else ""), cap=1.0,
                                  why_key="why_depth", why_args={"pct": f"{inp.depth.value:.0%}",
                                                                 "level": inp.depth.level}))
        else:
            du = p["depth_unknown"]
            factors.append(Factor("Depth of change", du["mean"], du["sigma"],
                                  ("Provisional: no change linked to this cohort; "
                                   f"{du['mean']:.0%} assumed, not measured."), cap=1.0,
                                  why_key="why_depth_assumed"))
    dur: dict[str, dict[str, float]] = p.get("duration_years") or {}
    d = dur.get(inp.sector) or dur["default"]
    if climate and primary.cumulative:
        factors.append(Factor("Duration (years)", 1.0, 0.0, "a running total, counted once (not multiplied by years)",
                              why_key="why_cumulative"))
    else:
        factors.append(Factor("Duration (years)", d["mean"], d["sigma"],
                              f"typical for {inp.sector or 'this sector'}",
                              why_key="why_duration", why_args={"sector": inp.sector or "-"}))
    change = primary if climate else inp.depth
    evidence_level = change.level if change is not None else 1
    if _has_comparison(change):
        factors.append(Factor("Without deadweight", 1.0, 0.0, "netted out by the comparison group", cap=1.0,
                              why_key="why_dw_netted"))
    else:
        # The historical rubric gives some assurances a level-3 signal. It
        # can tighten the measurement, not raise causal success probability.
        if change and change.verified:
            evidence_level = min(evidence_level, 2)
        dw = p["deadweight"]["default"]
        factors.append(Factor("Without deadweight", 1 - dw["mean"], dw["sigma"] * 0.5,
                              "no comparison group: ~30% would have happened anyway", cap=1.0,
                              why_key="why_dw_default"))
    at = p["attribution"]
    factors.append(Factor("Attribution", at["mean"], at["sigma"], "share credited to the enterprise", cap=1.0,
                          why_key="why_attribution"))
    if actual:
        factors.append(Factor("Probability of success", 1.0, 0.0,
                              "realised actuals for the period (no forward-looking execution discount)",
                              cap=1.0, why_key="why_p", why_args={"level": evidence_level}))
    else:
        factors.append(Factor("Probability of success", float(_level_cfg(evidence_level)["p_success"]), 0.0,
                              f"evidence level {evidence_level}", cap=1.0, why_key="why_p",
                              why_args={"level": evidence_level}))
    return factors


def _simulate(factors: list[Factor], seed_text: str) -> dict[str, Any]:
    """Seeded Monte Carlo over lognormal factors (standard library only: the
    core install has no numpy)."""
    import random
    import statistics

    cfg = params().get("monte_carlo") or {}
    # Seeded from the model inputs only: the same figures always give the same
    # range, and rewording the document (buzzwords) can't move it.
    key = seed_text.rsplit("|", 1)[-1] + "|" + "|".join(f"{f.name}:{f.median:.6g}:{f.sigma:.4g}" for f in factors)
    rng = random.Random(int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16))
    n = int(cfg.get("draws", 4000))
    total = [1.0] * n
    log_vars: dict[str, float] = {}
    for f in factors:
        if f.sigma > 0:
            draw = [f.median * math.exp(rng.gauss(0.0, f.sigma)) for _ in range(n)]
        else:
            draw = [f.median] * n
        if f.cap is not None:
            draw = [min(x, f.cap) for x in draw]
        total = [t * x for t, x in zip(total, draw)]
        logs = [math.log(max(x, 1e-12)) for x in draw]
        log_vars[f.name] = statistics.pvariance(logs) if f.sigma > 0 else 0.0
    ordered = sorted(total)

    def pct(q: float) -> float:
        # Linear interpolation between order statistics (same as numpy's default).
        pos = (len(ordered) - 1) * q / 100.0
        lo, hi = math.floor(pos), math.ceil(pos)
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo)

    pcts = [int(x) for x in cfg.get("percentiles", [10, 50, 90])]
    values = {f"p{q}": float(pct(q)) for q in pcts}
    var_total = sum(log_vars.values()) or 1.0
    drivers = sorted(((k, v / var_total) for k, v in log_vars.items() if v > 0), key=lambda kv: -kv[1])
    sigma_total = math.sqrt(sum(log_vars.values()))
    return {**values, "drivers": [{"factor": k, "share": round(s, 3)} for k, s in drivers],
            "spread": round(values["p90"] / values["p10"], 1) if values["p10"] > 0 else None,
            "sigma": round(sigma_total, 3)}


def _words(sigma: float) -> str:
    for band in params().get("uncertainty_words") or []:
        if sigma <= band["max"]:
            return str(band["label"])
    return "wide"


# --------------------------------------------------------------------------- assessment

def _largest_by_noun(figures: list[Figure]) -> list[Figure]:
    best: dict[str, Figure] = {}
    for f in figures:
        if f.noun not in best or f.value > best[f.noun].value:
            best[f.noun] = f
    return sorted(best.values(), key=lambda f: -f.value)


def animal_block(inp: OutcomeInputs, seed: str) -> dict[str, Any]:
    """The separate animal track: unweighted counts, results apart from commitments and context.

    Results get an attributable range (reach × (1 − deadweight) × attribution ×
    probability of success, per year). There is no depth factor: welfare depth
    is not modelled, so the figure is a count of animals, not of welfare change.
    """
    cfg = params().get("animal_outcomes") or {}
    p = params()
    limit = int(cfg.get("max_rows", 3))
    results = []
    for fig in _largest_by_noun(inp.animals)[:limit]:
        factors = [Factor("Reach", fig.value, _sigma(fig), f"{fig.value:,.0f} {fig.noun} (NESTA {fig.level})")]
        if fig.level >= int(p["deadweight"]["netted_from_level"]):
            factors.append(Factor("Without deadweight", 1.0, 0.0, "netted out by the comparison group", cap=1.0))
        else:
            dw = p["deadweight"]["default"]
            factors.append(Factor("Without deadweight", 1 - dw["mean"], dw["sigma"] * 0.5,
                                  "no comparison group: ~30% would have happened anyway", cap=1.0))
        at = p["attribution"]
        factors.append(Factor("Attribution", at["mean"], at["sigma"], "share credited to the enterprise", cap=1.0))
        factors.append(Factor("Probability of success", float(_level_cfg(fig.level)["p_success"]), 0.0,
                              f"evidence level {fig.level}", cap=1.0))
        sim = _simulate(factors, f"{seed}|animals|{fig.noun}")
        results.append({"animal": fig.noun, "count": fig.value, "source": fig.text.strip(), "evidence_level": fig.level,
                        "verified": fig.verified, "p10": sim["p10"], "p50": sim["p50"], "p90": sim["p90"],
                        "spread": sim["spread"]})

    def rows(figures: list[Figure]) -> list[dict[str, Any]]:
        return [{"animal": f.noun, "count": f.value, "source": f.text.strip()} for f in _largest_by_noun(figures)[:limit]]

    return {
        "unit": "attributable animals per year (unweighted count)",
        "welfare_weight": cfg.get("welfare_weight"),
        "results": results,
        "commitments": rows(inp.animal_commitments),
        "context": rows(inp.animal_context),
        "note": ("A separate track: never added to people or tCO2e, never the headline or part of the gate. "
                 "Counts are unweighted: welfare depth (intensity and duration of the harm avoided) is not "
                 "modelled, so species and harms are not comparable. 'Context' holds comparable-programme, "
                 "industry-scale (problem / market sections) and modelled figures."),
    }


def evidence_quality(inp: OutcomeInputs, claims: Iterable[Any]) -> dict[str, Any]:
    """Retain the document-wide v2 rubric, without implying headline assurance."""
    cfg = params()["evidence_quality"]
    figures = [f for f in (inp.reach, inp.depth, inp.tco2e_per_year) if f is not None]
    levels = [f.level for f in figures] or [1]
    verified = any(f.verified for f in figures) or any(_claim_fields(c)[2] for c in claims)
    score = min(100, round(cfg["per_level"] * (sum(levels) / len(levels)) + (cfg["verified_bonus"] if verified else 0)))
    label = next(b["label"] for b in cfg["bands"] if score >= b["min"])
    return {"score": score, "label": label, "levels": levels, "verified": verified, "scope": "document"}


def assess_expected_impact(
    claims: Iterable[Any],
    scoring_text: str = "",
    *,
    sector: str = "",
    company_name: str = "",
    data_completeness_pct: float | None = None,
    greenwashing: Any = None,
    v1_checks: Iterable[dict[str, Any]] = (),
    missing_metrics: Iterable[str] = (),
    negative: dict[str, Any] | None = None,
    claims_review: dict[str, Any] | None = None,
    full_text: str = "",
    conflicts: list[dict[str, str]] | None = None,
    geography: str = "",
    animal_track: bool | None = None,
) -> dict[str, Any]:
    """Methodology 2.0 result block stored in ``report_data['expected_impact']``.

    ``animal_track`` (opt-in, see :func:`animal_track_enabled`) adds ``animals``:
    unweighted animal counts on their own track, never mixed into ``outcomes``.

    ``conflicts`` are evidence-plan entries for figures the documents give
    twice with different values; they go first, because every number built on
    a disputed figure is in doubt.
    """
    claims = list(claims)
    inp = read_outcomes(claims, scoring_text, sector=sector, full_text=full_text, company_name=company_name)
    from impact_vision.impact.consistency import plausibility_flags, plausibility_plan_items

    # Standalone changes are not multiplied into an outcome. Never claim a
    # numerical cap was applied to a figure that was not used.
    flags = plausibility_flags(inp if inp.reach else replace(inp, depth=None), geography)
    for excluded in inp.excluded_reach:
        flags.append({
            "kind": "not_reach", "severity": "note", "figure": "reach", "value": excluded.value,
            "sentence": excluded.text,
            "action": "Not counted as reach. Confirm the number of distinct recipients served.",
        })
    for figure in inp.unlinked_outliers:
        flags.append({
            "kind": "depth_unlinked", "severity": "note", "figure": "depth",
            "value": figure.raw_value, "limit": 1.0, "sentence": figure.text,
            "action": f"Check the source of the {figure.raw_value:.0%} change; it was not used in the estimate.",
        })
    for flag in flags:
        flagged_figure = {"reach": inp.reach, "tonnes": inp.tco2e_per_year}.get(flag["figure"])
        if flagged_figure is not None and flag["severity"] == "doubt":
            flagged_figure.doubt = True
    seed = f"{company_name}|{scoring_text[:4000]}"
    outcomes: list[dict[str, Any]] = []
    for harm in inp.adverse[:3]:
        flags.append({
            "kind": "adverse_change", "severity": "note", "figure": "depth", "value": harm.value,
            "sentence": harm.text,
            "action": "This outcome got worse. It is not counted as a benefit; ask what caused it and who was affected.",
        })
    # With evidence of harm and none of benefit, an assumed improvement would contradict the source.
    if inp.reach is not None and not (inp.adverse and inp.depth is None):
        factors = _factors(inp, inp.reach, climate=False)
        sim = _simulate(factors, seed + "|people")
        outcomes.append(_outcome_row("people", inp, inp.reach, factors, sim,
                                     unit=_reach_unit(inp.reach.noun), per_usd=inp.ask_usd))
    if inp.tco2e_per_year is not None:
        factors = _factors(inp, inp.tco2e_per_year, climate=True)
        sim = _simulate(factors, seed + "|climate")
        outcomes.append(_outcome_row("climate", inp, inp.tco2e_per_year, factors, sim,
                                     unit="tCO2e", per_usd=inp.ask_usd))
    eq = evidence_quality(inp, claims)
    plan = _evidence_plan(inp, outcomes, eq, data_completeness_pct, list(missing_metrics))
    if negative:
        # W1.6: material negative impacts with no disclosed control are questions to ask.
        from impact_vision.impact.negative_impacts import plan_items

        plan = (plan[:3] + plan_items(negative, 1) + plan[3:])[:4]
    plan = ([*(conflicts or [])[:1], *plausibility_plan_items(flags), *plan])[:4]
    if inp.adverse:
        plan = [{"action": "Explain the outcome that got worse, and show what has changed since.",
                 "why": "The documents report a harmful change for the people served; it comes before any estimate of benefit.",
                 "kind": "adverse_change"},
                *(p for p in plan if p.get("kind") != "quantify" or inp.reach is None)][:4]
    gate = _gate(outcomes, eq, data_completeness_pct, greenwashing, list(v1_checks), plan, claims_review,
                 adverse=bool(inp.adverse))
    extra: dict[str, Any] = {}
    if animal_track_enabled(animal_track):
        extra["animals"] = animal_block(inp, seed)
    return {
        **extra,
        "methodology": stamp(),
        "outcomes": outcomes,
        "evidence_quality": eq,
        "data_completeness_pct": data_completeness_pct,
        "targets": inp.targets[:5],
        "targets_set_aside": inp.targets_set_aside[:5],
        "context_reach": [{"value": f.value, "stakeholder": stakeholder_label(f.noun), "text": f.text.strip()}
                          for f in inp.context_reach[:5]],
        "reach_from_context": bool(inp.reach is not None and inp.reach.context),
        "ask": {"usd": inp.ask_usd, "text": inp.ask_text} if inp.ask_usd else None,
        "evidence_plan": plan,
        "adverse_changes": [{"text": f.text.strip(), "level": f.level, "verified": f.verified} for f in inp.adverse[:3]],
        "plausibility": flags,
        "gate": gate,
    }


_STAKEHOLDER_WORDS = {
    "homes": "households", "household": "households", "smes": "small businesses", "elderly": "older people",
    "seniors": "older people", "長者": "older people", "长者": "older people", "學生": "students",
    "学生": "students", "病人": "patients", "農民": "farmers", "农民": "farmers", "居民": "residents",
    "用戶": "users", "用户": "users", "婦女": "women", "妇女": "women", "兒童": "children", "儿童": "children",
    "養殖戶": "farming households", "养殖户": "farming households", "農戶": "farming households",
    "农户": "farming households", "漁民": "fishers", "渔民": "fishers", "漁戶": "fishing households",
    "渔户": "fishing households", "戶": "households", "户": "households",
}


def stakeholder_label(noun: str) -> str:
    return _STAKEHOLDER_WORDS.get(noun, noun)


def _reach_unit(noun: str) -> str:
    """Preserve the denominator. No household size or employee multiplier is known."""
    who = stakeholder_label(noun.strip().casefold())
    if who in {"households", "home", "住戶", "住户", "家庭"}:
        return "depth-weighted household-years"
    if who in {"business", "businesses", "small business", "small businesses", "sme", "企業", "企业"}:
        return "depth-weighted business-years"
    if who in {"people", "persons", "individuals", "patients", "students", "learners", "pupils",
               "children", "farmers", "smallholders", "residents", "women", "girls", "entrepreneurs",
               "older people", "villagers", "employees", "workers"}:
        return "depth-weighted person-years"
    # A customer, client, tenant or borrower might itself be an organization.
    return "depth-weighted stakeholder-years"


def _outcome_row(kind: str, inp: OutcomeInputs, primary: Figure, factors: list[Factor],
                 sim: dict[str, Any], *, unit: str, per_usd: float | None) -> dict[str, Any]:
    row = {
        "kind": kind,
        "unit": unit,
        "stakeholder": stakeholder_label(primary.noun) if kind == "people" else "tCO2e",
        "stakeholder_raw": primary.noun,
        "source": primary.text.strip().lstrip("-•* ").strip(),
        "evidence_level": primary.level,
        "verified": primary.verified,
        "depth_measured": inp.depth is not None if kind == "people" else None,
        "p10": sim["p10"], "p50": sim["p50"], "p90": sim["p90"],
        "spread": sim["spread"],
        "uncertainty": _words(sim["sigma"]),
        "drivers": sim["drivers"][:3],
        "all_drivers": sim["drivers"],
        "factors": [{"name": f.name, "median": f.median, "sigma": f.sigma, "why": f.why,
                     "why_key": f.why_key, "why_args": f.why_args} for f in factors],
    }
    if kind == "people":
        row["depth_basis"] = inp.depth_basis
        row["depth_source"] = inp.depth.text if inp.depth else None
        row["provisional"] = (inp.depth is None or inp.depth_basis == "household_proxy" or inp.depth.unclear)
    if per_usd:
        scale = per_usd / 1_000_000
        row["per_usd_1m"] = {k: sim[k] / scale for k in ("p10", "p50", "p90")}
    return row


def _evidence_plan(inp: OutcomeInputs, outcomes: list[dict[str, Any]], eq: dict[str, Any],
                   completeness: float | None, missing: list[str]) -> list[dict[str, str]]:
    """The few pieces of evidence that would move the answer most, biggest first."""
    plan: list[dict[str, str]] = []
    if not outcomes:
        plan.append({"action": "State how many people (or tonnes of CO2e) the business reached in the last 12 months.",
                     "why": "No quantified outcome was found, so expected impact can't be estimated.",
                     "kind": "quantify"})
    people = next((o for o in outcomes if o["kind"] == "people"), None)
    if people is not None:
        top = people["drivers"][0]["factor"] if people["drivers"] else ""
        if not people["depth_measured"]:
            plan.append({"action": f"Measure how much life changes for the {people['stakeholder']} "
                                   "(before/after on the outcome that matters, e.g. income, cost, health or learning).",
                         "why": f"Depth of change is assumed, and it carries "
                                f"{_share(people, 'Depth of change')} of the uncertainty.",
                         "kind": "measure_depth"})
        if not _has_comparison(inp.depth):
            plan.append({"action": "Compare with a group that did not get the product (a comparison group or "
                                   "a credible counterfactual), ideally run by someone independent.",
                         "why": "Verification of a figure does not establish what would have happened anyway.",
                         "kind": "comparison"})
        if not people["verified"] and top == "Reach" and inp.reach is not None:
            plan.append({"action": f"Have the headline reach figure ({int(inp.reach.value):,} "
                                   f"{people['stakeholder']}) verified by a third party.",
                         "why": "Reach drives most of the remaining uncertainty.", "kind": "verify_reach"})
    if completeness is not None and completeness < _completeness_floor(params()["gate"]["ready"]):
        names = ", ".join(missing[:3])
        plan.append({"action": f"Report the sector's core metrics{': ' + names if names else ''}.",
                     "why": f"Only {completeness:.0f}% of the core set is reported.", "kind": "core_metrics"})
    if eq["score"] < 60 and len(plan) < 3:
        plan.append({"action": "Back the main figures with data: monitoring records, surveys or audited accounts.",
                     "why": f"Evidence quality is {eq['label']} ({eq['score']}/100).", "kind": "back_figures"})
    return plan[:4]


def suggest_conditions(block: dict[str, Any] | None) -> list[dict[str, str]]:
    """Draft investment conditions for the IC to adopt, amend or drop.

    Each evidence-plan item becomes a condition precedent, a covenant or a
    reporting requirement (``conditions`` in ``methodology/v2.yaml`` says
    which, and when), and each target the company states itself becomes a
    covenant to report against. Nothing is suggested for a deal that fails
    the thesis: conditions do not cure an exclusion.
    """
    block = block or {}
    if (block.get("gate") or {}).get("state") == "fails_thesis":
        return []
    cfg = params().get("conditions") or {}
    kinds: dict[str, dict[str, str]] = cfg.get("kinds") or {}
    out: list[dict[str, str]] = []
    for item in block.get("evidence_plan") or []:
        rule = kinds.get(str(item.get("kind", "")))
        if rule:
            out.append({"type": rule["type"], "timing": rule["timing"], "text": item["action"],
                        "basis": item.get("why", ""), "source": "evidence plan"})
    target_rule = kinds.get("stated_target")
    # Only a quantified target can be reported against ("targets lagging provinces" is a strategy).
    # "We set 3 social targets each year" counts targets; it does not state one.
    quantified = [t for t in block.get("targets") or []
                  if re.search(r"\d", re.sub(r"\b\d+\s+(?:\w+\s+(?:and\s+\d+\s+\w+\s+)?)?(?:targets|goals|kpis|objectives)\b"
                                            r"|\(?\b(?:OI|PI|OD|PD|FP)\d+\b\)?|\bSDGs?\s*[\d, and]+", " ", t, flags=re.I))]
    stated = quantified[: int(cfg.get("max_stated_targets", 2))] if target_rule else []
    for sentence in stated:
        assert target_rule is not None
        out.append({"type": target_rule["type"], "timing": target_rule["timing"],
                    "text": f"Report progress against the company's own target: “{sentence.strip()}”",
                    "basis": "The company states this target; a covenant makes it binding rather than aspirational.",
                    "source": "stated target"})
    order = {"condition_precedent": 0, "covenant": 1, "reporting": 2}
    out.sort(key=lambda c: order.get(c["type"], 3))
    return out[: int(cfg.get("max_items", 6))]


def _share(outcome: dict[str, Any], factor: str) -> str:
    share = next((d["share"] for d in outcome["drivers"] if d["factor"] == factor), None)
    if share is None:
        share = next((d["share"] for d in _all_drivers(outcome) if d["factor"] == factor), 0)
    return f"{share:.0%}"


def _all_drivers(outcome: dict[str, Any]) -> list[dict[str, Any]]:
    drivers: list[dict[str, Any]] = outcome.get("all_drivers") or outcome.get("drivers") or []
    return drivers


def _completeness_floor(ready: dict[str, Any]) -> float:
    """Core-metric coverage below this is a note and a reporting item, never a gate condition."""
    return float(ready.get("completeness_note_below", ready.get("min_data_completeness", 40)))


def _gate(outcomes: list[dict[str, Any]], eq: dict[str, Any], completeness: float | None,
          greenwashing: Any, v1_checks: list[dict[str, Any]], plan: list[dict[str, str]],
          claims_review: dict[str, Any] | None = None, *, adverse: bool = False) -> dict[str, Any]:
    from impact_vision.impact.deal_gate import FATALITIES_CHECK

    cfg = params()["gate"]
    reasons: list[str] = []
    found = []
    fail_rationale = cfg["rationale"]["fails_thesis"]
    # Greenwashing 2.0 (W1.9): several claims that are themselves misleading.
    review = claims_review or {}
    if (review.get("score") or 0) >= 60 and review.get("flagged", 0) >= 2:
        found.append(f"{review['flagged']} claims likely misleading (claim-level greenwashing {review['score']}/100)")
    if greenwashing is not None and getattr(greenwashing, "is_finding", False) and not getattr(
            greenwashing, "evidence_gap", False):
        found.append(f"greenwashing finding ({greenwashing.overall_score:.0f}/100: {greenwashing.classification})")
    for check in v1_checks:
        name = str(check.get("name", "")).lower()
        if check.get("status") != "fail":
            continue
        if name == FATALITIES_CHECK.lower():
            if check.get("data_gap"):
                reasons.append(check.get("message") or name)
            else:
                found.append(check.get("message") or name)
                fail_rationale = "The reported annual worker fatality count exceeds the fund's explicit limit."
        elif any(k in name for k in ("exclusion", "forbidden", "sector")):
            found.append(check.get("message") or name)
    if found:
        return {"state": "fails_thesis", "label": "Fails thesis", "reasons": found,
                "rationale": fail_rationale}
    if reasons:
        # Keep the report's shared evidence plan and its gate recommendation in sync.
        plan[:] = [{"kind": "worker_fatalities", "why": reasons[0],
                   "action": "Provide a reconciled OI6525 worker fatality count in cases for a completed year."},
                  *plan[:3]]
    if adverse:
        reasons.append("a reported outcome for the people served got worse")
    ready = cfg["ready"]
    quantified = bool(outcomes)
    ok_eq = eq["score"] >= ready["min_evidence_quality"]
    # C8: completeness is disclosure, not evidence, so it no longer gates. The
    # headline figure must show change and its range must be narrow enough.
    head = outcomes[0] if outcomes else None
    min_level = int(ready.get("min_headline_level", 0) or 0)
    max_spread = float(ready.get("max_spread", 0) or 0)
    level = int(head.get("evidence_level") or 0) if head else 0
    spread = float(head.get("spread") or 0) if head else 0.0
    ok_level = head is None or level >= min_level
    ok_spread = head is None or not max_spread or spread <= max_spread
    linked = not head or (head.get("depth_measured") is not False and not head.get("provisional"))
    low_comp = completeness is not None and completeness < _completeness_floor(ready)
    if (not reasons and (quantified or not ready.get("require_quantified_outcome", True))
            and linked and ok_eq and ok_level and ok_spread):
        gate = {"state": "ready", "label": "Ready for IC",
                "reasons": [f"evidence quality {eq['label']} ({eq['score']}/100)",
                            *(f"{o['kind']} impact P50 {o['p50']:,.0f} {o['unit']}" for o in outcomes)],
                "rationale": cfg["rationale"]["ready"]}
        if low_comp:
            gate["note"] = f"Ready, with {completeness:.0f}% of the core metric set reported."
        if plan:
            # Follow-ups (e.g. core-metric reporting) stay attached to a ready verdict.
            gate["plan"] = plan
        return gate
    if not quantified:
        reasons.append("no quantified outcome")
    if head and head.get("depth_basis") == "household_proxy":
        reasons.append("provisional estimate: confirm the household measure applies to the people reached")
    elif not linked:
        reasons.append("provisional estimate: no measured change linked to the headline cohort")
    if not ok_eq:
        reasons.append(f"evidence quality {eq['label']} ({eq['score']}/100, needs {ready['min_evidence_quality']})")
    if not ok_level:
        reasons.append(f"the headline figure is at evidence level {level} (needs {min_level}: data showing change)")
    if not ok_spread:
        reasons.append(f"the range is too wide to decide on (x{spread:g} from P10 to P90, needs x{max_spread:g} or less)")
    return {"state": "evidence_plan", "label": "Evidence plan required", "reasons": reasons,
            "plan": plan, "rationale": cfg["rationale"]["evidence_plan"]}


CONDITION_LABELS = {"condition_precedent": "Condition precedent", "covenant": "Covenant",
                    "reporting": "Reporting requirement"}


def figure_dict(fig: Figure | None) -> dict[str, Any] | None:
    return asdict(fig) if fig is not None else None


def assess_actual_impact(
    claims: Iterable[Any],
    scoring_text: str = "",
    *,
    sector: str = "",
    company_name: str = "",
    adverse_people_depth: bool = False,
    explicit_reach: float | None = None,
    explicit_stakeholder: str = "people",
) -> dict[str, Any]:
    """Score realised post-investment actuals (C15b: no forward-looking execution discount)."""
    claims = list(claims)
    inp = read_outcomes(claims, scoring_text, sector=sector, full_text=scoring_text)
    if inp.reach is None and explicit_reach is not None and explicit_reach >= 0:
        lvl = max((_claim_fields(c)[1] for c in claims), default=1)
        ver = any(_claim_fields(c)[2] for c in claims)
        inp.reach = Figure(float(explicit_reach), f"{explicit_reach:g} {explicit_stakeholder} served", lvl, ver,
                           explicit_stakeholder)
    if adverse_people_depth and inp.reach is not None:
        lvl = max((_claim_fields(c)[1] for c in claims), default=1)
        inp.depth = Figure(0.0, "Reported outcome worsened during period", lvl, inp.reach.verified)
    seed = f"{company_name}|actual|{scoring_text[:4000]}"
    outcomes: list[dict[str, Any]] = []
    if inp.reach is not None:
        if inp.reach.value == 0 or (inp.depth is not None and inp.depth.value <= 0):
            outcomes.append({
                "kind": "people", "unit": _reach_unit(inp.reach.noun),
                "stakeholder": stakeholder_label(inp.reach.noun), "stakeholder_raw": inp.reach.noun,
                "source": inp.reach.text, "evidence_level": inp.reach.level, "verified": inp.reach.verified,
                "depth_measured": inp.depth is not None, "p10": 0.0, "p50": 0.0, "p90": 0.0,
                "spread": None, "uncertainty": "narrow", "drivers": [], "all_drivers": [],
                "factors": [{"name": "Reach", "median": inp.reach.value, "sigma": 0.0, "why": inp.reach.text,
                             "why_key": "why_reported", "why_args": {}}],
            })
        else:
            factors = _factors(inp, inp.reach, climate=False, actual=True)
            sim = _simulate(factors, seed + "|people")
            outcomes.append(_outcome_row("people", inp, inp.reach, factors, sim,
                                         unit=_reach_unit(inp.reach.noun), per_usd=None))
    if inp.tco2e_per_year is not None:
        factors = _factors(inp, inp.tco2e_per_year, climate=True, actual=True)
        sim = _simulate(factors, seed + "|climate")
        outcomes.append(_outcome_row("climate", inp, inp.tco2e_per_year, factors, sim,
                                     unit="tCO2e", per_usd=None))
    eq = evidence_quality(inp, claims)
    return {
        "basis": "actual",
        "methodology": stamp(),
        "outcomes": outcomes,
        "evidence_quality": eq,
        "data_completeness_pct": None,
        "targets": [],
        "ask": None,
        "evidence_plan": [],
        "plausibility": [],
        "gate": {"state": "ready", "label": "Actuals recorded", "reasons": [], "rationale": ""},
    }


__all__ = ["assess_actual_impact", "assess_expected_impact", "evidence_quality", "headline", "methodology_mode",
           "params", "read_outcomes", "stamp", "stakeholder_label"]
__all__ = ["animal_block", "animal_track_enabled", "assess_expected_impact", "evidence_quality", "headline",
           "methodology_mode", "params", "read_outcomes", "stamp", "stakeholder_label"]
