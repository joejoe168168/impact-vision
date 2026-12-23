"""What role does a number play in its sentence? (methodology 2.4.0)

A count is only evidence of impact when the sentence says the company *did*
it, *for the people it serves*. The same number can also be a target, the
size of the problem, a denial, the company's own payroll or a harm. Each
function here answers one of those questions for the shared readers in
``expected_impact``, ``claim_metric_mapper`` and the regex extractor, so the
three cannot disagree. Rules are textual cues for review, not proof.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------- targets

# These words make a statement forward-looking whatever else the sentence says.
_MODAL = re.compile(
    r"\b(?:will|shall|aims?\s+(?:to|for)|aiming\s+(?:to|for)|plans?\s+to|(?:planned|planning)(?=\s+(?:to\b|reach\b|"
    r"coverage\b|impact\b|outcomes?\b|\d))|intends?(?:\s+to)?|intending\s+to|targeting|targeted|hopes?\s+to|"
    r"(?:company|programme|program|project|platform|fund|business|we)\s+targets?|target\s+(?:of|is|to)|"
    r"commit(?:s|ted)?\s+to|expects?|expected\s+to|projected|projections?|forecasts?|forecasted|"
    r"by\s+(?:the\s+end\s+of\s+)?(?:year|month|phase)\s+\d+|by\s+(?:Y|FY|M)\d{1,2}|"
    r"(?:over\s+the\s+|in\s+the\s+)?next\s+(?:\d+|two|three|four|five|ten|few|several)\s+(?:years|months)|"
    r"over\s+the\s+next|within\s+(?:\d+|one|two|three|four|five|ten)\s+years?)\b"
    r"|\byear\s+\d{1,2}\s*[:：]|目標|目标|未來|未来|預計|预计|力爭|力争|(?<![本該该此])(?:計劃|计划)(?!\s*(?:已|的|於|于))|擬|拟(?!定)|打算|將(?:會|于|於)|将(?:会|于)|"
    r"到\s*20\d\d\s*年|第[一二三四五1-5]\s*年", re.I)
# These are ordinary nouns too ("our insurance plans reached 3,000 customers").
_NOUN_CUE = re.compile(r"\b(?:targets?|aims?|plans?|goals?|by\s+20\d\d)\b", re.I)
_DONE = re.compile(
    r"\b(?:served|reached|trained|supported|connected|enrolled|treated|provided|helped|delivered|employed|"
    r"achieved|exceed(?:ed|ing)|surpass(?:ed|ing)|outperform(?:ed|ing)|met|meeting|beat(?:ing)?|had|installed|sold|"
    r"distributed|benefited|graduated|vaccinated|housed|financed|disbursed|avoided|generated|saved)\b"
    r"|已(?:經|经)?(?!\s*(?:計劃|计划))|累計|累计|完成|達到了|达到了", re.I)
# "served 5,000, exceeding our forecast": the forecast is the yardstick, 5,000 is the result.
_AGAINST_PLAN = re.compile(
    r"\b(?:exceed(?:ed|ing)|surpass(?:ed|ing)|outperform(?:ed|ing)|met|meeting|beat(?:ing)?|above|ahead\s+of|"
    r"against|versus|vs\.?|compared\s+(?:to|with)|short\s+of|below|missed|missing)\s+(?:(?:our|the|its|their|a|an|"
    r"original|annual|year-end|full-year|20\d\d|stated|initial)\s+){0,3}"
    r"(?:targets?|goals?|plans?|forecasts?|projections?|expectations?)\b", re.I)
_MIXED_SPLIT = re.compile(
    r"(?:\s*[;；]\s*|\s*[,，]\s*(?:and|but|while)?\s*|\s+(?:and|but|while)\s+|[，；]\s*(?:並|并|而)?)"
    r"(?=(?:(?:we|the\s+company|it|they)\s+)?(?:now\s+|also\s+)?(?:will|shall|aims?|plans?|targets?|targeting|intends?|"
    r"expects?|hopes?|forecasts?)\b|(?:我們|我们|公司)?\s*(?:計劃|计划|擬|拟|目標|目标|預計|预计|力爭|力争|將|将))", re.I)


def is_forward_looking(sentence: str) -> bool:
    """True when the figures in *sentence* are intentions, not completed results."""
    text = _AGAINST_PLAN.sub(" ", sentence or "")
    if _MODAL.search(text):
        return True
    return bool(_NOUN_CUE.search(text)) and not _DONE.search(sentence)


def split_result_from_plan(sentence: str) -> list[str]:
    """"We served 4,000 in 2024 and will serve 60,000 by 2028" → the result and the plan.

    Returns the sentence unchanged unless one part is a result and the next a plan.
    Every part is a verbatim substring, so it still traces to the source.
    """
    for m in _MIXED_SPLIT.finditer(sentence):
        head, tail = sentence[:m.start()].strip(), sentence[m.end():].strip()
        if (head and tail and re.search(r"\d|[一二三四五六七八九十百千萬万]", head)
                and _DONE.search(head) and not is_forward_looking(head)):
            return [head, tail]
    return [sentence]


# --------------------------------------------------------------------------- workforce

_EMPLOY = re.compile(
    r"\b(?:employ(?:s|ed|ing)?|hired?|hires|hiring|staff(?:ed)?|employees|workforce|headcount|payroll|"
    r"team\s+(?:of|has|includes?|comprises)|our\s+team|board|directors|managers)\b"
    r"|員工|员工|僱員|雇員|雇员|僱用|雇用|聘用|團隊|团队", re.I)
_SERVE = re.compile(
    r"\b(?:serv(?:e|es|ed|ing)|reach(?:es|ed|ing)?|train(?:s|ed|ing)?|support(?:s|ed|ing)?|treat(?:s|ed|ing)?|"
    r"help(?:s|ed|ing)?|connect(?:s|ed|ing)?|teach(?:es|ing)?|taught|enrol(?:s|led|ling)?|provid(?:e|es|ed|ing)|"
    r"lend(?:s|ing)?|benefit(?:s|ed|ing)?|visit(?:s|ed|ing)?|deliver(?:s|ed|ing)?|care(?:s|d)?\s+for)\b"
    r"|服務|服务|培訓|培训|惠及|幫助|帮助|支持|覆蓋|覆盖", re.I)
_ON_STAFF_AFTER = re.compile(
    r"^\s*(?:(?:are|is|work|working|sit)\s+)?(?:on|in|among|of)\s+(?:our|the|its)\s+(?:\w+\s+)?"
    r"(?:staff|team|workforce|payroll|board|management|employees)\b"
    r"|^\s+(?:employees|staff|workers|managers|directors|engineers)\b", re.I)
# When the jobs themselves are the impact, the people employed are the people served.
_JOBS_ARE_IMPACT = re.compile(
    r"\b(?:formerly|previously\s+(?:unemployed|homeless|incarcerated)|refugees?|disab(?:led|ilit(?:y|ies))|"
    r"ex-offenders?|disadvantaged|marginali[sz]ed|vulnerable|survivors?|unemployed|low-income|rural|villages?|"
    r"artisans?|at-risk|living\s+wage|job\s+creation|jobs?\s+(?:created|for)|created?\s+(?:[\d,]+\s+)?jobs?|"
    r"livelihoods?|work\s+integration)\b|弱勢|弱势|殘疾|残疾|殘障|残障|失業|失业|難民|难民", re.I)


def is_own_workforce(text: str, start: int, end: int) -> bool:
    """Is the count at ``text[start:end]`` the company's own staff, not people it serves?

    "We employ 180 staff, including 85 women" is headcount. Social enterprises
    whose jobs are the intervention ("we employ 200 refugees") still count.
    """
    if _JOBS_ARE_IMPACT.search(text):
        return False
    if _ON_STAFF_AFTER.search(text[end:end + 60]):
        return True
    before = text[:start]
    cue = None
    for cue in _EMPLOY.finditer(before):
        pass
    return bool(cue and not _SERVE.search(before[cue.end():]))


_FINANCIAL = re.compile(
    r"\b(?:revenues?|turnover|ebitda|gross\s+margin|net\s+profit|profits?|valuation|arr|mrr|portfolio\s+at\s+risk|par\s?30|"
    r"burn\s+rate|cash\s+flow)\b|營收|营收|利潤|利润", re.I)


def cited_metric_ids(text: str) -> set[str]:
    """IRIS+ IDs the document names, with or without a value."""
    return set(re.findall(r"\b(?:OI|PI|OD|PD|FP)\d{4}\b", text))


_REACHED_AMOUNT = re.compile(
    r"\breach(?:ed|es|ing)?\s+(?:(?:about|around|over|nearly|approximately)\s+)?"
    r"(?:(?:USD|US\$|HKD|HK\$|EUR|GBP|CNY|RMB|SGD|MYR|INR|KES|[$€£¥₹])\s*\d|\d[\d.,]*\s*(?:%|per\s?cent))", re.I)


def is_company_metric(text: str) -> bool:
    """A claim about the business itself (revenue, payroll), not about the people it serves."""
    people_text = _REACHED_AMOUNT.sub(" ", text)  # "revenue reached USD 4.2 million" serves nobody
    if _JOBS_ARE_IMPACT.search(text) or _SERVE.search(people_text):
        return False
    return bool(_FINANCIAL.search(text) or _EMPLOY.search(text))


_FOOTPRINT = re.compile(
    r"\bscopes?\s*[123]\b|\b(?:our|own|operational|company)\s+(?:\w+\s+){0,2}(?:emissions|footprint)\b|"
    r"\bcarbon\s+footprint\b|範圍[一二三123]|范围[一二三123]|碳足跡|碳足迹", re.I)
_FOOTPRINT_CHANGE = re.compile(
    r"\b(?:avoid|reduc|cut|displac|replac|abat|prevent|sav|lower)\w*|減少|减少|避免|減排|减排", re.I)


def is_own_footprint(text: str) -> bool:
    """The company's own emissions, stated as a level: context for the answer, not a result."""
    return bool(_FOOTPRINT.search(text) and not _FOOTPRINT_CHANGE.search(text))


