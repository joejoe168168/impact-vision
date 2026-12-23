"""0.31: a filed figure that changes keeps its old value, reason and author."""
from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact.company_indicators import (
    corrections,
    define_indicator,
    explain_correction,
    file_figure,
    indicator_view,
    render_indicator_page,
)
from impact_vision.impact.company_record import lp_report_view, render_lp_report, set_stage
from impact_vision.impact.identity import Identity, acting_as
from impact_vision.impact.storage import get_assessment_store

CO = "Sunlit Homes"


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    from impact_vision.impact import state_store

    monkeypatch.setattr(state_store, "_STORE", state_store.MemoryStateStore())
    set_stage(CO, "invested", actor="IC")


def record(kind: str, p50: float, period: str = "2025", **over) -> None:
    get_assessment_store().add_outcome_record(CO, {
        "assessment_id": "", "record_kind": kind, "outcome": "people", "unit": "household-years",
        "stakeholder": "households", "reach": p50 * 10, "p10": p50 / 2, "p50": p50, "p90": p50 * 2,
        "evidence_quality": 40, "period": period, "stage": "invested", "source": "Annual file", **over})


def test_changing_a_figure_needs_a_reason_and_keeps_both_values():
    file_figure(CO, "water", 4000, "2025", unit="m3", author="Ann")
    for incomplete in ({}, {"reason": "typo"}, {"author": "Ann"}):
        with pytest.raises(ValueError, match="needs a reason and an author"):
            file_figure(CO, "water", 4400, "2025", **incomplete)
    file_figure(CO, "water", 4400, "2025", reason="Late meters", author="Bo")
    assert file_figure(CO, "water", 4400, "2025")["value"] == 4400  # refiling the same figure is no correction
    log = corrections(CO)
    assert [(c["old"], c["new"], c["reason"], c["author"]) for c in log] == [(4000, 4400, "Late meters", "Bo")]
    file_figure(CO, "water", 4.4, "2025", unit="megalitres", reason="Unit", author="Bo")  # a new unit is a change
    assert len(corrections(CO)) == 2
    html = render_indicator_page(indicator_view(CO))
    assert "Restated, was 4,000 m3. Late meters (Bo)" in html


def test_records_stored_before_this_release_stay_readable_and_surface_their_changes():
    record("expected", 1000, "2024")
    record("actual", 800)
    record("actual", 600)  # what used to win silently
    log = [c for c in corrections(CO) if c["metric"] == "model_people"]
    assert [(c["old"], c["new"], c["reason"]) for c in log] == [(800, 600, "")]
    view = lp_report_view("Fund")
    assert view["companies"][0]["comparisons"][0]["actual"]["p50"] == 600
    assert "Restated, was 800 household-years. No reason recorded." in render_lp_report(view)
    with pytest.raises(ValueError, match="No restated figure"):
        explain_correction(CO, "model_people", "2023", reason="x", author="Ann")
    explain_correction(CO, "model_people", "2025", reason="Double counting", author="Ann Author")
    assert "Double counting (Ann Author)" in render_lp_report(lp_report_view("Fund"))
    with pytest.raises(ValueError, match="already has a reason"):
        explain_correction(CO, "model_people", "2025", reason="Other", author="Ann")


def test_old_requests_without_history_are_read():
    from impact_vision.impact.annual_monitoring import KIND, annual_submissions
    from impact_vision.impact.state_store import get_state_store

    get_state_store().put("default", KIND, f"{CO}|2024", {
        "key": f"{CO}|2024", "company": CO, "period": "2024", "status": "submitted", "contact_email": "a@b.example",
        "due": "2025-03-31", "expected": [], "answers": {"reach": "900"}, "submitted_at": "2025-03-01T00:00:00+00:00",
        "questions": [{"id": "reach", "label": "Reach"}], "reminders": []})
    assert annual_submissions(CO)[0]["checks"] == []
    reach = next(i for i in indicator_view(CO)["indicators"] if i["metric"] == "reach")
    assert reach["latest"]["value"] == 900


