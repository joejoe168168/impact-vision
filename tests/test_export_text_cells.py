"""Company text written by any exporter stays text when the file is opened in a spreadsheet."""

import asyncio
import csv
import io
from types import SimpleNamespace

import openpyxl

from impact_vision.impact.exports import text_only
from impact_vision.tools.impact.pipeline_tool import PipelineInput, PipelineTool
from impact_vision.tools.impact.portfolio_tool import _to_csv

TEXT = '=HYPERLINK("http://example.org","x")'


class _Store:
    def list_pipeline(self):
        return [{"company_name": TEXT, "pipeline_stage": "screening", "notes": TEXT, "sdg_focus": [1], "tags": []}]


def test_rows_keep_numbers_and_quote_expressions():
    assert text_only([TEXT, -5, "-1,250.5", "plain"]) == ["'" + TEXT, -5, "-1,250.5", "plain"]
    assert text_only({"a": TEXT, "b": None}) == {"a": "'" + TEXT, "b": None}


def test_pipeline_exports(tmp_path):
    context = SimpleNamespace(cwd=tmp_path)
    tool = PipelineTool()
    out = asyncio.run(tool._handle_export_csv(PipelineInput(action="export_csv"), _Store(), context)).output
    row = next(csv.DictReader(io.StringIO(out)))
    assert row["company_name"].startswith("'=") and row["notes"].startswith("'=")

    args = PipelineInput(action="export_xlsx", output_path="p.xlsx")
    asyncio.run(tool._handle_export_xlsx(args, _Store(), context))
    cells = [c for r in openpyxl.load_workbook(tmp_path / "p.xlsx").active.iter_rows() for c in r]
    assert any(c.value == TEXT for c in cells)
    assert not any(c.data_type == "f" for c in cells)


def test_portfolio_csv():
    result = dict.fromkeys(("five_dim_score", "five_dim_grade", "what", "who", "how_much", "contribution", "risk",
                            "sdg_count", "gap_coverage", "metrics_reported"), 1)
    out = _to_csv([{**result, "name": TEXT, "sector": "fintech"}], {})
    assert next(csv.DictReader(io.StringIO(out)))["Company"].startswith("'=")


def test_ddq_workbook():
    from impact_vision.impact.ddq_responder import export_ddq

    data = export_ddq([{"qid": "1", "question": "Q", "draft_answer": TEXT, "evidence_citations": [],
                        "review_status": "pending"}], "xlsx")
    cells = [c for r in openpyxl.load_workbook(io.BytesIO(data)).active.iter_rows() for c in r]
    assert any(c.value == TEXT for c in cells) and not any(c.data_type == "f" for c in cells)