# --------------------------------------------------------------------------- need, denial, period

_SERVE_VERB = (r"(?:serv(?:e|ed|ing)|reach(?:ed|ing)?|train(?:ed|ing)?|support(?:ed|ing)?|treat(?:ed|ing)?|"
               r"help(?:ed|ing)?|connect(?:ed|ing)?|enrol(?:l?ed|l?ing)?|onboard(?:ed|ing)?|cover(?:ed|ing)?|"
               r"benefit(?:t?ed|t?ing)?|deliver(?:ed|ing)?)")
_DENIED = re.compile(
    r"(?:\b(?:not|never|cannot|yet\s+to|unable\s+to|failed\s+to)|n['’]t)\s+(?:yet\s+|currently\s+|been\s+able\s+to\s+)*"
    + _SERVE_VERB + r"\b[^.;!?]{0,50}$|\bnone\s+of\s+(?:the|our|these)\s+$"
    r"|(?:尚未|還未|还未|未能|沒有|没有|未有)[^。；，,]{0,10}$", re.I)
# "40 million people in Kenya have no clinic" sizes the problem.
_NEED_AFTER = re.compile(
    r"^\W*(?:[\w'’-]+\W+){0,6}?(?:lack(?:s|ed|ing)?|(?:have|has|had|with)\s+(?:no|little|limited|poor)|without\s+(?:access|reliable|"
    r"adequate|basic|formal|any|safe|clean)|suffer(?:s|ed|ing)?|live(?:s)?\s+(?:in\s+poverty|without|below|on\s+less)|"
    r"living\s+(?:in\s+poverty|without|below|on\s+less)|(?:are|is|remain|remains)\s+(?:un\w+ed|excluded|off-grid|"
    r"at\s+risk|food\s+insecure|undernourished|malnourished|out\s+of\s+school)|(?:do|does|did)\s+not\s+have|don['’]t\s+have|"
    r"cannot|can['’]t|(?:still\s+)?need(?:s)?\b|(?:still\s+)?rely\s+on|cook\s+(?:with|on|over))"
    r"|^[^。；，,]{0,12}(?:缺乏|沒有|没有|無法|无法|得不到|面臨|面临)", re.I)
