"""Impact Due Diligence checklist engine.

Loads structured DD questions from YAML and determines which questions
are already addressed vs. which need to be asked, based on document text.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from impact_vision.impact._paths import data_path

logger = logging.getLogger(__name__)


EVIDENCE_LEVELS = {
    1: "An account of what is done and why it matters (narrative, activity and output counts)",
    2: "Data showing change (before/after, baseline, surveys)",
    3: "Causality shown with a comparison or control group (incl. RCTs)",
    4: "Independent replication or evaluation",
    5: "Manualised and replicated at scale",
}


class DDQuestion(BaseModel):
    id: str
    question: str
    category: str
    phase: str = "deep_diligence"
    dimension: str | None = None
    priority: str = "medium"
    keywords: list[str] = Field(default_factory=list)
    follow_up: str | None = None
    # "fund": a question for the investment team (mandate fit, the investor's
    # own additionality); never sent to founders or counted in coverage.
    ask: str = "company"


class DDChecklistResult(BaseModel):
    """Result of running the checklist against document text."""

    total_questions: int
    addressed: list[DDQuestionMatch] = Field(default_factory=list)
    unanswered: list[DDQuestion] = Field(default_factory=list)
    mentioned: list[DDQuestionMatch] = Field(
        default_factory=list,
        description="Unanswered questions whose subject comes up in passing; not counted as coverage")
    fund_questions: list[DDQuestion] = Field(
        default_factory=list, description="Questions for the investment team, not the company")
    coverage_pct: float = 0.0
    high_priority_gaps: list[DDQuestion] = Field(default_factory=list)
    avg_evidence_level: float = Field(
        default=0.0,
        description="Average NESTA evidence level across addressed questions (1-5 scale)",
    )


class DDQuestionMatch(BaseModel):
    """A DD question that appears to be addressed in the document."""

    question: DDQuestion
    matched_keywords: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    relevant_text_snippets: list[str] = Field(default_factory=list)
    evidence_level: int = Field(
        default=1, ge=1, le=5,
        description="NESTA Standards of Evidence level (1=account of the logic, 2=data showing change, 3=causality via comparison/control group, 4=independent replication, 5=replicated at scale)",
    )
    evidence_label: str = ""


# Plain-language equivalents for checklist keywords. A hit on any synonym
# counts as a hit on the keyword itself.
_KEYWORD_SYNONYMS: dict[str, tuple[str, ...]] = {
    "beneficiar": ("household", "smallholder", "farmer", "patient", "student", "worker"),
    "customer": ("household", "client", "subscriber"),
    "kpi": ("metric", "indicator"),
    "measure": ("track", "monitor"),
    "baseline": ("versus our", "compared to", "compared with"),
    "third-party": ("independently", "externally verified", "external audit"),
    "control group": ("matched control", "randomized", "randomised"),
    "grievance": ("complaint",),
    "underserved": ("off-grid", "unbanked", "rural", "low-income"),
    "increase": ("higher", "rose", "grew by"),
    "reduction": ("lower", "fell", "dropped", "reduced"),
    "co-design": ("advisory board",),
    "co-create": ("advisory board",),
    "greenhouse gas": ("ghg", "co2e", "tco2", "carbon emissions"),
}

# Words that turn up in almost any company document. One of them alone says nothing about
# the question ("permanent staff" is not how long outcomes last; "affordable credit" is
# not the interest rate), so it needs a second term of the question in the same passage.
_GENERIC_KEYWORDS = frozenset("""
    access accessible adapt affected affordable alternative annual appropriate assessment background
    barrier before board capability capacity carbon change collection community context control cost
    customer client clients data demand depth design diverse duration embedded employee employment
    energy environmental equity evidence execution expand experience external fit forecast founder
    framework free gender goal governance government grade grant growth importance improve improvement
    inclusion increase independent infrastructure input language lasting leadership learn legal
    license local long-term management mandate margin meaningful measure mechanism mission negative
    network operational organic performance permanent plan policy political portfolio pricing privacy
    profitability projection proof protection public publish purpose quality reach recovery reduction
    regular regulation regulatory report reporting resource result rural safety savings scale security
    served significant skill standard storage strategy study support sustain sustainability sustainable
    target team temporary tiered total track transparent un unique user users vision voice welfare who without
