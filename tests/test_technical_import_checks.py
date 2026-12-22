"""Internal spreadsheet diagnostics: scoped, translated and faithful to saved inputs."""
from copy import deepcopy

import pytest

from impact_vision.impact.report_templates.technical_report import render_technical_report


def _panel(quality, lang="en"):
    data = {"audience": "ic", "metric_import_quality": quality}
    before = deepcopy(data)
    html = render_technical_report(data, lang=lang)
    assert data == before
    return html.split('<section class="imports"', 1)[1].split("</section>", 1)[0]


@pytest.mark.parametrize(("lang", "heading", "excluded", "action", "row"), [
    ("en", "Spreadsheet checks", "Excluded from scoring", "Reconcile units", "Row 4"),
    ("zh-HK", "試算表匯入檢查", "未納入評分", "請核對單位", "行號 4"),
    ("zh-CN", "电子表格导入检查", "未纳入评分", "请核对单位", "行号 4"),
])
def test_saved_imports_localize_actions_and_keep_measured_zero(lang, heading, excluded, action, row):
    panel = _panel({
        "rows": 5, "selected_count": 1, "excluded_count": 2, "warning_count": 3,
        "warnings": [
            {"code": "unit_conflict", "source": r"C:\Private\KPI & Goals.xlsx", "sheet": "Q4 detail", "row": 4,
             "metric_id": "OI4112", "excluded": True, "message": "SECRET RAW TEXT"},
            {"code": "missing_period", "source": "figures.csv", "row": 5, "excluded": False},
            {"code": "SECRET CODE", "metric_id": "<script>SECRET</script>", "source": "private@example.com.csv"},
        ],
        "selected": [{"metric_id": "PI4060", "value": 0, "period": "FY2025", "unit": "people",
                      "source": "/private/folder/figures.csv", "row": 5}],
    }, lang)
    for value in (heading, excluded, row, action, "OI4112", "KPI &amp; Goals.xlsx", "Q4 detail", "figures.csv",
                  "PI4060", "FY2025", "people", "<td>0</td>", "<dd>2</dd>", "<dd>3</dd>"):
        assert value in panel
    assert panel.count(f"<span> · {excluded}</span>") == 1
    for raw in ("SECRET", "<script>", "@example.com", "Private", "/private/", "verified", "Approved"):
        assert raw not in panel


def test_clean_spreadsheet_is_not_an_approval_or_an_excuse_to_guess_units():
    panel = _panel({"rows": 1, "selected_count": 1, "excluded_count": 0, "warning_count": 0,
                    "warnings": [], "selected": [{"metric_id": "OI4112", "value": 0.00123}]})
    assert "0.00123" in panel and panel.count("<dd>0</dd>") == 2
    assert panel.count("<td>—</td>") == 2 and "tCO2e" not in panel
    assert "does not verify" in panel
    assert "Rows to review" not in panel and "Approved" not in panel


def test_missing_metadata_and_unknown_counts_never_generate_zeroes():
    for data in ({}, {"metric_import_quality": {}}, {"metric_import_quality": {"rows": False}}):
        assert 'id="import-checks"' not in render_technical_report(data)
    panel = _panel({"rows": 5, "warning_count": -1, "selected": [{"value": False}]})
    assert panel.count("<dd>—</dd>") == 3 and ">0<" not in panel
    panel = _panel({"selected": [{"value": "Sensitive free text"}]})
    assert "Text withheld" in panel and "Sensitive free text" not in panel


def test_omissions_use_recorded_counts_instead_of_guessing_from_short_samples():
    panel = _panel({"rows": 74, "selected_count": 13, "warning_count": 61,
                    "warnings": [{"code": "invalid_value"}] * 50,
                    "selected": [{"metric_id": "PI4060", "value": 1000.25}] * 13})
    assert panel.count("Check the value and required format.") == 5
    assert panel.count("1,000.25") == 5
    assert "Additional warnings not shown: 56" in panel
    assert "Additional selected metrics not shown: 8" in panel


@pytest.mark.parametrize("audience", ["public", "lp", "regulator"])
def test_spreadsheet_checks_never_enable_an_external_technical_report(audience):
    with pytest.raises(ValueError, match="internal"):
        render_technical_report({"audience": audience, "metric_import_quality": {"rows": 5}})