_MARKET_BEFORE = re.compile(
    r"\b(?:market\s+(?:of|is|includes?)|addressable\s+(?:market|population)[^.;]{0,25}|potential\s+(?:market|customers?)[^.;]{0,20}|"
    r"opportunity\s+(?:of|to\s+serve)|there\s+are(?:\s+(?:about|around|over|some|an\s+estimated))?|home\s+to)\s*$", re.I)


def is_need_or_market(text: str, start: int, end: int) -> bool:
    """Does the count size the problem or the market rather than the people served?"""
    clause = re.split(r"[.;!?。；！？]", text[:start])[-1]
    if _SERVE.search(clause):
        return False  # "we serve 5,000 farmers who lack access to credit"
    return bool(_MARKET_BEFORE.search(clause) or _NEED_AFTER.search(text[end:end + 90]))


def is_denied(text: str, start: int) -> bool:
    """"We have not yet treated any of the 50,000 patients"."""
    return bool(_DENIED.search(re.split(r"[.;!?。；！？]", text[:start])[-1]))


_YEAR_AFTER = re.compile(r"^[^.;。；\d]{0,30}?\b(?:in|during|for|by|at\s+end)?\s*\(?(?:FY\s?)?((?:19|20)\d{2})\b", re.I)
_YEAR_BEFORE = re.compile(r"\b(?:in|during|for|FY)?\s*((?:19|20)\d{2})\b[^.;。；\d]{0,30}$", re.I)
_SINCE = re.compile(r"\bsince\s+(?:early\s+|late\s+)?$", re.I)
# "8,000 farmers in 2023 and 5,000 in 2024": the second count has no noun of its own.
_ELLIPTICAL = re.compile(
    r"^[^.;。；\d]{0,25}?\b(?:in|during)\s+(?P<y1>20\d\d)\s*(?:,|and|but|then|\s)+(?:(?:rose|grew|fell|dropped|up|down)\s+to\s+|"
    r"only\s+)?(?P<n>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(?P<scale>k|thousand|million|mn|m)?\s+(?:in|during)\s+(?P<y2>20\d\d)\b", re.I)