""".split())

_SUFFIXES = ("ments", "ment", "ings", "ing", "ions", "ion", "ies", "ed", "es", "s")


def _stem(token: str) -> str:
    for suf in _SUFFIXES:
        if token.endswith(suf) and len(token) - len(suf) >= 4:
            return token[: -len(suf)]
    return token


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Word-boundary pattern that tolerates plurals / inflections per word."""
    parts = []
    for token in phrase.split():
        if token.isalpha() and len(token) >= 4:
            parts.append(re.escape(_stem(token)) + r"\w*")
        elif token.isalpha() and len(token) == 3:
            parts.append(re.escape(token) + "s?")  # SDGs, KPIs
        else:
            parts.append(re.escape(token))
    return re.compile(r"\b" + r"[\s-]+".join(parts) + r"\b")


@lru_cache(maxsize=2048)
def _keyword_patterns(keyword: str) -> tuple[re.Pattern[str], ...]:
    phrases = (keyword, *_KEYWORD_SYNONYMS.get(keyword, ()))
    return tuple(_phrase_pattern(p) for p in phrases)


_checklist_cache: list[DDQuestion] | None = None
_checklist_cache_path: str | None = None


def _get_default_checklist_path() -> Path:
    candidates = [
        data_path("dd_checklist.yaml"),
        Path.cwd() / "data" / "dd_checklist.yaml",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def load_checklist(path: str | Path | None = None) -> list[DDQuestion]:
    """Load DD questions from YAML file."""
    global _checklist_cache, _checklist_cache_path
    cache_key = str(path) if path else "__default__"
    if _checklist_cache is not None and _checklist_cache_path == cache_key:
        return _checklist_cache

    yaml_path = Path(path) if path else _get_default_checklist_path()
    if not yaml_path.exists():
        logger.warning("DD checklist not found: %s", yaml_path)
        return []

    with open(yaml_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    questions = []
    for q_data in data.get("questions", []):
        questions.append(DDQuestion(
            id=q_data["id"],
            question=q_data["question"],
            category=q_data["category"],
            phase=q_data.get("phase", "deep_diligence"),
            dimension=q_data.get("dimension"),
            priority=q_data.get("priority", "medium"),
            keywords=q_data.get("keywords", []),
            follow_up=q_data.get("follow_up"),
            ask=q_data.get("ask", "company"),
        ))

    _checklist_cache = questions
    _checklist_cache_path = cache_key

    logger.info("Loaded %d DD checklist questions", len(questions))
    return questions


# Canonical engine sector (``normalize_sector``) → sector-specific DD category.
_SECTOR_CATEGORY: dict[str, str] = {
    "fintech": "sector_fintech",
    "financial": "sector_fintech",
    "healthcare": "sector_health",
    "health": "sector_health",
    "agriculture": "sector_agriculture",
    "livestock": "sector_agriculture",
    "aquaculture": "sector_aquaculture",
    "energy": "sector_energy",
    "education": "sector_education",
    "manufacturing": "sector_manufacturing",
    "transport": "sector_transport",
    "logistics": "sector_transport",
    "construction": "sector_construction",
    "real estate": "sector_construction",
    "tourism": "sector_tourism",
    "retail": "sector_retail",
    "mining": "sector_mining",
    "extractives": "sector_mining",
    "media": "sector_media",
    "waste management": "sector_waste_management",
    "ict": "sector_ict",
    "technology": "sector_ict",
    "professional services": "sector_professional_services",
}

# Sectors that also get another sector's questions: aquaculture farms are farms
# (farmer income, land and water, food safety) with fish-specific questions on top.
_CATEGORY_EXTRAS: dict[str, tuple[str, ...]] = {
    "sector_aquaculture": ("sector_agriculture",),
}

AUTO_SECTOR = "auto"


def sector_category(sector: str | None) -> str | None:
    """Return the sector-specific DD category for *sector*, if any."""
    if not sector:
        return None
    from impact_vision.tools.impact.common import normalize_sector

    return _SECTOR_CATEGORY.get(normalize_sector(sector))


def sector_categories(sector: str | None) -> set[str]:
    """Every sector-specific DD category asked for *sector* (primary plus shared sets)."""
    primary = sector_category(sector)
    return _with_extras({primary}) if primary else set()


def _with_extras(categories: set[str]) -> set[str]:
    return categories.union(*(_CATEGORY_EXTRAS.get(c, ()) for c in categories))


def filter_questions_for_sector(
    questions: list[DDQuestion],
    sector: str | None,
    document_text: str = "",
) -> list[DDQuestion]:
    """Keep universal questions plus the sector-specific set for *sector*.

    Running all 51 sector-specific questions against every company made a pig
    farm's "key risk areas" read Fintech / Health / Mining and halved its DD
    coverage. When *sector* is ``"auto"`` or doesn't map to a sector set, the
    sector is inferred from the document text (zero or more sector sets kept).
    """
    wanted: set[str] = set()
    cats = sector_categories(sector) if sector and sector != AUTO_SECTOR else set()
    if cats:
        wanted |= cats
    elif document_text:
        wanted = _with_extras({c for c in _detect_relevant_categories(document_text) if c.startswith("sector_")})
    return [q for q in questions if not q.category.startswith("sector_") or q.category in wanted]


def analyze_document_coverage(
    document_text: str,
    questions: list[DDQuestion] | None = None,
    categories: list[str] | None = None,
    min_confidence: float = 0.3,
    sector: str | None = None,
) -> DDChecklistResult:
    """Analyze which DD questions are addressed in a document.

    Scans the document text for keyword matches against each question's
    keyword list. Questions with sufficient matches are considered 'addressed'.

    ``sector`` restricts sector-specific questions to the company's sector
    (``"auto"`` infers it from the text). ``None`` keeps every question.
    """
    if questions is None:
        questions = load_checklist()

    if sector is not None:
        questions = filter_questions_for_sector(questions, sector, document_text)

    if categories:
        cat_set = set(categories)
        questions = [q for q in questions if q.category in cat_set]

    fund_questions = [q for q in questions if q.ask == "fund"]
    questions = [q for q in questions if q.ask != "fund"]

    text_lower = document_text.lower()
    sentences = _rough_sentences(document_text, min_length=4)  # short bullets and headings count too

    addressed: list[DDQuestionMatch] = []
    unanswered: list[DDQuestion] = []
    mentioned: list[DDQuestionMatch] = []

    for q in questions:
        matched_kw: list[str] = []
        terms_in: dict[int, set[str]] = {}  # sentence index -> the question's terms it contains
        snippets: list[str] = []

        for kw in q.keywords:
            kw_lower = kw.lower().strip()
            if not kw_lower:
                continue
            match = None
            pattern = None
            for pattern in _keyword_patterns(kw_lower):
                match = pattern.search(text_lower)
                if match:
                    break
            if not match or pattern is None:
                continue
            matched_kw.append(kw)
            for i, sent in enumerate(sentences):
                if not pattern.search(sent.lower()):
                    continue
                terms_in.setdefault(i, set()).add(kw_lower)
                if len(sent) > 30:
                    snippet = sent.strip()[:200]
                    if snippet not in snippets:
                        snippets.append(snippet)
            # Fallback: if no full sentence matched (e.g. very short sentences),
            # take a +/-200 char window around the first hit so evidence-level
            # detection still has context to look at.
            if not snippets:
                start = max(0, match.start() - 200)
                end = min(len(text_lower), match.end() + 200)
                snippets.append(text_lower[start:end].strip()[:400])

        if not matched_kw:
            unanswered.append(q)
            continue

        # Ratio of keywords hit, plus partial credit per hit: questions carry
        # 5-7 alternative keywords, so a single relevant hit used to score
        # 0.25 and never count — a clear solar pitch scored 0% DD coverage.
        hits = len(matched_kw)
        confidence = min(1.0, hits / max(len(q.keywords), 1) * 1.5 + 0.15 * min(hits, 2))
        specific = {k for k in matched_kw if k.lower().strip() not in _GENERIC_KEYWORDS}
        on_topic = bool(specific) or any(len(terms) >= 2 for terms in terms_in.values())
        # Quote the passage that says most about the question first.
        best = sorted(terms_in, key=lambda i: (-len(terms_in[i] & {k.lower().strip() for k in specific}),
                                               -len(terms_in[i]), i))
        quotes = [sentences[i][:200] for i in best]
        ev_level = _assess_evidence_level(snippets)
        hit = DDQuestionMatch(
            question=q,
            matched_keywords=matched_kw,
            confidence=round(confidence, 2),
            relevant_text_snippets=(quotes or snippets)[:3],
            evidence_level=ev_level,
            evidence_label=EVIDENCE_LEVELS.get(ev_level, ""),
        )
        if confidence >= min_confidence and on_topic:
            addressed.append(hit)
        else:
            mentioned.append(hit)
            unanswered.append(q)

    total = len(questions)
    coverage = round(len(addressed) / total * 100, 1) if total > 0 else 0.0
    high_gaps = [q for q in unanswered if q.priority == "high"]
    avg_ev = round(sum(a.evidence_level for a in addressed) / len(addressed), 1) if addressed else 0.0

    return DDChecklistResult(
        total_questions=total,
        addressed=addressed,
        unanswered=unanswered,
        mentioned=mentioned,
        fund_questions=fund_questions,
        coverage_pct=coverage,
        high_priority_gaps=high_gaps,
        avg_evidence_level=avg_ev,
    )


_PLAN_KIND_CATEGORIES: dict[str, tuple[str, ...]] = {
    "quantify": ("how_much_scale", "what_outcomes"),
    "measure_depth": ("what_outcomes", "stakeholder_voice"),
    "comparison": ("contribution", "theory_of_change"),
    "verify_reach": ("measurement_systems", "how_much_scale"),
    "back_figures": ("measurement_systems", "how_much_scale"),
    "negative_control": ("negative_impact", "risk"),
    "core_metrics": ("measurement_systems",),
    "conflict": ("measurement_systems",),
}


def select_questions_for_document(
    document_text: str,
    max_questions: int = 15,
    focus_categories: list[str] | None = None,
    *,
    plan: list[dict] | None = None,
    sector: str | None = None,
) -> list[DDQuestion]:
    """Select the most relevant unanswered DD questions for a document.

    Prioritizes high-priority questions and questions from categories
    that appear relevant to the document content. When ``plan`` (an
    ``expected_impact['evidence_plan']`` list) is supplied, questions that
    directly address open verdict-moving evidence gaps sort to the top (F6).
    """
    result = analyze_document_coverage(
        document_text, categories=focus_categories, sector=sector
    )

    relevance_categories = _detect_relevant_categories(document_text)
    plan_boost_by_cat: dict[str, float] = {}
    if plan:
        sec_cat = sector_category(sector) if sector else None
        for idx, item in enumerate(plan):
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "")
            weight = 6.0 if idx == 0 else 4.5 if idx == 1 else 3.5
            cats = list(_PLAN_KIND_CATEGORIES.get(kind, ()))
            if kind == "core_metrics" and sec_cat:
                cats.append(sec_cat)
            for c in cats:
                plan_boost_by_cat[c] = max(plan_boost_by_cat.get(c, 0.0), weight)

    scored: list[tuple[float, DDQuestion]] = []
    for q in result.unanswered:
        score = 0.0
        if q.priority == "high":
            score += 3.0
        elif q.priority == "medium":
            score += 1.0

        if q.category in relevance_categories:
            score += 2.0

        if q.dimension:
            score += 0.5

        if q.phase == "screening":
            score += 1.0

        if q.category in plan_boost_by_cat:
            score += plan_boost_by_cat[q.category]

        scored.append((score, q))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [q for _, q in scored[:max_questions]]


def _detect_relevant_categories(text: str) -> set[str]:
    """Detect which DD categories are most relevant to the document."""
    text_lower = text.lower()
    cat_keywords = {
        "impact_thesis": ["impact", "mission", "social", "environmental", "problem", "solution"],
        "theory_of_change": ["theory of change", "logic model", "pathway", "mechanism"],
        "what_outcomes": ["outcome", "result", "output", "change", "improvement"],
        "who_stakeholders": ["beneficiar", "stakeholder", "customer", "community", "target population"],
        "how_much_scale": ["scale", "reach", "number of", "growth", "users"],
        "contribution": ["additionality", "unique", "counterfactual", "alternative"],
        "risk": ["risk", "challenge", "barrier", "mitigation"],
        "measurement_systems": ["measurement", "metric", "kpi", "data", "monitoring"],
        "governance_esg": ["governance", "board", "esg", "diversity", "policy"],
        "sdg_alignment": ["sdg", "sustainable development", "united nations", "global goals"],
        "negative_impact": ["negative", "harm", "unintended"],
        "exit_sustainability": ["exit", "sustainability", "long-term"],
        "financial_sustainability": ["revenue", "profit", "unit economics", "business model", "financial"],
        "team_capability": ["founder", "team", "leadership", "experience", "ceo"],
        "market_context": ["market", "competitive", "regulatory", "demand", "tam"],
        "product_design": ["product", "design", "user", "safety", "privacy", "pricing"],
        "supply_chain": ["supply chain", "supplier", "sourcing", "labor"],
        "stakeholder_voice": ["feedback", "voice", "survey", "engagement", "participat"],
        "investor_alignment": ["investor", "fund", "portfolio", "covenant", "mandate"],
        "sector_fintech": ["fintech", "microfinance", "lending", "loan", "banking", "payment", "credit"],
        "sector_health": ["health", "medical", "clinic", "patient", "pharmaceutical", "telemedicine"],
        "sector_agriculture": [
            "agriculture", "farming", "farm", "smallholder", "crop", "livestock", "agri",
            "pig", "poultry", "cattle", "dairy", "harvest",
        ],
        "sector_aquaculture": [
            "aquaculture", "fish farm", "fishmeal", "fingerling", "hatchery", "shrimp", "pond",
            "bait fish", "mandarin fish", "tilapia", "salmon", "fisheries",
        ],
        "sector_energy": ["solar", "renewable", "energy access", "off-grid", "clean energy", "battery"],
        "sector_education": ["education", "edtech", "school", "learning", "student", "teacher", "curriculum"],
    }
    relevant = set()
    for cat, keywords in cat_keywords.items():
        hits = sum(1 for kw in keywords if kw in text_lower)
        if hits >= 2:
            relevant.add(cat)
    return relevant


# NESTA Standards of Evidence, the same ladder as ``ImpactClaim.evidence_strength``
# and ``data/methodology/v2.yaml`` (``evidence_levels``):
#   1 an account of what you do          2 data showing change
#   3 causality shown with a comparison  4 independent replication / evaluation
#   5 manualised and replicated at scale
# An RCT is level 3 (it shows causality once); monitoring words such as "KPI" or
# "tracked" and output counts such as "served" describe activity, which is level 1.
_LEVEL5_SIGNALS = ("replicated at scale", "manualised", "manualized", "multiple independent replications")
_LEVEL4_SIGNALS = (
    "independent evaluation", "independently evaluated", "external evaluation", "independent replication",
    "independently replicated", "replication study",
)
_LEVEL3_SIGNALS = (
    "rct", "randomized controlled", "randomised controlled", "causal attribution", "counterfactual analysis",
    "experimental design", "quasi-experimental", "comparison group", "control group", "matched sample",
    "diff-in-diff", "difference-in-differences",
)
_LEVEL2_SIGNALS = (
    "pre-post", "before and after", "baseline", "survey data", "measured outcome", "year-over-year",
    "longitudinal", "panel data", "cohort study", "benchmark study",
)


def _signal_in_text(text: str, signal: str) -> bool:
    """Word-boundary aware substring check.

    Avoids false positives like 'served' matching 'observed'.
    """
    import re
    return bool(re.search(r"\b" + re.escape(signal) + r"\b", text))


def _assess_evidence_level(snippets: list[str], full_text: str | None = None) -> int:
    """Assess NESTA Standards of Evidence level (1-5) based on snippet signals.

    IMPORTANT: this only inspects the matched snippets (not the full document) so
    that an unrelated mention of e.g. 'RCT' does not promote every addressed
    question to level 3. The `full_text` parameter is kept for API compatibility
    but is intentionally not consulted.
    """
    combined = " ".join(snippets).lower()
    if not combined.strip():
        return 1

    from impact_vision.impact.negation import asserts_phrase

    # Highest level first; a denied or merely planned study ("no control group yet") does not count.
    for level, signals in ((5, _LEVEL5_SIGNALS), (4, _LEVEL4_SIGNALS), (3, _LEVEL3_SIGNALS), (2, _LEVEL2_SIGNALS)):
        if any(asserts_phrase(signal, combined, word_boundary=True) for signal in signals):
            return level
    return 1


def _rough_sentences(text: str, min_length: int = 21) -> list[str]:
    """Split text into rough sentence-like chunks; a decimal point ("1.8 GWh") does not end one."""
    parts = re.split(r"[.!?]+(?=\s|$)|[。！？]|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) >= min_length]
