"""Chinese aquaculture nouns (养殖户 / 渔民 / 农户) and 吨二氧化碳当量 are read."""

from __future__ import annotations

import pytest

from impact_vision.impact.expected_impact import read_outcomes, stakeholder_label
from impact_vision.impact.extractors.regex_extractor import RegexExtractor


@pytest.mark.parametrize("text,value,label", [
    ("2025年我们为1,200户养殖户提供了驯食鱼苗和饲料服务。", 1200, "farming households"),
    ("項目去年服務了3000名漁民。", 3000, "fishers"),
    ("我们已帮助800户农户完成转型。", 800, "farming households"),
    ("今年共有2,700户完成了转型。", 2700, "households"),
])
def test_chinese_reach_nouns(text, value, label):
    inp = read_outcomes([], text, sector="aquaculture")
    assert inp.reach is not None and inp.reach.value == value
    assert stakeholder_label(inp.reach.noun) == label


def test_chinese_targets_are_not_reach():
    inp = read_outcomes([], "预计到2028年服务2,700户养殖户。", sector="aquaculture")
    assert inp.reach is None and inp.targets


def test_chinese_tco2e_avoided():
    inp = read_outcomes([], "去年通过替代活饵减少了1.2万吨二氧化碳当量的排放。", sector="aquaculture")
    assert inp.tco2e_per_year is not None and inp.tco2e_per_year.value == 12_000


def test_extractor_reads_chinese_tco2e_and_fish_farmers():
    claims = RegexExtractor().extract("去年减排3,000吨二氧化碳当量。我们服务了500名渔民。")
    units = {c.metric_unit for c in claims}
    assert "tCO2e" in units and "people" in units