def year_of(text: str, start: int, end: int) -> int | None:
    """The year a count belongs to, when the sentence ties one to it."""
    m = _YEAR_AFTER.search(text[end:end + 45])
    if m and not _SINCE.search(text[end:end + m.start(1)]):
        return int(m.group(1))
    m = _YEAR_BEFORE.search(text[max(0, start - 45):start])
    if m and not _SINCE.search(text[max(0, start - 45):start][:m.start(1)]):
        return int(m.group(1))
    return None


def later_count(text: str, end: int) -> tuple[str, str | None, int] | None:
    """The later figure of an elliptical pair, as (digits, scale, year)."""
    m = _ELLIPTICAL.search(text[end:end + 90])
    if m and int(m["y2"]) > int(m["y1"]):
        return m["n"], m["scale"], int(m["y2"])
    return None


# --------------------------------------------------------------------------- better or worse?

_ALWAYS_BETTER = re.compile(r"\b(?:improv\w*|better|gain(?:s|ed)?|uplift|sav(?:e[sd]?|ings?)|faster)\b|改善|節省|节省|提升", re.I)
_ALWAYS_WORSE = re.compile(r"\b(?:worsen\w*|worse|deteriorat\w*|slower)\b|惡化|恶化|變差|变差", re.I)
_UP = re.compile(r"\b(?:higher|more|increas\w*|ris(?:e|es|en|ing)|rose|grew|grow(?:s|n|th)?|up|climb\w*|jump\w*|doubled)\b"
                 r"|增加|上升|提高|增長|增长|高", re.I)
