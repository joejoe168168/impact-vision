"""Fund reporting should never compare unlike companies, periods or populations."""
from __future__ import annotations

import pytest

from impact_vision.impact.company_record import company_timeline, lp_report_view, render_lp_report
from impact_vision.impact.storage import get_assessment_store


def _file(company, kind, value, period="2025", *, outcome="people", unit="person-years", who="students"):
    store = get_assessment_store()
    if not store.get_pipeline_entry(company):
        store.upsert_pipeline_entry(company, pipeline_stage="invested")
    store.add_outcome_record(company, {
        "record_kind": kind, "outcome": outcome, "period": period, "stakeholder": who, "unit": unit,
        "p10": 80, "p50": value, "p90": 120,
    })


def _row(company="A"):
    return company_timeline(company)["expected_vs_actual"][0]


def test_fund_change_includes_only_the_same_companies_on_both_sides():
    _file("A", "expected", 100, who=" Students ")
    _file("A", "actual", 100)
    _file("B", "actual", 900)
    _file("C", "expected", 300)
    view = lp_report_view()
    total, = view["totals"]
    assert (total["expected"], total["actual"]) == (400, 1000)
    assert (total["expected_count"], total["reporting"], total["matched"]) == (2, 2, 1)
    assert (total["expected_matched"], total["actual_matched"], total["variance_pct"]) == (100, 100, 0)
    html = render_lp_report(view)
    assert "2 companies reporting" in html and "1 matched company" in html
    assert '<p class="value">0%</p>' in html and "+900%" not in html


def test_a_reported_zero_is_not_a_missing_actual():
    _file("A", "expected", 100)
    _file("A", "actual", 0)
    view = lp_report_view()
    total, = view["totals"]
    assert (total["actual"], total["reporting"], total["variance_pct"]) == (0, 1, -100)
    html = render_lp_report(view)
    assert '<p class="value">0</p>' in html and "-100%" in html
    assert "1 company reporting" in html and "no eligible actuals" not in html


def test_matched_variance_is_ratio_of_sums_not_mean_of_percentages():
    _file("A", "expected", 100)
    _file("A", "actual", 0)
    _file("B", "expected", 900)
    _file("B", "actual", 900)
    total, = lp_report_view()["totals"]
    assert total["matched"] == 2 and total["variance_pct"] == -10


def test_zero_baseline_and_missing_value_do_not_fabricate_change():
    _file("A", "expected", 0)
    _file("A", "actual", 120)
    _file("B", "actual", None)
    view = lp_report_view()
    total, = view["totals"]
    assert (total["expected_count"], total["reporting"], total["matched"]) == (1, 1, 0)
    assert total["variance_pct"] is None
    html = render_lp_report(view)
    assert "no comparable pairs" in html and "1 company reporting" in html


@pytest.mark.parametrize("baseline,reported", [("students", "farmers"), ("people", "students")])
def test_incompatible_populations_keep_their_own_totals(baseline, reported):
    _file("A", "expected", 100, who=baseline)
    _file("A", "actual", 900, who=reported)
    row = _row()
    assert "stakeholder changed" in row["status"] and row.get("variance_pct") is None
    view = lp_report_view()
    assert {(t["expected"], t["actual"], t["matched"]) for t in view["totals"]} == {(100, 0, 0), (0, 900, 0)}
    html = render_lp_report(view)
    assert f"person-years ({reported})" in html and "+800%" not in html


@pytest.mark.parametrize("baseline,reported", [("tCO2e", "kgCO2e"), ("MW", "mW")])
def test_units_are_never_assumed_convertible(baseline, reported):
    _file("A", "expected", 100, outcome="climate", unit=baseline, who=baseline)
    _file("A", "actual", 900, outcome="climate", unit=reported, who=reported)
    row = _row()
    assert "unit changed" in row["status"] and row.get("variance_pct") is None
    by_unit = {t["unit"]: t for t in lp_report_view()["totals"]}
    assert by_unit[baseline]["reporting"] == 0
    assert by_unit[reported]["actual"] == 900 and by_unit[reported]["matched"] == 0


@pytest.mark.parametrize("earlier,later", [
    ("2024", "2025"), ("FY 2024", "FY2025"), ("Q4 2024", "2025-Q1"),
    ("2025-02", "2025-12"), ("2024-02-28", "2024-02-29"),
])
def test_backfilled_periods_do_not_displace_newer_results_and_revisions_win(earlier, later):
    _file("A", "expected", 100, later)
    _file("A", "expected", 200, earlier)
    _file("A", "actual", 111, later)
    _file("A", "actual", 105, later)
    _file("A", "actual", 900, earlier)
    row = _row()
    assert row["expected"]["p50"] == 100 and row["actual"]["p50"] == 105
    assert row["variance_pct"] == 5
    assert company_timeline("A")["outcomes"][-1]["period"] == earlier  # no history rewrite


@pytest.mark.parametrize("ambiguous", ["2025-02-29", "2025-13", "Q5 2025", "FY2025", "April", ""])
def test_ambiguous_series_is_shown_but_not_summed_or_compared(ambiguous):
    _file("A", "expected", 100)
    _file("A", "actual", 105)
    _file("A", "actual", 150, ambiguous)
    row = _row()
    assert row["actual"]["p50"] == 150 and row.get("variance_pct") is None
    assert "unclear or mixed periods" in row["status"]
    view = lp_report_view()
    assert view["totals"][0]["reporting"] == 0
    assert "150 person-years" in render_lp_report(view)


def test_different_period_types_are_not_matched_or_added_together():
    _file("A", "expected", 100, "2025")
    _file("A", "actual", 25, "Q1 2025")
    assert "period basis changed" in _row()["status"]
    assert {t["period_type"] for t in lp_report_view()["totals"]} == {"year", "quarter"}


def test_actual_older_than_baseline_is_visible_but_not_compared():
    _file("A", "expected", 100, "2025")
    _file("A", "actual", 95, "2024")
    assert "predates baseline" in _row()["status"]
    total, = lp_report_view()["totals"]
    assert total["actual"] == 95 and total["variance_pct"] is None