def test_external_editions_say_restated_without_reason_or_author():
    record("expected", 1000, "2024")
    record("actual", 800)
    record("actual", 600)
    assert "restated_no_reason" in [g["code"] for g in lp_report_view("Fund", edition="external")["self_check"]]
    explain_correction(CO, "model_people", "2025", reason="Double counting", author="Ann Author")
    assert "restated_no_reason" not in [g["code"] for g in lp_report_view("Fund", edition="external")["self_check"]]
    file_figure(CO, "water", 4000, "2025", unit="m3")
    file_figure(CO, "water", 4400, "2025", reason="Late meters", author="Bo Private")
    lp, page = lp_report_view("Fund", edition="external"), indicator_view(CO, edition="external")
    blob = json.dumps([lp, page]) + render_lp_report(lp) + render_indicator_page(page)
    assert "Restated, was 800" in blob and "Restated, was 4,000 m3." in blob
    for leak in ("Double counting", "Ann Author", "Late meters", "Bo Private", "Annual file"):
        assert leak not in blob


def test_moving_a_target_is_a_correction_too():
    define_indicator(CO, "water", unit="m3", target=9000, target_period="2027")
    define_indicator(CO, "water", label="Water saved")  # not a change to the target
    with pytest.raises(ValueError, match="target is already 9,000"):
        define_indicator(CO, "water", target=5000, target_period="2027")
    define_indicator(CO, "water", target=5000, target_period="2027", reason="Smaller site", author="Ann")
    change, = corrections(CO)
    assert (change["what"], change["old"], change["new"], change["reason"]) == ("target", 9000, 5000, "Smaller site")


def test_the_prior_comparable_period_is_shown_and_never_mistaken_for_a_correction():
    record("expected", 1000, "2024")
    record("actual", 700, "2024")
    record("actual", 800, "2025")
    row = lp_report_view("Fund")["companies"][0]["comparisons"][0]
    assert row["prior"]["p50"] == 700 and row["restated"] == []
    record("actual", 900, "2026", stakeholder="schools")
    assert lp_report_view("Fund")["companies"][0]["comparisons"][0]["prior"] is None


def test_scored_figures_are_corrected_through_the_request():
    record("actual", 800)
    with pytest.raises(ValueError, match="Reopen the request"):
        file_figure(CO, "reach", 9000, "2025", unit="count", reason="x", author="y")


def test_tenants_have_separate_logs():
    file_figure(CO, "water", 4000, "2025", unit="m3")
    file_figure(CO, "water", 4400, "2025", reason="Late meters", author="Bo")
    with acting_as(Identity(sub="b", tenant_id="other-fund")):
        set_stage(CO, "invested")
        assert corrections(CO) == []


def test_cli():
    run = CliRunner().invoke
    base = ["company", "file-figure", CO, "water"]
    assert run(app, [*base, "4000", "--period", "2025", "--unit", "m3"]).exit_code == 0
    assert run(app, [*base, "4400", "--period", "2025"]).exit_code == 1
    assert run(app, [*base, "4400", "--period", "2025", "--reason", "Late meters", "--author", "Bo"]).exit_code == 0
    out = run(app, ["company", "corrections", CO]).output
    assert "4,000 m3 -> 4,400 m3" in out and "Late meters" in out and "Bo" in out
    record("actual", 800)
    record("actual", 600)
    assert run(app, ["company", "explain-correction", CO, "model_people", "2025", "--reason", "Audit",
                     "--author", "Bo"]).exit_code == 0


def test_strings_have_matching_slots_in_three_languages():
    import re

    from impact_vision.impact.report_templates.design.strings import EN, REPORTS_031

    slots = re.compile(r"\{(\w+)[^}]*\}")
    simplified_only = set("响评机资与伙监审据证险风绿会业标贡献谁总择无这来")
    for key, texts in REPORTS_031.items():
        assert key not in EN
        assert len({tuple(sorted(slots.findall(x))) for x in texts}) == 1, key
        assert not set(texts[1]) & simplified_only, key
