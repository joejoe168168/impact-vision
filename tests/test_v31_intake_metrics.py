"""Spreadsheets: only reported results in the metric's own unit score; the rest stays visible."""
from __future__ import annotations

from datetime import date

import pytest

from impact_vision.impact.consistency import find_conflicts
from impact_vision.impact.metric_import import import_metrics, merge_imports
from impact_vision.impact.pipeline import assess_files
from impact_vision.impact.report_templates.decision_report import render_decision_report
from impact_vision.impact.report_templates.technical_report import render_technical_report

AS_OF = date(2026, 12, 22)


def _import(tmp_path, text, name="kpis.csv", **kwargs):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return import_metrics(path, **({"as_of": AS_OF} | kwargs))


def _codes(result):
    return [(w["code"], w["excluded"]) for w in result.warnings]


@pytest.mark.parametrize("sheet", [
    "Metric ID,Value,Period,Type\nPI4060,4000,2024,Actual\nPI4060,60000,2027,Target\n",
    "Metric ID,Value,Period,Status\nPI4060,4000,2024,\nPI4060,60000,2025,Forecast\n",
    "Metric ID,Value,Period,Scenario\nPI4060,4000,2024,Actual\nPI4060,60000,2025,Plan\n",
    "Metric ID,Value,Period\nPI4060,4000,2024\nPI4060,60000,2031\n",
    "Metric ID,Value,Period\nPI4060,4000,2024 actual\nPI4060,60000,2025 target\n",
    "Metric ID,Value,Period\nPI4060,4000,2024\nPI4060 (target),60000,2025\n",
    "Metric ID,Target,Actual\nPI4060,60000,4000\n",
    "Metric ID,Value (target),Value (actual)\nPI4060,60000,4000\n",
    "Metric ID,2024,2028 target\nPI4060,4000,60000\n",
    "指標,目標,實際\nPI4060,60000,4000\n",
])
def test_targets_and_future_periods_never_beat_actuals(tmp_path, sheet):
    result = _import(tmp_path, sheet)
    assert result.metrics == {"PI4060": 4000}
    withheld, = (w for w in result.warnings if w["excluded"])
    assert withheld["code"] == "not_actual" and withheld["value"] == 60000 and "60000" in withheld["message"]


def test_a_sheet_of_targets_only_imports_nothing(tmp_path):
    assert not _import(tmp_path, "Metric ID,2027 target\nPI4060,60000\n").metrics


@pytest.mark.parametrize(("sheet", "value"), [
    ("Metric ID,2022,2023,2024\nPI4060,1000,2000,4000\n", 4000),
    ("Metric ID,2024,2023,2022\nPI4060,4000,2000,1000\n", 4000),
    ("Metric ID,FY23,FY24,FY31\nPI4060,2000,4000,9000\n", 4000),
    ("Metric ID,2022/23,2023/24\nPI4060,2000,4000\n", 4000),
    ("Metric ID,Q3 2024,Q4 2024\nPI4060,2000,4000\n", 4000),
    ("Metric ID,Nov-24,Dec-24\nPI4060,2000,4000\n", 4000),
    ("Metric ID,2023,2024,Total\nPI4060,2000,4000,6000\n", 4000),
    ("Acme KPI sheet\n\nMetric ID,2023,2024\nPI4060,2000,4000\n", 4000),
])
def test_wide_sheets_use_the_latest_reported_column(tmp_path, sheet, value):
    assert _import(tmp_path, sheet).metrics == {"PI4060": value}