_DOWN = re.compile(r"\b(?:lower\w*|less|fewer|reduc\w*|decreas\w*|cuts?|cutting|drop\w*|fell|fall(?:s|en|ing)?|declin\w*|"
                   r"down|halved)\b|減少|减少|下降|降低|低", re.I)
_MORE_IS_BETTER = re.compile(
    r"\b(?:yields?|harvests?|incomes?|earnings?|wages?|salar(?:y|ies)|attendance|test\s+scores?|scores?|grades?|literacy|"
    r"numeracy|learning|reading|pass\s+rates?|graduation|completion|enrol(?:l)?ment|survival|recovery|adherence|"
    r"access|coverage|vaccination|productivity|output|employment|job\s+placement|placement|retention|savings|nutrition|"
    r"dietary\s+diversity|quality\s+of\s+life|well-?being|resilience|confidence|knowledge|efficiency|profits?|sales|"
    r"study(?:ing)?\s+(?:hours|time)|(?:farm-?gate|selling|producer)\s+prices?|prices?\s+(?:received|paid\s+to)|"
    r"revenues?|school|sleep|mobility|independence|satisfaction)\b"
    r"|收入|產量|产量|成績|成绩|出勤|存活|就業|就业|識字|识字|覆蓋率|覆盖率|生活質素|生活质量|自理", re.I)
_LESS_IS_BETTER = re.compile(
    r"\b(?:mortality|deaths?|morbidity|illness(?:es)?|diarrh\w+|antibiotics?|antimicrobials?|diseases?|infections?|complications?|(?:hospital\s+)?admissions?|"
    r"hospitali[sz]ations?|readmissions?|falls|injur(?:y|ies)|accidents?|pain|symptoms?|depression|anxiety|stunting|wasting|"
    r"malnutrition|hunger|poverty|debt|over-?indebtedness|defaults?|drop-?outs?|absen(?:ce|teeism)|violence|crime|"
    r"costs?|spend(?:ing)?|bills?|expenditures?|expenses?|prices?|fees?|loss(?:es)?|waste|spoilage|waiting(?:\s+times?)?|"
    r"wait\s+times?|travel\s+times?|time\s+spent|emissions?|pollution|smoke|fuel|energy\s+use|water\s+(?:use|withdrawal|consumption)|consumption|"
    r"pesticides?|fertili[sz]er|unemployment|isolation|loneliness|risk)\b"
    r"|死亡|用水量|用電量|用电量|患病|感染|住院|跌倒|貧困|贫困|貧窮|贫穷|成本|費用|费用|開支|开支|電費|电费|輟學|辍学|等候|浪費|浪费|失業|失业", re.I)
_CLAUSE = re.compile(r"[;:；：(（]|\s(?:through|via|thanks\s+to|due\s+to|because\s+of|using)\s|,\s*(?:and|but|while)?\s|，|\s(?:and|but|while|whereas|although)\s", re.I)


