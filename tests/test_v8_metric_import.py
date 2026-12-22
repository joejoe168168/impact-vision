"""v8 W3.5: KPIs from Excel / CSV count as reported metrics."""
from __future__ import annotations

import pytest

from impact_vision.impact.metric_import import import_metrics
from impact_vision.impact.pipeline import assess_files

DECK = "# Sunlit Homes — Seed pitch\n\nSunlit Homes sells solar lanterns to off-grid households in Uganda.\n"


def test_csv_by_id_and_name_with_periods(tmp_path):
    sheet = tmp_path / "kpis.csv"
    sheet.write_text("Indicator,Value,Year\nPI4060,9000,2023\nPI4060,12000,2024\n"
                     "Client Individuals: Provided New Access,4100,2024\nHappiness index,7,2024\n", encoding="utf-8")
    result = import_metrics(sheet)
    assert result.metrics["PI4060"] == 12000
    assert result.metrics["PI2822"] == 4100
    assert result.series["PI4060"] == [("2023", 9000), ("2024", 12000)]
    assert result.unmatched == ["Happiness index"]


def test_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["IRIS ID", "Reported value", "Unit"])
    ws.append(["OI2764", 1800, "tCO2e"])
    path = tmp_path / "kpis.xlsx"
    wb.save(path)
    assert import_metrics(path).metrics == {"OI2764": 1800}