def test_wide_xlsx_with_a_merged_two_line_heading(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    ws = book.active
    for row in (["Metric ID", 2024, None, 2028], [None, "Target", "Actual", "Target"], ["PI4060", 9000, 4000, 60000],
                ["OI2840", 0.3, 0.25, 0.5]):
        ws.append(row)
    ws.merge_cells("B1:C1")
    for cell in ws[4][1:]:
        cell.number_format = "0%"
    path = tmp_path / "wide.xlsx"
    book.save(path)
    result = import_metrics(path, as_of=AS_OF)
    assert result.metrics == {"PI4060": 4000, "OI2840": 25}
    assert result.selected["PI4060"].period == "2024"
    assert _codes(result) == [("not_actual", True)] * 4


def test_missing_latest_value_in_a_wide_row_is_reported(tmp_path):
    result = _import(tmp_path, "Metric ID,2022,2023,2024\nPI4060,,2000,\n")
    assert result.metrics == {"PI4060": 2000}
    assert [(w["code"], w["period"]) for w in result.warnings] == [("invalid_value", "2024")]


def test_a_running_period_needs_an_explicit_actual_to_beat_a_completed_one(tmp_path):
    result = _import(tmp_path, "Metric ID,2025,2026\nPI4060,4000,900\n")
    assert result.metrics == {"PI4060": 4000} and _codes(result) == [("incomplete_period", True)]
    marked = _import(tmp_path, "Metric ID,Value,Period,Status\nPI4060,4000,2025,Actual\nPI4060,900,2026,Actual\n")
    assert marked.metrics == {"PI4060": 900}
    alone = _import(tmp_path, "Metric ID,Value,Period\nPI4060,900,2026\n")
    assert alone.metrics == {"PI4060": 900} and _codes(alone) == [("incomplete_period", False)]


def test_the_sheets_own_date_decides_what_is_future(tmp_path):
    sheet = "KPIs as of 31 March 2024\nMetric ID,Value,Period\nPI4060,4000,2023\nPI4060,60000,2025\n"
    assert _import(tmp_path, sheet, as_of=None).metrics == {"PI4060": 4000}


@pytest.mark.parametrize(("metric", "written", "unit", "value", "canonical"), [
    ("OI2764", 12, "ktCO2e", 12_000, "tCO2e"), ("OI2764", 1.2, "MtCO2e", 1_200_000, "tCO2e"),
    ("OI2764", 5000, "kg CO2e", 5, "tCO2e"), ("OI2764", 12, "thousand tonnes CO2e", 12_000, "tCO2e"),
    ("PI5842", 1.8, "GWh", 1_800, "MWh"), ("PI5842", 5000, "kWh", 5, "MWh"),
    ("PI4060", 45, "thousand", 45_000, ""), ("PI4060", 45, "'000 people", 45_000, "people"),
])
def test_scaled_units_are_converted_and_the_original_is_kept(tmp_path, metric, written, unit, value, canonical):
    result = _import(tmp_path, f"Metric ID,Value,Unit,Period\n{metric},{written},{unit},2024\n")
    assert result.metrics == {metric: value}
    chosen = merge_imports([result]).quality()["selected"][0]
    assert (chosen["unit"], chosen["original_value"], chosen["original_unit"]) == (canonical, written, unit)
    note, = merge_imports([result]).warnings
    assert note["code"] == "unit_converted" and not note["excluded"]


@pytest.mark.parametrize(("metric", "unit", "kept"), [
    ("OI2764", "tCO2e", "tCO2e"), ("PI5842", "MWh", "MWh"), ("PI4060", "people", "people"), ("PI5842", "GJ", "GJ"),
    ("PI4060", "per thousand people", "per thousand people"), ("OI2764", "kgCO2e/kWh", "kgCO2e/kWh"),
    ("PI4060", "kg", "kg"),
])
def test_other_units_are_left_alone(tmp_path, metric, unit, kept):
    result = _import(tmp_path, f"Metric ID,Value,Unit,Period\n{metric},12,{unit},2024\n")
    assert result.metrics == {metric: 12} and not result.warnings
    assert result.selected[metric].unit == kept and result.selected[metric].original_value is None


def test_scale_in_the_value_heading_and_same_quantity_in_two_units(tmp_path):
    assert _import(tmp_path, "Metric ID,Value (000s),Period\nPI4060,45,2024\n").metrics == {"PI4060": 45_000}
    same = _import(tmp_path, "Metric ID,Value,Unit,Period\nOI2764,12,ktCO2e,2024\nOI2764,12000,tCO2e,2024\n")
    assert same.metrics == {"OI2764": 12_000}  # no unit_conflict and no value_conflict


def test_mtco2e_in_capitals_is_ambiguous(tmp_path):
    result = _import(tmp_path, "Metric ID,Value,Unit,Period\nOI2764,12,MTCO2e,2024\n")
    assert not result.metrics and _codes(result) == [("invalid_value", True)]


@pytest.mark.parametrize("written", ["45.000", "1.234", "1.234.567"])
def test_european_thousands_are_withheld_not_guessed(tmp_path, written):
    result = _import(tmp_path, f"Metric ID;Value;Period\nPI4060;{written};2024\n")
    assert not result.metrics and _codes(result) == [("invalid_value", True)]


@pytest.mark.parametrize(("written", "value"), [("45.5", 45.5), ("0.125", 0.125), ("1234.567", 1234.567), ("45.00", 45),
                                                ('"45,000"', 45_000), ("12.500%", 12.5)])
def test_plain_decimals_still_import(tmp_path, written, value):
    assert _import(tmp_path, f"Metric ID,Value,Period\nOI2840,{written},2024\n").metrics == {"OI2840": value}


def test_a_numeric_excel_cell_is_never_ambiguous_and_rag_status_is_not_a_target(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    book.active.append(["Metric ID", "Value", "Period", "Status"])
    book.active.append(["PI4060", 45.125, 2024, "On target"])
    book.save(tmp_path / "n.xlsx")
    result = import_metrics(tmp_path / "n.xlsx", as_of=AS_OF)
    assert result.metrics == {"PI4060": 45.125} and not result.warnings


# --------------------------------------------------------------------------- deck against sheet

DECK = "# EduCo\nWe run schools in Kenya. {claim}\n"


def _bundle(tmp_path, claim, sheet, **kwargs):
    (tmp_path / "deck.md").write_text(DECK.format(claim=claim), encoding="utf-8")
    (tmp_path / "kpis.csv").write_text(sheet, encoding="utf-8")
    return assess_files([tmp_path / "deck.md", tmp_path / "kpis.csv"], name="EduCo", sector="education", **kwargs)


def test_deck_and_sheet_that_disagree_on_a_year_are_a_figure_conflict(tmp_path):
    data = _bundle(tmp_path, "We served 50,000 students in 2024.",
                   "Metric ID,Value,Period\nPI4060,5000,2024\n").report_data
    conflict, = data["figure_conflicts"]
    assert conflict["metric_id"] == "PI4060" and conflict["values"] == ["5,000", "50,000"]
    assert conflict["sources"][0]["sentence"] == "kpis.csv, row 2: PI4060 = 5,000 in 2024"
    assert data["expected_impact"]["evidence_plan"][0]["kind"] == "reconcile"
    html = render_decision_report(data)
    assert "Figures that disagree" in html and "5,000 and 50,000" in html


def test_table_claims_fiscal_years_and_superseded_sheet_periods_are_compared(tmp_path):
    table = "\n\n| Metric | 2023 | 2024 |\n|---|---|---|\n| Students served | 30,000 | 50,000 |"
    sheet = "Metric ID,2023,2024,2025\nPI4060,3000,5000,9000\n"
    assert _bundle(tmp_path, table, sheet).report_data["figure_conflicts"][0]["values"] == ["5,000", "50,000"]
    fiscal = _bundle(tmp_path, "We served 50,000 students in FY24.", "Metric ID,FY,Value\nPI4060,2024,5000\n")
    assert len(fiscal.report_data["figure_conflicts"]) == 1


@pytest.mark.parametrize(("claim", "sheet"), [
    ("We served 5,100 students in 2024.", "Metric ID,Value,Period\nPI4060,5000,2024\n"),       # within tolerance
    ("We served 50,000 students in 2024.", "Metric ID,Value,Period\nPI4060,5000,2023\n"),      # growth
    ("We served 50,000 students in 2024.", "Metric ID,Value,Period\nPI4060,5000,2024-Q4\n"),   # a quarter
    ("We aim to serve 50,000 students in 2024.", "Metric ID,Value,Period\nPI4060,5000,2024\n"),  # a target
    ("We served 5,000 students in 2024.", "Metric ID,Value,Period,Type\nPI4060,50000,2024,Target\n"),
])
def test_differences_with_an_explanation_are_not_conflicts(tmp_path, claim, sheet):
    assert _bundle(tmp_path, claim, sheet).report_data["figure_conflicts"] == []


def test_sheets_are_not_compared_with_each_other_or_across_units(tmp_path):
    claim = {"text": "Our solar plants avoided 12,000 tCO2e in 2024.", "category": "outcome"}
    same = _import(tmp_path, "Metric ID,Value,Unit,Period\nOI2764,12,ktCO2e,2024\n")
    assert find_conflicts([claim], same) == []
    lower = _import(tmp_path, "Metric ID,Value,Unit,Period\nOI2764,1.2,ktCO2e,2024\n")
    conflict, = find_conflicts([claim], lower)
    assert conflict["values"] == ["1,200 tCO2e", "12,000 tCO2e"]
    assert "written as 1.2 ktCO2e" in conflict["sources"][0]["sentence"]
    twice = _import(tmp_path, "Metric ID,Value,Period\nPI4060,5000,2024\nPI4060,9000,2024\n")
    assert find_conflicts([claim], twice) == []


def test_withheld_and_converted_figures_show_in_the_reports(tmp_path):
    bundle = _bundle(tmp_path, "We served 4,000 students in 2024.",
                     "Metric ID,Value,Unit,Period,Type\nOI2764,12,ktCO2e,2024,Actual\nPI4060,45.000,,2024,Actual\n"
                     "PI7954,900,,2024,Target\n")
    notes = " ".join(bundle.summary()["warnings"])
    assert "12 ktCO2e converted to 12,000 tCO2e" in notes and "“45.000” can be read as 45 or 45,000" in notes
    assert "900 is marked as a target" in notes
    assert "converted to 12,000 tCO2e" in render_decision_report(bundle.report_data)
    quality = bundle.report_data["metric_import_quality"]
    assert (quality["excluded_count"], quality["warning_count"], quality["selected_count"]) == (2, 3, 1)
    assert "Supply a reported actual, not a target or forecast." in render_technical_report(bundle.report_data)