def change_direction(text: str, start: int, end: int) -> str:
    """"better", "worse" or "unclear" for the change stated at ``text[start:end]``.

    Reads the measure closest to the change in the same clause: mortality that
    *rises* and yields that *fall* are harms, whatever the study design.
    """
    left = 0
    for m in _CLAUSE.finditer(text[:start]):
        left = m.end()
    after = _CLAUSE.search(text, end)
    right = after.start() if after else len(text)
    span, clause = text[start:end], text[left:right]
    if not (_MORE_IS_BETTER.search(clause) or _LESS_IS_BETTER.search(clause)):
        left, right, clause = 0, len(text), text  # the measure may sit in the neighbouring clause
    up, down = _UP.search(span), _DOWN.search(span)
    if not (up or down):
        up, down = _UP.search(clause), _DOWN.search(clause)
    if _ALWAYS_WORSE.search(span) or (not up and not down and _ALWAYS_WORSE.search(clause)):
        return "worse"
    mid = (start + end) / 2 - left
    good = [abs((m.start() + m.end()) / 2 - mid) for m in _MORE_IS_BETTER.finditer(clause)]
    good_spans = [m.span() for m in _MORE_IS_BETTER.finditer(clause)]
    bad = [abs((m.start() + m.end()) / 2 - mid) for m in _LESS_IS_BETTER.finditer(clause)
           if not any(a <= m.start() and m.end() <= b for a, b in good_spans)]
    # "18% higher farm-gate prices": the longer, specific phrase wins over the bare word at the same spot.
    reach = max(60, (end - start) / 2 + 40)
    good, bad = [d for d in good if d <= reach], [d for d in bad if d <= reach]
    if _ALWAYS_BETTER.search(span):
        return "better"
    if not good and not bad:
        return "better" if _ALWAYS_BETTER.search(clause) else "unclear"
    more_is_better = min(good, default=1e9) <= min(bad, default=1e9)
    if up and down:  # "costs fell, a rise of …": use the word nearest the number
        nearest = min((abs((m.start() + m.end()) / 2 - len(span) / 2), d) for m, d in ((up, "up"), (down, "down")))
        up, down = (up, None) if nearest[1] == "up" else (None, down)
    if up:
        return "better" if more_is_better else "worse"
    if down:
        return "worse" if more_is_better else "better"
    return "better" if _ALWAYS_BETTER.search(clause) else "unclear"


# --------------------------------------------------------------------------- tonnes avoided or emitted?

_AVOID_CUE = re.compile(
    r"\b(?:avoid\w*|reduc\w*|sav(?:e[sd]?|ings?)|displac\w*|replac\w*|abat\w*|sequest\w*|remov\w*|captur\w*|cuts?|cutting|"
    r"mitigat\w*|prevent\w*|lowers|lowered|offset(?:s|ting)?)\b|減排|减排|減少|减少|避免|節省|节省", re.I)
_EMIT_CUE = re.compile(
    r"\b(?:emit(?:s|ted|ting)?|footprint|scope\s*[123]|(?:our|total|gross|annual|operational|company)\s+(?:\w+\s+)?emissions?|"
    r"emissions?\s+(?:of|were|was|are|is|total(?:l?ed)?|inventory|stood|reached|rose|increased)|inventory|baseline)\b"
    r"|排放量|碳足跡|碳足迹|排放了", re.I)
_BOUGHT = re.compile(
    r"\b(?:purchas\w*|bought|buy(?:s|ing)?|retir\w*|acquir\w*)\b[^.;]{0,60}\b(?:offsets?|credits?|certificates?|VERs?|VCUs?)\b"
    r"|\b(?:offsets?|credits?)\b[^.;]{0,30}\b(?:purchas\w*|bought|retired)\b|購買[^。]{0,12}碳|购买[^。]{0,12}碳", re.I)


def is_avoided_tonnage(text: str, start: int, end: int) -> bool:
    """Are the tonnes at ``text[start:end]`` avoided or removed, not emitted, bought or a remaining level?"""
    if _BOUGHT.search(text):
        return False
    before = text[:start]
    avoid = emit = None
    for avoid in _AVOID_CUE.finditer(before):
        pass
    for emit in _EMIT_CUE.finditer(before):
        pass
    # "reduced emissions to 5,000 t" is what is left, not what was avoided.
    if avoid and re.search(r"\b(?:to|from)\s+(?:about\s+|around\s+|just\s+|only\s+)?$", before, re.I) and re.match(
            r"(?:reduc|cut|lower)", avoid.group(), re.I):
        return False
    if avoid and (emit is None or avoid.end() >= emit.start() or not re.search(r"[,;，；]", before[avoid.end():])):
        # "reduced our emissions by 900 t": the avoidance verb governs the noun.
        return emit is None or avoid.start() < emit.start() or avoid.start() > emit.end()
    if emit:
        return False
    tail = re.split(r"[.;,。；，]", text[end:end + 60])[0]
    return bool(_AVOID_CUE.search(tail)) and not re.search(r"\b(?:emitted|footprint)\b", tail, re.I)
