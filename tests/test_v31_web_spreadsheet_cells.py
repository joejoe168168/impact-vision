"""Document text stays text in the Excel and CSV exports; numbers stay numbers."""
from __future__ import annotations

import csv
import io

import openpyxl
import pytest

from impact_vision.impact import exports

TEXTS = ['=1+2', '=HYPERLINK("http://example.org","x")', "+1+2", "-1+2", "@SUM(A1)", "\t=1+2", "\r=1+2", "\ttab",
         "＝1+2", " =1+2"]


def _data(text: str) -> dict:
    return {
        "company": {"name": text, "sector": text, "geography": text},
        "generated_at": text, "catalog_version": text,
        "impact_claims": [{"category": text, "text": text, "evidence_level": 3, "mapped_metrics": [text],
                           "extracted_by": text}],
        "gap_analysis": {"reported": [{"id": text, "name": text, "value": text},
                                      {"id": "OI1479", "name": "Net change", "value": "-1,250.5"}],
                         "missing": [{"id": text, "name": text}], "coverage_percentage": -5},
        "sdg_alignments": [{"goal": 7, "goal_name": text, "score": 40, "confidence": text,
                            "matched_metrics": [text], "matched_targets": [text]}],
        "five_dimensions": {"overall_score": 2.5, "overall_grade": text,
                            "what": {"dimension": text, "score": -1.5, "notes": text}},
        "negative_impacts": {"items": [{"impact": text, "stakeholder": text, "severity": 1, "likelihood": 1,
                                        "score": 1, "band": text, "evidence": [text], "pai": text}]},
    }


@pytest.mark.parametrize("text", TEXTS)
def test_no_workbook_cell_is_a_formula(tmp_path, text):
    book = openpyxl.load_workbook(exports.write_xlsx(_data(text), tmp_path / "out.xlsx"))
    seen = 0
    for sheet in book:
        for row in sheet.iter_rows():
            for cell in row:
                assert cell.data_type != "f", (sheet.title, cell.coordinate)
                if isinstance(cell.value, str) and exports._formula_like(cell.value):
                    assert cell.quotePrefix, (sheet.title, cell.coordinate)
                    seen += 1
    assert seen >= 8


def test_negative_numbers_stay_numeric(tmp_path):
    book = openpyxl.load_workbook(exports.write_xlsx(_data("plain"), tmp_path / "out.xlsx"))
    row = next(r for r in book["Gap Analysis"].iter_rows(values_only=True) if r[1] == "OI1479")
    assert row[3] == -1250.5 and row[5] == "-1,250.5"
    cells = [c for r in book["Gap Analysis"].iter_rows() for c in r if c.value == "-1,250.5"]
    assert cells and not cells[0].quotePrefix
    assert -5 in [r[1] for r in book["Summary"].iter_rows(values_only=True)]


@pytest.mark.parametrize("text", TEXTS)
def test_csv_quotes_expression_text(text):
    rows = list(csv.reader(io.StringIO(exports.to_csv(_data(text)))))
    for cell in (c for row in rows for c in row):
        assert not exports._formula_like(cell)
    assert any(cell.startswith("'") for row in rows for cell in row)


@pytest.mark.parametrize("value, expected", [("-5", "-5"), ("-1,250.5%", "-1,250.5%"), (-5, -5), (-2.5, -2.5),
                                             ("-5-2", "'-5-2"), ("+852 1234", "'+852 1234"), ("solar", "solar")])
def test_csv_numbers(value, expected):
    assert exports._csv_cell(value) == expected
