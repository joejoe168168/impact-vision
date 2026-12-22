"""Exclusion screen: activities stated in ordinary English and Chinese, and their denials."""

from __future__ import annotations

import pytest

from impact_vision.impact.exclusions import screen_exclusions

STATED = [
    "Our coal mine has 300 employees.",
    "The coal mine that we operate is in Java.",
    "Our casino is popular.",
    "We extract crude oil, natural gas and helium.",
    "我們的煤礦有300名員工。",
    "We operate a coal mine in Indonesia.",
    "We operate a coal-fired power station.",
    "We operate a coal mine and a coal-fired power station. We serve 3,000 households.",
    "We own two coal mines and sell thermal coal.",
    "We mine coal.",
    "We extract oil and gas in Nigeria.",
    "We operate coal-fired power plants in Vietnam.",
    "Our Indonesian coal mine employs 300 people.",
    "Our factory makes cigarettes.",
    "We sell e-cigarettes and vapes.",
    "Revenue comes from coal.",
    "60% of our revenue is from oil and gas.",
    "We are a coal producer.",
    "The company is a tobacco manufacturer.",
    "We do not only operate a coal mine but also a port.",
    "We have no debt and operate a coal mine.",
    "To reduce costs, we operate a coal mine.",
    "We operate a coal mine and have a zero-tolerance safety policy.",
    "We lend to companies that operate coal mines.",
    "We have operated a colliery since 1990.",
    "Coal mines in Java are operated by our subsidiary.",
    "ABC Mining Limited operates a coal mine.",
    "We acquired an oil field in Angola.",
    "We drill for crude oil.",
    "We manufacture firearms and ammunition.",
    "We hold a 30% stake in a coal mine.",
    "Our portfolio companies operate coal mines.",
    "We will continue to operate our coal mine.",
    "We operate a lignite mine, two schools and a clinic.",
    "We sell cigarettes to retailers.",
    "我們經營煤礦及賭場。",
    "我们生产烟草制品。",
    "我們經營一座煤礦及燃煤電廠,為3,000名居民供電。",
    "同時生產煙草及賭場業務。",
    "我们经营煤矿。",
    "我們從事石油開採。",
    "本集團擁有兩座燃煤電廠。",
    "我們銷售菸草及電子煙。",
    "公司制造武器。",
    "收入主要來自煤炭。",
    "向當地居民銷售香煙。",
    "我們在無錫經營煤礦。",
    "我們開採無煙煤。",
    "煤炭業務佔收入六成。",
    "我們不僅經營煤礦，也經營港口。",
    "我們投資油氣項目。",
]

NOT_STATED = [
    "We sell solar lamps and coal is expensive here.",
    "Our school is next to the coal mine.",
    "We operate in a region where coal mines closed.",
    "We manage a fund. Coal is excluded.",
    "We develop software for coal plants.",
    "We market insurance, and coal miners buy it.",
    "Our fund does not hold tobacco.",
    "The state owns coal mines.",
    "We produce biogas that substitutes natural gas.",
    "We sell natural gas detectors.",
    "No loans are made to firms that sell tobacco.",
    "we do not lend to tobacco",
    "We don’t lend to tobacco companies.",
    "Our solar microgrid replaces coal-fired power.",
    "replaces coal-fired power",
    "solar for former coal miners",
    "We provide solar for former coal miners.",
    "We sell solar lamps to coal miners.",
    "The grid is dominated by coal power.",
    "Electricity here is cheaper than coal-fired power.",
    "We never invest in coal mines.",
    "We do not own, operate or finance coal mines.",
    "We no longer operate a coal mine.",
    "We sold our coal mine in 2020.",
    "We build solar farms on former coal mines.",
    "We finance the early retirement of coal-fired power stations.",
    "We exclude companies that own coal mines.",
    "Our customers operate coal mines.",
    "We lend to tobacco farmers switching to vegetables.",
    "We help smokers quit cigarettes.",
    "Our tariffs undercut coal-fired power stations.",
    "We develop alternatives to coal.",
    "We run a school near a coal mine.",
    "We operate a coal-free grid.",
    "We sell olive oil and gas cookers.",
    "We supply clean stoves that replace coal stoves.",
    "We will not finance oil and gas.",
    "Neither we nor our partners own coal mines.",
    "We make coal obsolete.",
    "We rehabilitate coal mines.",
    "We produce energy without coal.",
    "We operate a solar plant instead of a coal plant.",
    "Our region has coal mines.",
    "Petroleum jelly is our main input.",
    "We help farmers move away from growing tobacco.",
    "We run tobacco cessation clinics.",
    "我們不投資煤礦、煙草及武器。",
    "我们不经营煤矿。",
    "我們的太陽能取代燃煤發電。",
    "為前煤礦工人提供太陽能培訓。",
    "我們向煤礦工人銷售太陽能燈。",
    "本基金拒絕投資賭博業務。",
    "當地居民主要收入來自煤礦。",
    "我們沒有煙草業務。",
    "我們投資太陽能，減少燃煤。",
    "當地電網以燃煤為主。",
    "我們幫助居民戒除香煙。",
    "我們已退出煤炭業務。",
    "政府經營煤礦。",
    "我们为煤矿社区供应太阳能。",
    "本基金禁止投资赌场、烟草和武器。",
    "燃煤電廠污染嚴重。",
]

COMMON_ONLY = {"Our casino is popular."}      # gambling is a "common" category: flagged, never a failure


def _involved(text: str) -> set[str]:
    return {h["category"] for h in screen_exclusions(text)["hits"] if h["kind"] == "involvement"}


@pytest.mark.parametrize("sentence", STATED)
def test_stated_activity_is_involvement(sentence: str) -> None:
    assert _involved(sentence)
    assert screen_exclusions(sentence)["passed"] is (sentence in COMMON_ONLY)


@pytest.mark.parametrize("sentence", NOT_STATED)
def test_denied_replaced_or_third_party_activity_passes(sentence: str) -> None:
    assert _involved(sentence) == set()
    assert screen_exclusions(sentence)["passed"]


def test_every_category_in_a_chinese_sentence_is_found() -> None:
    text = "我們經營一座煤礦及燃煤電廠,為3,000名居民供電。同時生產煙草及賭場業務。"
    result = screen_exclusions(text)
    assert {h["category"] for h in result["failures"]} == {"fossil_fuel", "tobacco"}
    assert _involved(text) == {"fossil_fuel", "tobacco", "gambling"}
    # The sentence is split at the Chinese full stop, so each quote is the right one.
    assert next(h for h in result["failures"] if h["category"] == "tobacco")["sentence"].startswith("同時")


def test_a_plan_or_context_is_a_question() -> None:
    for text in ("We will build a coal mine.", "The grid is dominated by coal power.", "我們計劃興建煤礦。"):
        result = screen_exclusions(text)
        assert result["passed"] and [h["kind"] for h in result["questions"]] == ["mention"], text


def test_limited_in_a_company_name_is_not_a_guard() -> None:
    assert not screen_exclusions("Sunrise Holdings Limited has a coal mining subsidiary.")["passed"]
