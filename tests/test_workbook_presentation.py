"""Saved XLSX layout, numeric semantics and imported text."""

import openpyxl
import pytest

from impact_vision.impact.exports import CSV_HEADER, write_xlsx
from impact_vision.impact.pipeline import assess_file, sample_deck_path


def test_printable_screening_workbook_keeps_cells_and_units(tmp_path):
    data = assess_file(sample_deck_path("pig-farm")).report_data
    wb = openpyxl.load_workbook(write_xlsx(data, tmp_path / "screening.xlsx"))
    for sheet in wb:
        header = 3 if sheet.title == "Summary" else 1
        assert sheet.freeze_panes == f"A{header + 1}"
        assert sheet.auto_filter.ref.startswith(f"A{header}:")
        assert sheet.print_title_rows == f"$1:${header}"
        assert sheet.sheet_properties.pageSetUpPr.fitToPage
        assert sheet.page_setup.fitToWidth == 1 and sheet.page_setup.fitToHeight == 0
        assert sheet.page_setup.orientation == "landscape"
        assert not sheet.sheet_view.showGridLines
        assert sheet.cell(header, 1).alignment.wrap_text
        assert "Not independent assurance" in sheet.oddFooter.left.text
    summary = wb["Summary"]
    assert "not independent assurance" in summary["A2"].value
    assert summary["B4"].value == data["company"]["name"]
    assert summary["B9"].value == data["expected_impact"]["gate"]["label"]
    assert summary["B9"].font.bold and summary["B9"].alignment.horizontal == "center"
    cells = {key.value: value for key, value in summary.iter_rows(min_row=4)}
    assert cells["Methodology config hash"].value == data["methodology"]["config_hash"]
    coverage = cells["Core metric coverage (%)"]
    assert coverage.value == data["gap_analysis"]["coverage_percentage"]
    assert coverage.number_format == '0.0"%"'  # 17.6 is 17.6%, not 1,760%
    assert wb["Impact factors"]["F2"].number_format == "0.0%"  # fractional share
    assert [cell.value for cell in wb["All figures"][1]] == CSV_HEADER
    assert "not measured outcomes" in dict(wb["Methodology"].values)["Interpretation"]


def test_imported_text_stays_literal_and_wrapped_after_reopen(tmp_path):
    long_text = "農戶採用太陽能系統。" * 12 + "\nSecond source line."
    data = {
        "company": {"name": "=1+1"},
        "impact_claims": [{"text": long_text}, {"text": "=SUM(1,2)"}, {"text": "#N/A"}],
    }
    book = openpyxl.load_workbook(write_xlsx(data, tmp_path / "quotes.xlsx"))
    claims = book["Claims"]
    assert claims["B2"].value == long_text and claims["B2"].alignment.wrap_text
    assert claims.row_dimensions[2].height > claims.row_dimensions[3].height
    assert claims["B3"].value == "=SUM(1,2)" and claims["B4"].value == "#N/A"
    assert book["Summary"]["B4"].value == "=1+1"
    assert not any(c.data_type in ("f", "e") for sheet in book for row in sheet for c in row)


@pytest.mark.parametrize(("points", "display"), [
    ((0.1, 0.3, 1.3), "0.1 – 1.3 tCO2e"),
    ((0, 0, 0), "0.0 – 0.0 tCO2e"),
    ((0.002, 0.1, 0.8), "2.0E-03 – 0.8 tCO2e"),
])
def test_outcomes_show_fractions_and_explicit_zeros(tmp_path, points, display):
    outcome = {"kind": "emissions", "unit": "tCO2e", **dict(zip(("p10", "p50", "p90"), points, strict=True))}
    data = {"expected_impact": {"outcomes": [outcome]}}
    wb = openpyxl.load_workbook(write_xlsx(data, tmp_path / "outcomes.xlsx"))
    summary = {field.value: value for field, value in wb["Summary"].iter_rows(min_row=4)}
    assert summary["Expected impact range (P10 – P90)"].value == display
    assert summary["Expected impact (P50)"].value == points[1]
    assert summary["Expected impact (P50)"].number_format == "#,##0.0"
    for cell, value in zip(wb["Expected impact"][2][2:5], points, strict=True):
        assert cell.value == value and cell.data_type == "n"
        assert cell.number_format == ("0.0E+00" if 0 < abs(value) < 0.05 else "#,##0.0")
