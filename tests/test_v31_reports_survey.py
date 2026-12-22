"""0.31: survey results — arithmetic, disclosure control, margins and benchmarks."""
from __future__ import annotations

import itertools
import json
import random
import re

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact.company_record import set_stage
from impact_vision.impact.identity import Identity, acting_as
from impact_vision.impact.stakeholder_voice import build_lean_data_survey
from impact_vision.impact.survey_results import (
    _hidden_groups,
    analyse_survey,
    parse_benchmarks,
    render_survey_report,
    save_survey,
    surveys_for,
)


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    from impact_vision.impact import state_store

    monkeypatch.setattr(state_store, "_STORE", state_store.MemoryStateStore())


def table(*groups: tuple[str, int], answer=lambda i: "yes") -> str:
    lines = ["segment,first_access"]
    for name, n in groups:
        lines += [f"{name},{answer(i)}" for i in range(n)]
    return "\n".join(lines)


def test_nps_and_shares():
    scores = [10] * 30 + [9] * 20 + [8] * 10 + [7] * 10 + [6] * 20 + [0] * 10
    rows = [f"{s},{'yes' if i < 40 else 'no'},{1 + i % 5},{'yes' if i < 30 else 'no'},{'no' if i < 12 else 'yes'}"
            for i, s in enumerate(scores)]
    r = analyse_survey("nps,first_access,quality_of_life,challenge,resolved\n" + "\n".join(rows), invited=250)
    o = r["overall"]
    assert o["nps"]["value"] == 20.0 and o["nps"]["n"] == 100       # 50% - 30%
    assert o["nps"]["moe"] == pytest.approx(1.96 * ((0.8 - 0.04) / 100) ** 0.5 * 100, abs=0.05)
    assert o["first_access"] == {"n": 100, "value": 40.0, "moe": 9.6}
    assert (o["qol_better"]["value"], o["qol_much_better"]["value"], o["qol_worse"]["value"]) == (40, 20, 40)
    assert o["challenge"]["value"] == 30
    assert o["unresolved"]["n"] == 30 and o["unresolved"]["value"] == 40  # of people with a challenge only
    assert r["response_rate"] == 40.0
    html = render_survey_report(r)
    for text in ("NPS = % scoring 9–10 minus % scoring 0–6", "1.96 × √(p(1 − p) ÷ n)", "assumes a simple random sample",
                 "n = 100", "100 of 250 invited", "Sampling method not stated"):
        assert text in html
    assert not re.search(r"(src|href)=|url\(|@import", html)  # nothing to fetch


def test_a_single_small_group_takes_a_second_one_with_it():
    r = analyse_survey(table(("a", 5), ("b", 20), ("c", 60)), segments=["segment"])
    groups = {g["group"]: g["hidden"] for g in r["segments"][0]["groups"]}
    assert groups == {"a": True, "b": True, "c": False}
    a, b = r["segments"][0]["groups"][:2]
    assert a == {"group": "a", "hidden": True} and b == {"group": "b", "hidden": True}  # no n, no reason that tells
    html = render_survey_report(r)
    assert html.count("Hidden to protect respondents") == 2


def test_two_small_groups_must_hide_enough_people_between_them():
    r = analyse_survey(table(("a", 3), ("b", 4), ("c", 30), ("d", 60)), segments=["segment"])
    assert {g["group"] for g in r["segments"][0]["groups"] if g["hidden"]} == {"a", "b", "c"}
    r = analyse_survey(table(("a", 6), ("b", 7), ("c", 30), ("d", 60)), segments=["segment"])
    assert {g["group"] for g in r["segments"][0]["groups"] if g["hidden"]} == {"a", "b"}


def test_no_answer_is_a_group_too():
    r = analyse_survey(table(("", 4), ("b", 20), ("c", 60)), segments=["segment"])
    assert [g["hidden"] for g in r["segments"][0]["groups"]] == [True, False, True] or \
        sum(g["hidden"] for g in r["segments"][0]["groups"]) == 2


def test_a_measure_few_people_answered_is_hidden_within_a_visible_group():
    lines = ["segment,nps,first_access"]
    lines += [f"a,{10 if i < 4 else ''},yes" for i in range(20)]
    lines += ["b,9,no"] * 20 + ["c,3,no"] * 20
    r = analyse_survey("\n".join(lines), segments=["segment"])
    cells = {g["group"]: g["measures"]["nps"] for g in r["segments"][0]["groups"]}
    assert cells["a"] == {"hidden": True}
    assert sum(1 for c in cells.values() if c.get("hidden")) == 2  # overall minus b and c would give a away
    assert all("value" in g["measures"]["first_access"] for g in r["segments"][0]["groups"])


def test_a_nested_breakdown_cannot_undo_the_hiding():
    region = ["north"] * 45 + ["south"] * 46
    district = ["n1"] * 5 + ["n2"] * 40 + ["s1"] * 6 + ["s2"] * 40
    text = "region,district,first_access\n" + "\n".join(f"{a},{b},yes" for a, b in zip(region, district))
    r = analyse_survey(text, segments=["region", "district"])
    hidden = {s["segment"]: {g["group"] for g in s["groups"] if g["hidden"]} for s in r["segments"]}
    # n1 + s1 = 11 people would pass overall, but north - n2 = n1. Every district must go.
    assert hidden["district"] == {"n1", "n2", "s1", "s2"}


