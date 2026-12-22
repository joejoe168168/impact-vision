"""Exclusion screening on a company's own documents.

``data/exclusion_criteria.yaml`` lists activities most impact funds will not
finance (controversial weapons, fossil fuels, tobacco, UN Global Compact
violations, …). :func:`screen_exclusions` reads the text sentence by sentence
and sorts every keyword it finds into one of two kinds:

* **involvement** — the company says it does the thing ("we also operate a
  coal mining subsidiary"). A *mandatory* category with an involvement hit
  fails the screen.
* **mention** — the keyword appears, but the sentence denies it, guards
  against it or replaces it ("we do not finance coal mining", "anti-bribery
  training", "replacing kerosene and petroleum lamps", "forced labour risk in
  the supply chain: we audit suppliers"). A mention never fails the screen; it
  is listed as something to ask about.

Naming a harm is not committing it, and a deck that discusses its risks openly
must not be punished for that. When the sentence is ambiguous the hit is a
mention.

A category's ``keywords`` name an activity ("coal mining"). Its ``activities``
name a thing ("coal", 煤礦), which counts as involvement only when the same
clause says the company owns, operates, produces, sells or finances it, earns
revenue from it, or is a producer of it. Denials are read clause by clause, in
English and in Chinese. A plan ("we will build a casino") is a mention.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Iterable

import yaml

from impact_vision.impact._paths import data_path
from impact_vision.impact.negation import asserted

_SENTENCE = re.compile(r"(?<=[.!?;])\s+|(?<=[。！？；])\s*|\n+")

_WINDOW = 300

# ---------------------------------------------------------------- English rules
_VERB_EN = re.compile(
    r"(?<![\w-])(?:"
    r"own(?:s|ing)?|operat(?:e|es|ing)|run(?:s|ning)?|manag(?:e|es|ing)|min(?:e|es|ing)|extract(?:s|ing)?|"
    r"drill(?:s|ing)?(?:\s+for)?|explor(?:e|es|ing)(?:\s+for)?|produc(?:e|es|ing)|manufactur(?:e|es|ing)|mak(?:e|es|ing)|"
    r"refin(?:e|es|ing)|process(?:es|ing)?|grow(?:s|ing)?|cultivat(?:e|es|ing)|sell(?:s|ing)?|"
    r"distribut(?:e|es|ing)|suppl(?:y|ies|ying)|trad(?:e|es|ing)(?:\s+in)?|export(?:s|ing)?|import(?:s|ing)?|"
    r"market(?:s|ing)?|build(?:s|ing)?|built|construct(?:s|ed|ing)?|develop(?:s|ed|ing)?|acquir(?:e|es|ed|ing)|"
    r"open(?:s|ed|ing)?|launch(?:es|ed|ing)?|financ(?:e|es|ed|ing)|fund(?:s|ed|ing)?|"
    r"invest(?:s|ed|ing)?\s+in|lend(?:s|ing)?\s+to|lent\s+to|(?:provid\w+\s+)?loans\s+to|engag(?:e|es|ed|ing)\s+in|"
    r"(?:has|have)\s+(?:\w+\s+)?(?:owned|operated|run|mined|extracted|produced|manufactured|sold)|"
    r"(?:stakes?|shares?|interests?)\s+in"
    r")(?![\w-])", re.IGNORECASE)
# "Revenue comes from coal", "60% of our sales are from tobacco".
_REVENUE_EN = re.compile(
    r"\b(?:revenues?|income|turnover|sales|profits?|earnings)\s+"
    r"(?:(?:is|are|was|were|comes?|came|mainly|mostly|largely|primarily|partly|derived|generated|earned)\s+)*(?:from|by)\b",
    re.IGNORECASE)
# "We are a coal producer": only with a trade named after the noun.
_IS_A_EN = re.compile(r"\b(?:we|it|(?:company|group|subsidiary|firm|business))\s+(?:is|are)\s+(?:also\s+)?(?:an?|the)\b",
                      re.IGNORECASE)
_TRADE_EN = re.compile(
    r"^(?:\s+(?:mine|mining|power|plant|station|products?))*\s+"
    r"(?:producers?|miners?|mining\s+(?:company|group|business)|traders?|suppliers?|operators?|company|business|group|"
    r"manufacturers?|makers?|retailers?|distributors?|exporters?|growers?)\b", re.IGNORECASE)
_OUR_EN = re.compile(r"(?<![\w-])our(?:\s+[\w-]+)?(?=\s)", re.IGNORECASE)
_OUR_ASSET_EN = re.compile(
    r"^(?:\s+power)?\s+(?:mines?|mining|plants?|(?:power\s+)?stations?|fields?|wells?|refiner(?:y|ies)|operations?|business|"
    r"brands?|products?|factor(?:y|ies)|farms?|plantations?|shops?|sales|assets?|trading)\b", re.IGNORECASE)
_BY_US_EN = re.compile(r"^(?:\s+[\w-]+){0,3}?\s+(?:is|are)\s+(?:\w+\s+)?(?:owned|operated|run|financed|produced|made|sold)"
                       r"(?:\s+and\s+\w+)?\s+by\s+(?:us|our|the\s+(?:company|group))\b"
                       r"|^(?:\s+\w+){0,2}?\s+(?:(?:that|which)\s+)?we\s+(?:own|operate|run|manage|finance|sell|produce)\b",
                       re.IGNORECASE)
# Words that show the noun is not the verb's object ("solar for coal miners").
_GAP_BLOCK_EN = re.compile(
    r"[;:()]|\b(?:to|for|near|nearby|from|with|at|against|than|that|which|who|whose|where|when|while|because|as|so|how|by|"
    r"on|onto|over|into|about|beside|around|next|after|before|between|like|unlike|under|off|"
    r"former|old|disused|abandoned|closed|reclaimed|repurposed|converted|exhausted|depleted|"
    r"retir\w*|closure|closing|clos(?:e|es)|decommission\w*|rehabilitat\w*|restor\w*|clean(?:ing)?\s+up|has|have|is|are|was|were|"
    r"obsolete|undercut\w*|outcompet\w*|compet\w*)\b", re.IGNORECASE)
# What the noun phrase may continue with before the tail is checked.
_COMPOUND_EN = re.compile(r"^(?:\s+(?:mines?|mining|power|plants?|(?:power\s+)?stations?|fields?|assets?|projects?|products?)\b)*",
                          re.IGNORECASE)
_TAIL_BLOCK_EN = re.compile(
    r"^(?:-(?:free|to|dependent|reliant|affected|impacted)\b|['\u2019]|\s+(?:"
    r"jelly|lamps?|lanterns?|miners?|workers?|smokers?|users?|communit\w+|famil\w+|regions?|towns?|villages?|"
    r"ash|tar|methane|cookers?|heaters?|burners?|appliances?|boilers?|stoves?|generators?|engines?|vehicles?|"
    r"substitut\w+|alternativ\w+|replac\w+|phase|retire\w*|clos\w+|decommission\w*|rehabilitat\w*|reclam\w+|"
    r"software|sensors?|detect\w+|safety|control|cessation|addiction|awareness|prevention|treatment|"
    r"prices?|emissions?|consumption|use|obsolete|unnecessary|redundant)\b)", re.IGNORECASE)
# "We sell solar lamps and coal is dear": the noun starts its own clause.
_OWN_CLAUSE_EN = re.compile(r"^\s+(?:is|are|was|were|has|have|had)\b", re.IGNORECASE)
# The clause the verb belongs to starts after the last of these.
_CLAUSE_EN = re.compile(
    r"[.;:!?\u2014\u2013]|\b(?:but|however|although|though|whereas|while)\b"
    r"|(?:,\s*|\band\s+)(?=(?:the|our|its|it|they|this)\b)|(?<![\w-])(?=we\b)", re.IGNORECASE)
_NOT_EN = re.compile(
    r"\b(?:no(?!\s+(?:fewer|less)\b)|not(?!\s+(?:only|just|merely)\b)|never|without|neither|nor|cannot|\w+n['\u2019]t|"
    r"refus\w+|declin\w+|oppos\w+|reject\w*|exclud\w+|exclusions?|prohibit\w*|ban(?:s|ned)?|bar(?:s|red)?|"
    r"prevent\w*|avoid\w*|restrict\w*|screen(?:s|ed|ing)?|replac\w+|displac\w+|substitut\w+|eliminat\w+|combat\w*|"
    r"instead\s+of|rather\s+than|alternatives?\s+to|phas\w+\s+out|away\s+from|"
    r"stop(?:s|ped|ping)?|quit\w*|ceas\w+|end(?:s|ed|ing)?|divest\w*|exit(?:s|ed|ing)?|sold|former(?:ly)?|previously|"
    r"used\s+to|will(?!\s+(?:continue|keep)\b)|would|could|might|plan(?:s|ned|ning)?\s+to|intend\w*\s+to|if)\b",
    re.IGNORECASE)
_THIRD_PARTY_EN = re.compile(
    r"\b(?:customers?|clients?|competitors?|rivals?|incumbents?|neighbou?rs?|utilit(?:y|ies)|governments?|state|count(?:y|ies)|"
    r"villagers?|residents?|households?|farmers?|others|they|people|cities|countries)\s+(?:(?:who|that|which)\s+)?"
    r"(?:\w+\s+){0,2}$", re.IGNORECASE)
_FINANCED_EN = re.compile(
    r"\b(?:lend\w*|loans?|financ\w+|invest\w*|fund(?:s|ed|ing)?)\s+(?:\w+\s+){0,4}(?:who|that|which)\s+$", re.IGNORECASE)
_AFTER_EN = re.compile(
    r"^(?:(?!\band\b|\bbut\b|\bwhile\b)[^.;:,]){0,50}?\b(?:switch\w*|transition\w*|convert\w*|quit\w*|diversif\w+|"
    r"replac\w+|phas\w+\s+out|being\s+closed|to\s+be\s+closed|obsolete|unnecessary)\b", re.IGNORECASE)

# ---------------------------------------------------------------- Chinese rules
_VERB_ZH = re.compile(
    r"經營|经营|營運|营运|運營|运营|擁有|拥有|持有|開採|开采|採掘|采掘|勘探|開發|开发|生產|生产|製造|制造|銷售|销售|出售|"
    r"售賣|售卖|分銷|分销|經銷|经销|供應|供应|建設|建设|建造|興建|兴建|收購|收购|投資|投资|從事|从事|融資|融资|貸款(?:予|給)|"
    r"贷款(?:予|给)|主營|主营|出口|進口|进口|批發|批发|種植|种植|加工|冶煉|提煉|提炼|開設|开设|旗下|"
    r"(?:我們|我们|本公司|公司|集團|集团)的|(?:收入|營收|营收|利潤|利润)[^，。；！？,;]{0,6}(?:來自|来自|源自)")
_ROLE_ZH = re.compile(
    r"^[^，。；！？,;]{0,6}?(?:(?:業務|业务|生意)|(?:是|為|为)?(?:我們|我们|本公司|公司|集團|集团)?的?(?:主要|核心)(?:的)?(?:收入|業務|业务)|"
    r"[佔占][^，。；！？,;]{0,8}(?:收入|營收|营收))")
_GAP_BLOCK_ZH = re.compile(
    r"[，。；！？,;!?：:]|供(?!應|应)|為|为|向|給|给|予|附近|周邊|周边|客戶|客户|居民|工人|替|代|前|舊|旧|廢棄|废弃|減|减|轉|转|的(?:太陽能|太阳能)")
_AFTER_ZH = re.compile(
    r"^[^，。；！？,;]{0,6}?(?:礦工|矿工|工人|社區|社区|農戶轉|农户转|替代|取代|轉型|转型|關閉|关闭|退役|淘汰|污染|風險|风险|安全|"
    r"價格|价格|戒|依賴|依赖|排放)")
_NOT_ZH = re.compile(
    r"不(?![僅仅只但單单同斷断])|沒有|没有|尚未|從未|从未|未(?![來来])|無(?![論錫煙])|无(?![论锡烟])|非(?![洲常])|禁|拒|排除|"
    r"避免|減少|减少|淘汰|退出|關閉|关闭|停止|剝離|剥离|取代|替代|曾|計劃|计划|將會|将会|打算|擬|拟|預計|预计|如果")
_THIRD_PARTY_ZH = re.compile(
    r"(?<![向為为給给對对在地])(?:(?:當地|当地)?(?:客戶|客户|競爭對手|竞争对手|政府|居民|村民|農戶|农户|鄰國|邻国)|當地|当地)")


@lru_cache(maxsize=1)
def _config() -> dict[str, Any]:
    path = data_path("exclusion_criteria.yaml")
    doc: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    doc = doc or {}
    guards = [re.compile(p, re.IGNORECASE) for p in doc.get("guard_patterns") or []]
    categories = doc.get("categories") or {}
    activities = {}
    for category_id, cat in categories.items():
        en, zh = cat.get("activities") or [], cat.get("activities_zh") or []
        activities[category_id] = (
            re.compile(rf"(?<![\w-])(?:{'|'.join(en)})(?!\w)", re.IGNORECASE) if en else None,
            re.compile("|".join(zh)) if zh else None,
        )
    return {"categories": categories, "guards": guards, "activities": activities}


def criteria() -> dict[str, dict[str, Any]]:
    """The exclusion categories (id → label, keywords, severity, …)."""
    categories: dict[str, dict[str, Any]] = _config()["categories"]
    return categories


def clear_cache() -> None:
    _config.cache_clear()


def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    # "labor" also matches "labour"; a trailing plural is the same keyword.
    body = re.escape(keyword.lower()).replace("labor", "labou?r")
    return re.compile(rf"(?<![\w-]){body}s?(?![\w-])", re.IGNORECASE)


def _denied_en(sentence: str, verb_start: int, noun_start: int) -> bool:
    """True when the clause up to the noun denies, ends, replaces or only plans the activity."""
    start = max((m.end() for m in _CLAUSE_EN.finditer(sentence, 0, verb_start)), default=0)
    # "We have no debt and operate a coal mine": the negation stops at "and", unless
    # it governs a pair of verbs ("we do not own and operate …").
    joined = re.search(r"([\w-]+)\s*,?\s+and\s+(?:also\s+)?$", sentence[start:verb_start], re.IGNORECASE)
    if joined and not _VERB_EN.fullmatch(joined.group(1)):
        start = verb_start
    return bool(_NOT_EN.search(sentence, start, noun_start))


def _third_party_en(before: str) -> bool:
    """Someone else is the subject. A borrower or investee is not someone else."""
    return bool(_THIRD_PARTY_EN.search(before)) and not _FINANCED_EN.search(before)


def _involved_en(sentence: str, noun_start: int, noun_end: int) -> bool:
    noun, rest = sentence[noun_start:noun_end], sentence[noun_end:]
    tail = rest[_COMPOUND_EN.match(rest).end():]  # type: ignore[union-attr]
    by_us = _BY_US_EN.match(rest)
    if by_us:
        return not _denied_en(sentence, noun_start, noun_start)
    is_trade = _TRADE_EN.match(rest)
    if _AFTER_EN.match(rest) or (_TAIL_BLOCK_EN.match(tail) and not is_trade):
        return False
    candidates = [(m, "verb") for m in _VERB_EN.finditer(sentence, 0, noun_start)]
    candidates += [(m, "verb") for m in _REVENUE_EN.finditer(sentence, 0, noun_start)]
    candidates += [(m, "trade") for m in _IS_A_EN.finditer(sentence, 0, noun_start) if is_trade]
    if _OUR_ASSET_EN.match(rest) or re.search(r"(?:ies|y|casinos?|fields?|wells?)$", noun, re.IGNORECASE):
        candidates += [(m, "our") for m in _OUR_EN.finditer(sentence, 0, noun_start)]
    for verb, kind in candidates:
        gap = sentence[verb.end():noun_start]
        if gap[:1].isalnum() or len(gap.split()) > (0 if kind == "our" else 7) or _GAP_BLOCK_EN.search(gap):
            continue
        if kind == "verb" and (_TAIL_BLOCK_EN.match(tail) or _OWN_CLAUSE_EN.match(tail)):
            continue
        if not _denied_en(sentence, verb.start(), noun_start) and not _third_party_en(sentence[:verb.start()]):
            return True
    return False


def _involved_zh(sentence: str, noun_start: int, noun_end: int) -> bool:
    rest = sentence[noun_end:]
    clause_start = max((m.end() for m in re.finditer(r"[，。；！？,;!?]", sentence[:noun_start])), default=0)
    before = sentence[clause_start:noun_start]
    if _AFTER_ZH.match(rest) or _NOT_ZH.search(before) or _THIRD_PARTY_ZH.search(before):
        return False
    if _ROLE_ZH.match(rest) and not _GAP_BLOCK_ZH.search(before) and not _THIRD_PARTY_ZH.search(rest):
        return True
    return any(len(gap) <= 16 and not _GAP_BLOCK_ZH.search(gap)
               for gap in (before[m.end():] for m in _VERB_ZH.finditer(before)))


def screen_exclusions(text: str, *, severities: Iterable[str] = ("mandatory", "common", "watch")) -> dict[str, Any]:
    """Screen *text*. ``passed`` is False only for involvement in a mandatory category."""
    cfg = _config()
    wanted = set(severities)
    sentences = [s.strip(" -•*\t") for s in _SENTENCE.split(text or "") if s.strip()]
    hits: list[dict[str, Any]] = []
    for category_id, cat in cfg["categories"].items():
        severity = str(cat.get("severity", "common"))
        if severity not in wanted:
            continue
        found: dict[str, dict[str, Any]] = {}
        for keyword in cat.get("keywords") or []:
            pattern = _keyword_pattern(str(keyword))
            for sentence in sentences:
                for match in pattern.finditer(sentence):
                    guarded = any(g.search(sentence) for g in cfg["guards"])
                    # A bare heading ("Over-indebtedness;") names a topic; it states nothing.
                    states_something = len(sentence.split()) >= 4
                    involved = (cat.get("self_declared", True) and not guarded and states_something
                                and asserted(sentence.replace("\u2019", "'"), match.start(), match.end()))
                    kind = "involvement" if involved else "mention"
                    best = found.get("hit")
                    if best is None or (kind == "involvement" and best["kind"] == "mention"):
                        found["hit"] = {"keyword": str(keyword), "kind": kind,
                                        "sentence": sentence if len(sentence) <= 220 else sentence[:217] + "…"}
        for pattern, involved_in in zip(cfg["activities"][category_id], (_involved_en, _involved_zh), strict=True):
            for sentence in sentences if pattern else []:
                for match in pattern.finditer(sentence):
                    if found.get("hit", {}).get("kind") == "involvement":
                        break
                    # Only nearby words matter; a page without full stops stays cheap to read.
                    offset = max(0, match.start() - _WINDOW)
                    window = sentence[offset:match.end() + _WINDOW].replace("\u2019", "'")
                    involved = involved_in(window, match.start() - offset, match.end() - offset)
                    if not involved and (found or _TAIL_BLOCK_EN.match(sentence[match.end():])):
                        continue            # already listed, or another thing ("petroleum jelly", "coal-free")
                    found["hit"] = {"keyword": match.group(), "kind": "involvement" if involved else "mention",
                                    "sentence": sentence if len(sentence) <= 220 else sentence[:217] + "…"}
        if found:
            hits.append({"category": category_id, "label": cat.get("label", category_id), "severity": severity,
                         "sfdr_pai": cat.get("sfdr_pai", ""), "description": cat.get("description", ""),
                         **found["hit"]})
    failures = [h for h in hits if h["kind"] == "involvement" and h["severity"] == "mandatory"]
    order = {"mandatory": 0, "common": 1, "watch": 2}
    hits.sort(key=lambda h: (h["kind"] != "involvement", order.get(h["severity"], 3), h["label"]))
    return {
        "passed": not failures,
        "failures": failures,
        "questions": [h for h in hits if h not in failures],
        "hits": hits,
        "categories_screened": len([c for c in cfg["categories"].values()
                                    if str(c.get("severity", "common")) in wanted]),
    }


__all__ = ["clear_cache", "criteria", "screen_exclusions"]
