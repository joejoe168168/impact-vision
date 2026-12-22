"""0.31: the LP report lists its own gaps, and nobody can switch that off."""
from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact.company_record import (
    add_event,
    add_lesson,
    company_texts,
    lp_report_view,
    render_lp_report,
    review_company_text,
    set_stage,
)
from impact_vision.impact.identity import Identity, acting_as
from impact_vision.impact.lp_self_check import CHECKS, self_check
from impact_vision.impact.storage import get_assessment_store
from impact_vision.impact.survey_results import analyse_survey, save_survey

CO = "Sunlit Homes"


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    from impact_vision.impact import state_store

    monkeypatch.setattr(state_store, "_STORE", state_store.MemoryStateStore())
    set_stage(CO, "invested", actor="IC")


def record(kind: str, p50: float, period: str, **over) -> None:
    get_assessment_store().add_outcome_record(CO, {
        "assessment_id": "", "record_kind": kind, "outcome": "people", "unit": "household-years",
        "stakeholder": "households", "reach": 10, "p10": p50 * .8, "p50": p50, "p90": p50 * 1.2,
        "evidence_quality": 40, "period": period, "stage": "invested", "source": "Annual file", **over})


def gaps(**kw) -> dict[str, list[str]]:
    return {g["code"]: g["companies"] for g in self_check(lp_report_view("F", **kw))}


def test_each_gap_is_found():
    set_stage("Quiet Co", "monitoring")
    record("actual", 100, "2025", source="")
    found = gaps()
    assert found["no_result"] == ["Quiet Co"]
    assert found["no_target"] == found["no_source"] == found["no_prior"] == [CO]
    for code in ("no_stakeholders", "no_negatives", "no_lessons"):
        assert set(found[code]) == {"Quiet Co", CO}
    record("expected", 1000, "2024")
    record("actual", 90, "2025", source="")
    found = gaps()
    assert "no_target" not in found
    assert found["no_explanation"] == found["restated_no_reason"] == [CO]
    record("actual", 90, "2026", unit="business-years")
    assert gaps()["not_comparable"] == [CO]


def test_a_complete_company_clears_the_list():
    record("expected", 100, "2024")
    record("actual", 90, "2024")
    record("actual", 60, "2025")
    add_event(CO, "comment", author="cfo", target="variance 2025", text="Drought.")
    add_lesson(CO, "Agree the survey before closing.", author="Ann")
    save_survey(CO, analyse_survey("nps\n" + "9\n" * 40 + "2\n" * 20))
    view = lp_report_view("F")
    view["companies"][0]["negatives"]["reported"] = [
        {"period": "2025", "change_pct": -3, "measure": "", "measure_status": "none"}]
    assert self_check(view) == []
    assert "These checks found no gaps. That does not make the figures verified." in render_lp_report(view)


def test_flags_from_a_caller_change_nothing():
    record("actual", 100, "2025", source="")
    view = lp_report_view("F")
    honest = self_check(view)
    row = view["companies"][0]
    for target in (view, row, row["comparisons"][0], row["comparisons"][0]["actual"]):
        target.update(self_check=[], gaps=[], complete=True, verified=True, skip_checks=list(CHECKS),
                      source_on_file="yes")
    assert self_check(view) == honest and honest
    html = render_lp_report(view)
    assert "Self-check, not verification" in html and "Result without a target or plan" in html
    with pytest.raises(TypeError):
        self_check(view, skip=["no_target"])  # type: ignore[call-arg]


def test_external_edition_checks_what_its_reader_sees():
    record("expected", 1000, "2024")
    record("actual", 100, "2025")
    add_event(CO, "comment", author="cfo", target="variance 2025", text="Private drought note.")
    add_lesson(CO, "Private lesson.", author="Ann Author")
    assert "no_explanation" not in gaps() and "no_lessons" not in gaps()
    found = gaps(edition="external")
    assert found["no_explanation"] == found["no_lessons"] == [CO] and "no_source" not in found
    view = lp_report_view("F", edition="external")
    blob = json.dumps(view) + render_lp_report(view)
    assert "Private" not in blob and "Ann Author" not in blob
    lesson = next(t["field"] for t in company_texts(CO) if t["field"].startswith("lesson"))
    review_company_text(CO, lesson, "Rae Reviewer")
    html = render_lp_report(lp_report_view("F", edition="external"))
    assert "Private lesson." in html and "Ann Author" not in html and "Rae Reviewer" not in html


def test_surveys_show_in_the_report_of_their_own_tenant_only():
    save_survey(CO, analyse_survey("nps\n" + "9\n" * 40 + "2\n" * 20, title="Phone survey", invited=120))
    html = render_lp_report(lp_report_view("F", edition="external"))
    assert "Phone survey" in html and "n = 60" in html and "Response rate: 50%" in html and "<strong>+33.3</strong>" in html
    with acting_as(Identity(sub="b", tenant_id="other-fund")):
        set_stage(CO, "invested")
        assert "Phone survey" not in render_lp_report(lp_report_view("F"))


def test_cli():
    record("actual", 100, "2025")
    run = CliRunner().invoke
    out = run(app, ["portfolio", "self-check"])
    assert out.exit_code == 0 and "not verification" in out.output and f"No lessons shown: {CO}" in out.output
    assert run(app, ["company", "add-lesson", CO, "Ask earlier.", "--author", "Ann"]).exit_code == 0
    assert "No lessons" not in run(app, ["portfolio", "self-check"]).output
    assert "並非核實" in run(app, ["portfolio", "self-check", "--lang", "zh-HK"]).output
