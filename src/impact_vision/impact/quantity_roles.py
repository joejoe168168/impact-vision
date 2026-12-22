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