def test_no_small_total_can_be_derived_random():
    """Brute force: every total a reader can reach by adding and subtracting covers 0 or min_n+ hidden people."""
    rng = random.Random(31)
    for _ in range(300):
        size, m = rng.randint(12, 70), 10
        people = range(size)
        dims = {}
        for d in ("x", "y"):
            weights = [rng.random() ** 3 for _ in range(rng.randint(1, 4))]
            labels = rng.choices(range(len(weights)), weights, k=size)
            dims[d] = {str(g): frozenset(i for i in people if labels[i] == g) for g in set(labels)}
        if rng.random() < 0.5:  # make y nest inside x
            dims["y"] = {f"{x}{y}": a & b for x, a in dims["x"].items() for y, b in dims["y"].items() if a & b}
        hidden = _hidden_groups(dims, frozenset(people), m)
        for d, other in (("x", "y"), ("y", "x")):
            open_other = [g for k, g in dims[other].items() if k not in hidden[other]]
            shown = [g for k, g in dims[d].items() if k not in hidden[d]]
            assert all(len(g) >= m for g in shown)
            for r in range(len(open_other) + 1):
                for pick in itertools.combinations(open_other, r):
                    union = frozenset().union(*pick)
                    for total in (union, frozenset(people) - union):  # a union, or overall minus it
                        inside = [g for g in dims[d].values() if g <= total]
                        if total and frozenset().union(*inside) == total:
                            left = [g for g in inside if g not in shown]
                            assert not left or (len(left) > 1 and sum(map(len, left)) >= m), (dims, hidden)


def test_small_surveys_publish_no_figures():
    r = analyse_survey(table(("a", 9)), segments=["segment"])
    assert r["overall"]["first_access"] == {"hidden": True}
    assert r["segments"][0]["groups"][0]["hidden"]
    with pytest.raises(ValueError, match="below 5"):
        analyse_survey(table(("a", 9)), min_n=1)


def test_no_margin_where_the_formula_fails():
    r = analyse_survey(table(("a", 40)))  # 100% yes: the formula would claim +/-0
    assert r["overall"]["first_access"] == {"n": 40, "value": 100.0, "moe": None}
    assert "margin not calculated" in render_survey_report(r)


def test_lean_data_headers_and_polarity():
    ids = {q.question_id for q in build_lean_data_survey(sector="energy").questions}
    head = ["ld_q1_first_access", "ld_q3_quality_of_life", "ld_q5_recommendation", "ld_q6_challenges"]
    assert set(head) <= ids
    rows = ["no,Greatly improved,10,None"] * 15 + ["yes,Got worse,3,Cost; Quality"] * 5
    r = analyse_survey(",".join(head) + "\n" + "\n".join(rows))
    assert r["overall"]["first_access"]["value"] == 75  # "no similar option before" is first access
    assert r["overall"]["challenge"]["value"] == 25 and r["overall"]["qol_worse"]["value"] == 25
    assert r["missing"] == ["unresolved"]
    assert "did not have a similar option before" in render_survey_report(r)


def test_consent_duplicates_and_bad_values_are_counted_not_guessed():
    rows = ["1,yes,9"] * 2 + [f"{i},yes,9" for i in range(2, 20)] + ["30,no,0", "31,,0", "32,yes,11", "33,yes,"]
    r = analyse_survey("respondent_id,consent,nps\n" + "\n".join(rows))
    assert r["excluded"] == {"no_consent": 2, "duplicate": 1, "empty": 1}
    assert r["unreadable"] == {"nps": 1} and r["overall"]["nps"]["n"] == 19
    with pytest.raises(ValueError, match="invited"):
        analyse_survey("nps\n" + "9\n" * 20, invited=10)


def test_benchmarks_only_with_a_citation():
    text = "nps\n" + "9\n" * 40 + "3\n" * 20
    assert "Benchmark" not in render_survey_report(analyse_survey(text))
    with pytest.raises(ValueError, match="source"):
        parse_benchmarks(["nps=40"], " ")
    with pytest.raises(ValueError, match="source"):
        analyse_survey(text, benchmark={"values": {"nps": 40}})
    with pytest.raises(ValueError, match="outside"):
        parse_benchmarks(["first_access=-4"], "X 2025")
    html = render_survey_report(analyse_survey(text, benchmark=parse_benchmarks(["nps=40"], "Example Index 2025")))
    assert "Benchmark 40" in html and "Example Index 2025" in html and "within the margin of error" in html


def test_no_respondent_data_or_markup_reaches_the_page():
    text = "respondent_id,comment,village,nps\n" + "\n".join(
        f"+25470000{i},my name is Asha,<script>x</script>,9" for i in range(12))
    r = analyse_survey(text, segments=["village"])
    blob = json.dumps(r) + render_survey_report(r)
    assert "+2547" not in blob and "Asha" not in blob
    assert "<script>x" not in render_survey_report(r)
    with pytest.raises(ValueError, match="respondent ID"):
        analyse_survey(text, segments=["respondent_id"])


def test_cli_and_company_record(tmp_path):
    source, out = tmp_path / "s.csv", tmp_path / "s.html"
    source.write_text("\ufeffQ5,sex\n" + "9,f\n" * 20 + "2,m\n" * 15, encoding="utf-8")
    run = CliRunner().invoke
    base = ["survey", "report", str(source), "--out", str(out), "--column", "nps=Q5", "--segment", "sex"]
    assert run(app, [*base, "--benchmark", "nps=4"]).exit_code == 1
    assert run(app, [*base, "--company", "Nobody", "--save"]).exit_code == 1
    set_stage("Sunlit Homes", "invested")
    done = run(app, [*base, "--company", "Sunlit Homes", "--save", "--invited", "70", "--lang", "zh-CN"])
    assert done.exit_code == 0, done.output
    assert "净推荐值" in out.read_text(encoding="utf-8")
    assert surveys_for("Sunlit Homes")[0]["response_rate"] == 50
    with acting_as(Identity(sub="b", tenant_id="other-fund")):
        assert surveys_for("Sunlit Homes") == []
        with pytest.raises(ValueError):
            save_survey("Sunlit Homes", {"title": "x"})
