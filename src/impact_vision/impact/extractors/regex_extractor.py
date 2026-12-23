"""Regex-based claim extractor — zero-dependency reference implementation.

Useful as a default for environments that can't run an LLM, and as a
deterministic baseline against which LLM extractors can be measured.

It surfaces three classes of claim:
  1. Quantified outcomes ("3,500 students enrolled in 2024")
  2. Forward commitments ("net-zero by 2030", "carbon neutral by 2040")
  3. Certifications ("B-Corp certified", "ISO 14001")

For richer extraction (causal claims, theory-of-change wording, IRIS+
metric mapping with semantic similarity), drop in an LLM-backed adapter
that satisfies the same `ClaimExtractor` protocol.
"""
from __future__ import annotations

import re
from typing import Any

from impact_vision.impact.expected_impact import _SP, _ZH_DIGITS, _label_number, _number
from impact_vision.impact.quantity_roles import is_forward_looking, split_result_from_plan
from impact_vision.impact.extractors.base import (
    ClaimCategory,
    ClaimExtractor,  # noqa: F401 — re-exported protocol for documentation / subclassing
    ExtractedClaim,
)


# Numbers are read the way expected_impact reads them (C5b): a left boundary so a
# year does not bleed in, and a regular / non-breaking / thin space as a thousands
# separator only in the "12 000" shape.
_NUMBER_UNIT = re.compile(
    r"""
    (?<![\d.,])
    (?P<value>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d{1,3}(?:""" + _SP + r"""\d{3})+(?!\d)|\d+(?:\.\d+)?)
    \s*
    # Up to two modifiers before a *count* noun: "500 low-income customers",
    # "80 permanent jobs" (never prepositions, articles or scale words).
    (?:(?:(?!(?:of|per|in|at|to|for|from|by|with|and|or|the|a|an|than|over|under|more|less|
                million|billion|thousand)\b)[a-z][a-z-]*\s+){1,2}
       (?=(?:jobs?|students?|patients?|farmers?|households?|smallholders?|customers?|clients?|
            users?|employees?|staff|workers?|people|individuals|families|beneficiaries)(?![a-z0-9])))?
    (?P<unit>%|million|billion|thousand|GWh|MWh|kWh|MW|tCO2e?|t\s?CO2e?|tonnes?|tons?|kg|
            hectares?|ha|jobs?|students?|patients?|farmers?|households?|smallholders?|
            customers?|clients?|users?|employees?|staff|workers?|people|individuals|
            families|trees|loans?|beneficiaries)
    (?![A-Za-z0-9])
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Chinese counts: "3.2 萬名長者", "三千名學生", "1,200 戶" (same numerals as expected_impact).
_ZH_PEOPLE_UNITS = {"長者": "people", "长者": "people", "學生": "students", "学生": "students",
                    "病人": "patients", "患者": "patients", "農民": "farmers", "农民": "farmers",
                    "居民": "people", "用戶": "users", "用户": "users", "婦女": "people", "妇女": "people",
                    "兒童": "people", "儿童": "people", "家庭": "families", "員工": "employees", "员工": "employees",
                    "養殖戶": "households", "养殖户": "households", "農戶": "households", "农户": "households",
                    "漁民": "people", "渔民": "people", "漁戶": "households", "渔户": "households"}
_ZH_NUMBER_UNIT = re.compile(
    r"(?<![\d.,])(?P<value>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?|[" + _ZH_DIGITS + r"]+)\s*(?P<scale>萬|万|億|亿)?"
    r"\s*(?:多|余|餘)?\s*(?:(?:[名位個个]\s*(?P<noun>" + "|".join(_ZH_PEOPLE_UNITS) + r"))|(?P<hh>[戶户](?![口籍])))")

# Chinese tonnes of CO2e: "1.2 万吨二氧化碳当量", "3,000 噸 CO2e".
_ZH_CO2 = re.compile(r"(?<![\d.,])(?P<value>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(?P<scale>萬|万|億|亿)?\s*"
                     r"(?:公噸|公吨|噸|吨)\s*(?:的)?\s*(?:二氧化碳當量|二氧化碳当量|二氧化碳|CO2e?|CO₂e?)", re.IGNORECASE)

# Evidence-quality signals. These upgrade a claim from "narrative" to evidence
# an IC can rely on; dropping them made well-evidenced pitches look unverified.
_EVIDENCE_SIGNALS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("third_party_verified", re.compile(
        r"\b(?:independently|externally|third[\s-]party)[\s-](?:verified|validated|assured|certified)\b"
        r"|\bverified\s+by\s+(?:an?\s+)?[A-Z][\w&.-]+"
        r"|\b(?:validated|accredited|assured)\s+by\s+(?:an?\s+|the\s+)?(?-i:[A-Z])[\w&.-]+",
        re.IGNORECASE,
    )),
    ("audited", re.compile(
        r"\b[A-Z]{3,}[\s-]audited\b|\baudited\s+by\b|\b(?:third[\s-]party|independent|external)\s+"
        r"(?:\w+\s+){0,2}audits?\b|\bassurance\s+(?:statement|provider|engagement)\b",
        re.IGNORECASE,
    )),
    ("certified", re.compile(
        r"\b(?:B[-\s]?Corp|ISO\s?\d{4,5}|Fair[-\s]?Trade|Rainforest Alliance|FSC|MSC|RSPO|"
        r"LEED|BREEAM|GOTS|2X)\b[\w\s-]{0,15}\bcertifi(?:ed|cation)\b"
        r"|\bcertified\s+(?:by|under|to)\b"
        # Sector accreditations and carbon standards (v8 W2.1).
        r"|\b(?:SafeCare|JCI|COHSASA|ISQua|Gold\s+Standard|Verra|VCS|Plan\s+Vivo|SIRIM|Fairtrade|EDGE|"
        r"Living\s+Wage)\b[^.\n]{0,40}?\b(?:accredit\w*|certifi\w*|validat\w*|verifi\w*|registered|level\s*\d)",
        re.IGNORECASE,
    )),
    ("controlled_evaluation", re.compile(
        r"\brandomi[sz]ed\b|\bRCTs?\b|\bcontrol\s+group\b|\bcounterfactual\b|"
        r"\bquasi[\s-]experimental\b|\bdifference[\s-]in[\s-]differences?\b|"
        r"\bmatched\s+(?:control|comparison)\b|\bcomparison\s+group\b|"
        r"\b(?:versus|vs\.?|compared\s+(?:to|with)|than)\s+(?:a\s+|the\s+)?comparison\s+"
        r"(?:schools?|villages?|households?|clinics?|farms?|areas?|sites?|districts?|firms?)\b|"
        r"\bcontrol\s+(?:schools?|villages?|arm|sites?|districts?)\b|對照組|对照组|對照研究|对照研究",
        re.IGNORECASE,
    )),
    ("baseline_comparison", re.compile(
        r"\b(?:versus|vs\.?|compared\s+(?:to|with)|relative\s+to|from)\s+(?:our\s+|a\s+|the\s+)?"
        r"(?:\d{4}\s+)?baseline\b|\bbaseline\s*(?:\(|:|of)",
        re.IGNORECASE,
    )),
)

# Sentence boundaries: ., ! or ? followed by whitespace/end — never the point
# inside a decimal such as "1.8 GWh" — and line breaks (headings, list items;
# reflow wrapped PDF lines before extracting).
_SENTENCE_END = re.compile(r"(?<!\d)[.!?](?=\s|$)|(?<=\d)\.(?=\s|$)|[。！？]|\n")


# Forward-looking wording: a sentence with it states a target, never a result.
# Inflections count ("the programme targets 2,700 households", "aims to", "plans
# to"): with bare "target" only, a target sentence was mapped to a *reported*
# IRIS+ value. "targeted" is left out on purpose ("targeted 500, reached 300"), and
# "plans" / "aims" only count before "to" ("insurance plans", "family planning").
def evidence_signals(sentence: str) -> list[str]:
    """Return the evidence-quality signals *sentence* asserts.

    A cue that is denied or only planned ("we have no control group yet",
    "will be audited next year") is not a signal.
    """
    from impact_vision.impact.negation import asserts

    return [name for name, pattern in _EVIDENCE_SIGNALS if asserts(pattern, sentence)]


_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_COMMITMENT_RE = re.compile(
    r"\b(net[\s-]?zero|carbon[\s-]?neutral|fossil[\s-]?free|fully renewable|"
    r"100\s*%\s*renewable|100\s*%\s*recyclable|paris[\s-]?aligned|1\.5\s*°?C\s*aligned)\b"
    r".{0,40}?\b(by|until|before)\s+(?P<year>20\d{2})",
    re.IGNORECASE,
)
_CERTIFICATION_RE = re.compile(
    r"\b(B[-\s]?Corp(?:oration)?|ISO\s?\d{4,5}(?:[-:]\d{1,4})?|LEED\s?(?:Platinum|Gold|Silver)?|"
    r"Fair[-\s]?Trade|Rainforest Alliance|Cradle\s?to\s?Cradle|EU\s?Ecolabel|"
    r"GRESB|GIIRS|ENERGY\s?STAR|HQE|BREEAM|FSC|MSC|RSPO)\b",
    re.IGNORECASE,
)


def _quantity_matches(text: str) -> list[re.Match[str]]:
    """Filter labels before de-duplication so a real value later on the line still wins."""
    return [m for m in _NUMBER_UNIT.finditer(text)
            if not _label_number(text, m.start(), m.group("value"), m.end())]


def _extract_year(window: str) -> int | None:
    m = _YEAR_RE.search(window)
    return int(m.group()) if m else None


def _categorise_unit(unit: str) -> ClaimCategory:
    u = re.sub(r"\s+", "", unit.lower())
    if u in {"gwh", "mwh", "kwh", "mw", "tco2", "tco2e", "tons", "ton", "tonnes", "tonne", "kg",
             "hectares", "hectare", "ha", "trees"}:
        return "outcome"
    if u in {"jobs", "job", "students", "student", "patients", "patient", "farmers", "farmer",
             "households", "household", "smallholders", "smallholder", "customers", "customer",
             "clients", "client", "users", "user", "employees", "employee", "staff", "workers",
             "worker", "people", "individuals", "individual", "families", "family", "loans",
             "loan", "beneficiaries"}:
        return "outcome"
    if u == "%":
        return "comparison"
    return "output"


class RegexExtractor:
    """Concrete `ClaimExtractor` — fully deterministic, no external calls."""
    id = "regex"

    def extract(self, text: str, *, context: dict[str, Any] | None = None) -> list[ExtractedClaim]:
        if not text:
            return []
        claims: list[ExtractedClaim] = []
        seen: set[str] = set()

        matches: list[tuple[int, str, str | None, str]] = [
            (m.start(), m.group("value"), None, m.group("unit")) for m in _quantity_matches(text)]
        matches += [(m.start(), m.group("value"), m.group("scale"),
                     "households" if m.group("hh") else _ZH_PEOPLE_UNITS[m.group("noun")])
                    for m in _ZH_NUMBER_UNIT.finditer(text)]
        matches += [(m.start(), m.group("value"), m.group("scale"), "tCO2e") for m in _ZH_CO2.finditer(text)]
        for start, raw, scale, unit in sorted(matches, key=lambda x: x[0]):
            sentence = self._sentence_around(text, start)
            # "4,000 in 2024 and will serve 60,000": the result and the plan are two claims.
            sentence = next((part for part in split_result_from_plan(sentence) if raw in part), sentence)
            key = sentence.strip().lower()
            if key in seen:
                continue
            seen.add(key)
            try:
                value: float | None = _number(raw, scale)
            except (ValueError, KeyError):
                value = None
            signals = evidence_signals(sentence)
            claims.append(
                ExtractedClaim(
                    text=sentence,
                    category="commitment" if is_forward_looking(sentence) else _categorise_unit(unit),
                    metric_value=value,
                    metric_unit=unit,
                    metric_year=_extract_year(sentence),
                    confidence=0.7 if signals else 0.55,
                    evidence_signals=signals,
                    raw_extractor_id=self.id,
                )
            )

        for m in _COMMITMENT_RE.finditer(text):
            sentence = self._sentence_around(text, m.start())
            key = sentence.strip().lower()
            if key in seen:
                continue
            seen.add(key)
            year = m.group("year")
            claims.append(
                ExtractedClaim(
                    text=sentence,
                    category="commitment",
                    metric_year=int(year) if year else None,
                    confidence=0.7,
                    evidence_signals=evidence_signals(sentence),
                    raw_extractor_id=self.id,
                )
            )

        for m in _CERTIFICATION_RE.finditer(text):
            sentence = self._sentence_around(text, m.start())
            key = sentence.strip().lower()
            if key in seen:
                continue
            seen.add(key)
            claims.append(
                ExtractedClaim(
                    text=sentence,
                    category="certification",
                    confidence=0.75,
                    evidence_signals=evidence_signals(sentence) or ["certified"],
                    raw_extractor_id=self.id,
                )
            )

        # Sentences whose only claim is about *how* impact is evidenced
        # ("SEDEX-audited", "randomized pilot with a control group").
        for sentence in self._sentences(text):
            key = sentence.strip().lower()
            if key in seen:
                continue
            signals = evidence_signals(sentence)
            if not signals:
                continue
            seen.add(key)
            claims.append(
                ExtractedClaim(
                    text=sentence,
                    category="evaluation" if "controlled_evaluation" in signals else "verification",
                    metric_year=_extract_year(sentence),
                    confidence=0.7,
                    evidence_signals=signals,
                    raw_extractor_id=self.id,
                )
            )

        return claims

    @staticmethod
    def _sentences(text: str) -> list[str]:
        out: list[str] = []
        start = 0
        for m in _SENTENCE_END.finditer(text):
            out.append(text[start:m.end()].strip())
            start = m.end()
        if start < len(text):
            out.append(text[start:].strip())
        return [s for s in out if s]

    @staticmethod
    def _sentence_around(text: str, idx: int) -> str:
        """Return the sentence containing *idx* (decimal points are not boundaries)."""
        start = 0
        for m in _SENTENCE_END.finditer(text):
            if m.end() <= idx:
                start = m.end()
                continue
            return text[start:m.end()].strip()
        return text[start:].strip()