def test_spreadsheet_metrics_feed_the_assessment(tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text(DECK, encoding="utf-8")
    sheet = tmp_path / "kpis.csv"
    sheet.write_text("metric,value\nPI4060,12000\nOI2764,1800\n", encoding="utf-8")
    bundle = assess_files([deck, sheet])
    assert bundle.company.reported_metrics["PI4060"] == 12000
    assert bundle.report_data["metric_import"][0]["matched"] == ["OI2764", "PI4060"]
    with pytest.raises(ValueError):
        assess_files([sheet])


def _csv(tmp_path, body, name="kpis.csv", header="metric,value,period,unit"):
    path = tmp_path / name
    path.write_text(f"{header}\n{body}", encoding="utf-8")
    return path


def _deck(tmp_path):
    deck = tmp_path / "deck.md"
    deck.write_text(DECK, encoding="utf-8")
    return deck


@pytest.mark.parametrize("old,new", [
    ("Q4 2024", "Q1 2025"), ("H2 2024", "2025-H1"), ("FY 2024", "FY2025"),
    ("2024-12", "2025-02"), ("2024-02-29", "2025-01-01"),
])
def test_period_order_not_text_or_row_order_and_zero_is_data(tmp_path, old, new):
    sheet = _csv(tmp_path, f"PI4060,0,{new},people\nPI4060,900,{old},people\n")
    result = import_metrics(sheet)
    assert result.metrics == {"PI4060": 0}
    assert result.series["PI4060"] == [(old, 900), (new, 0)]
    assert result.selected["PI4060"].row == 2


def test_paired_deck_merges_by_date_not_upload_order_and_preserves_provenance(tmp_path):
    deck = _deck(tmp_path)
    latest = _csv(tmp_path, "\nPI4060,0,2025,people\nPI2822,55,2025,people\n", "a.csv")
    prior = _csv(tmp_path, "PI4060,500,2024,people\nPI2822,18,2025,people\n", "b.csv")
    forward = assess_files([deck, latest, prior])
    reverse = assess_files([prior, latest, deck])
    for bundle in (forward, reverse):
        assert bundle.company.reported_metrics["PI4060"] == 0
        assert "PI2822" not in bundle.company.reported_metrics
        quality = bundle.report_data["metric_import_quality"]
        assert (quality["rows"], quality["selected_count"], quality["excluded_count"]) == (4, 1, 2)
        assert quality["warning_count"] == 2
        assert {w["code"] for w in quality["warnings"]} == {"value_conflict"}
        assert quality["selected"] == [{"metric_id": "PI4060", "value": 0, "unit": "people",
                                        "period": "2025", "source": "a.csv", "sheet": "", "row": 3}]
    assert forward.report_data["metric_import_quality"] == reverse.report_data["metric_import_quality"]
    assert forward.report_data["metric_import"][1]["observations"][0]["unit"] == "people"


@pytest.mark.parametrize("first,second,code", [
    ("100,2025,people", "125,2025,people", "value_conflict"),
    ("100,Q1 2025,people", "125,2025-Q1,people", "value_conflict"),
    ("100,,people", "125,,people", "value_conflict"),
    ("100,2024,people", "125,FY2025,people", "mixed_periods"),
    ("100,2024,people", "125,2025-Q1,people", "mixed_periods"),
    ("100,2024,people", "125,2025,households", "unit_conflict"),
    ("100,2024,MW", "125,2025,mW", "unit_conflict"),
    ("100,2024,people", "125,2025,", "unit_conflict"),
])
def test_incompatible_rows_remain_reviewable_but_unscored(tmp_path, first, second, code):
    result = import_metrics(_csv(tmp_path, f"PI4060,{first}\nPI4060,{second}\n"))
    assert not result.metrics
    assert len(result.series["PI4060"]) == 2
    assert {w["code"] for w in result.warnings} == {code}
    assert result.quality()["excluded_count"] == 2


def test_dated_beats_undated_and_unclear_periods_are_not_guessed(tmp_path):
    result = import_metrics(_csv(tmp_path, "PI4060,100,2024,people\nPI4060,500,,people\n"
                                 "PI2822,700,2025-02-29,people\nOI2764,0,,tCO2e\n"))
    assert result.metrics == {"PI4060": 100, "OI2764": 0}
    assert {(w["metric_id"], w["code"], w["excluded"]) for w in result.warnings} == {
        ("PI4060", "missing_period", True), ("PI2822", "invalid_period", True),
        ("OI2764", "missing_period", False),
    }


def test_real_excel_percent_cells_and_csv_literal_agree_and_do_not_double_scale(tmp_path):
    from datetime import date

    import openpyxl

    book = openpyxl.Workbook()
    ws = book.active
    ws.title = "Annual KPIs"
    ws.append(["IRIS+ ID", "Actual", "Date", "Units"])
    ws.append(["OI2840", 0.29, date(2025, 12, 31), "%"])
    ws["B2"].number_format = "0.0%"
    ws.append(["OI5660", 0.29, date(2025, 12, 31), "%"])
    ws["B3"].number_format = '0.00"%"'  # literal suffix, not an Excel scaling format
    path = tmp_path / "z.xlsx"
    book.save(path)
    csv = _csv(tmp_path, "OI2840,29%,2025-12-31,\n")
    result = import_metrics(path)
    assert result.metrics == {"OI2840": 29, "OI5660": 0.29}
    bundle = assess_files([_deck(tmp_path), path, csv])
    quality = bundle.report_data["metric_import_quality"]
    assert quality["selected_count"] == 2 and not quality["warnings"]
    assert quality["selected"][0] == {
        "metric_id": "OI2840", "period": "2025-12-31", "unit": "%", "value": 29,
        "source": "z.xlsx", "sheet": "Annual KPIs", "row": 2,
    }
    assert bundle.company.reported_metrics["OI2840"] == 29


def test_no_guessing_a_bare_fraction_is_percent(tmp_path):
    result = import_metrics(_csv(tmp_path, "OI2840,29%,2024,\nOI2840,0.30,2025,\nOI5660,0.25,2025,\n"))
    assert result.metrics == {"OI5660": 0.25}
    assert {w["code"] for w in result.warnings} == {"unit_conflict"}


def test_unknown_or_invalid_cells_cannot_score_or_pollute_json(tmp_path):
    import json

    sheet = _csv(tmp_path, "PI9999,1000,2025,people\nPI4060,NaN,2025,people\n"
                 "OI2764,-Infinity,2025,tCO2e\nOI5660,1e999,2025,\nOI2840,not-a-number,2025,\n"
                 "PI2822,0,2025,people\n")
    result = import_metrics(sheet)
    assert result.metrics == {"PI2822": 0}
    assert result.unmatched == ["PI9999"]
    bundle = assess_files([_deck(tmp_path), sheet])
    assert not ({"PI9999", "PI4060", "OI2764", "OI5660", "OI2840"} & bundle.company.reported_metrics.keys())
    quality = bundle.report_data["metric_import_quality"]
    assert (quality["rows"], quality["excluded_count"], quality["selected_count"]) == (6, 5, 1)
    assert {w["code"] for w in quality["warnings"]} == {"unknown_metric", "invalid_value"}
    json.dumps([quality, bundle.report_data["metric_import"]], allow_nan=False)


def test_quality_summary_is_bounded_and_caller_has_priority(tmp_path):
    sheet = _csv(tmp_path, "PI4060,50,2025,people\n" + "Unknown,3,2025,people\n" * 65)
    bundle = assess_files([_deck(tmp_path), sheet], reported_metrics={"PI4060": 12})
    assert bundle.company.reported_metrics["PI4060"] == 12
    quality = bundle.report_data["metric_import_quality"]
    assert (quality["rows"], quality["warning_count"], quality["excluded_count"]) == (66, 66, 66)
    assert not quality["selected"] and len(quality["warnings"]) == 50
    assert quality["warnings"][0]["code"] == "caller_override"


def test_headerless_and_fiscal_headers_preserve_meaning(tmp_path):
    from impact_vision.impact.metric_import import merge_imports

    headerless = tmp_path / "history.csv"
    headerless.write_text("PI4060,10,2025,people\n", encoding="utf-8")
    fiscal = _csv(tmp_path, "PI4060,20,2025,people\n", header="metric,value,FY,unit")
    original = import_metrics(headerless)
    assert original.metrics == {"PI4060": 10}
    result = merge_imports([original, import_metrics(fiscal)])
    assert not result.metrics and {w["code"] for w in result.warnings} == {"mixed_periods"}


def test_latest_conflict_never_revives_superseded_history_or_blames_older_rows(tmp_path):
    from impact_vision.impact.metric_import import merge_imports

    a = _csv(tmp_path, "PI4060,120,2025,people\nPI4060,50,2024,people\nPI2822,12,2024,people\n")
    b = _csv(tmp_path, "PI4060,130,2025,people\nPI2822,15,2024,people\nPI2822,19,2025,people\n", "b.csv")
    merged = merge_imports([import_metrics(a), import_metrics(b)])
    assert merged.metrics == {"PI2822": 19}
    assert merged.quality()["excluded_count"] == 4
    assert {(w["source"], w["row"]) for w in merged.warnings} == {
        ("kpis.csv", 2), ("kpis.csv", 4), ("b.csv", 2), ("b.csv", 3),
    }


def test_blank_xlsx_value_is_not_zero_and_does_not_hide_an_earlier_report(tmp_path):
    import openpyxl

    book = openpyxl.Workbook()
    ws = book.active
    ws.append(["Metric", "Actual", "Year", "Unit"])
    ws.append(["PI4060", None, 2025, "people"])
    ws.append(["OI2840", 0.12, 2025, "%"])
    ws["B3"].number_format = "0%"
    path = tmp_path / "latest.xlsx"
    book.save(path)
    csv = _csv(tmp_path, "PI4060,440,2024,people\nPI2822,0,2025,people\n")
    bundle = assess_files([_deck(tmp_path), path, csv])
    quality = bundle.report_data["metric_import_quality"]
    assert [(o["metric_id"], o["value"], o["period"]) for o in quality["selected"]] == [
        ("OI2840", 12, "2025"), ("PI2822", 0, "2025"), ("PI4060", 440, "2024"),
    ]
    assert quality["excluded_count"] == 1
    warning, = quality["warnings"]
    assert (warning["source"], warning["row"], warning["code"]) == ("latest.xlsx", 2, "invalid_value")
