"""Offline evidence handoff: scope, stable references, text safety and sample reconciliation."""

from __future__ import annotations

import csv
import json
from copy import deepcopy

import pytest

from impact_vision.impact.dd_checklist import DDChecklistResult, DDQuestion, DDQuestionMatch
from impact_vision.impact.evidence_request_register import REGISTER_COLUMNS, write_evidence_request_register
from impact_vision.impact.pipeline import assess_file, sample_deck_path, write_deliverables, write_gallery


@pytest.fixture(scope="module")
def solar():
    return assess_file(sample_deck_path("solar"))


@pytest.fixture
def example(solar):
    bundle = deepcopy(solar)
    answered = DDQuestion(id="A1", category="risk", question="Already addressed?")
    fund = DDQuestion(id="F1", category="impact_thesis", question="Private fund question?", ask="fund")
    bundle.dd = DDChecklistResult(
        total_questions=3,
        addressed=[DDQuestionMatch(question=answered)],
        fund_questions=[fund],
        unanswered=[
            DDQuestion(id="T2", category="impact_thesis", question="Who benefits?", priority="low"),
            DDQuestion(id="R1", category="risk", question="Where is the audit?", priority="high",
                       follow_up="Who performed it?"),
        ],
    )
    bundle.report_data["expected_impact"]["evidence_plan"] = [
        {"kind": "comparison", "action": "Identify a comparison group.", "why": "No baseline."},
        {"kind": "conflict", "action": "Reconcile 0 and 15.", "why": "The figures differ."},
    ]
    return bundle


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f)
        assert tuple(rows.fieldnames) == REGISTER_COLUMNS
        return list(rows)


def test_questions_are_open_not_received_or_approved(example, tmp_path):
    rows = _read(write_evidence_request_register(example, tmp_path / "register.csv"))
    assert [r["Question ID"] for r in rows] == ["", "", "R1", "T2"]
    assert [r["Priority"] for r in rows] == ["Plan 1", "Plan 2", "High", "Low"]
    assert "Reconcile 0 and 15." == rows[1]["Request"]
    assert rows[1]["Rationale"] == "The figures differ."
    assert rows[2]["Suggested evidence"] == "Third-party audit / verification letter"
    assert rows[2]["Follow-up"] == "Who performed it?"
    assert "not an adverse finding" in rows[2]["Rationale"]
    for row in rows:
        assert row["Status"] == "Open" and "Internal only" in row["Use"]
        assert all(row[col] == "" for col in ("Owner", "Due date", "Response", "Source reference"))


def test_references_stable_when_order_changes_and_duplicate_ids_are_distinguishable(example, tmp_path):
    path = tmp_path / "register.csv"
    original = _read(write_evidence_request_register(example, path))
    example.report_data["expected_impact"]["evidence_plan"].reverse()
    example.dd.unanswered.reverse()
    reordered = _read(write_evidence_request_register(example, path))
    assert {r["Request"]: r["Request ID"] for r in original} == {r["Request"]: r["Request ID"] for r in reordered}
    example.dd.unanswered.append(example.dd.unanswered[0])
    rows = _read(write_evidence_request_register(example, path))
    assert len({r["Request ID"] for r in rows}) == len(rows) == 5


def test_cells_remain_text_even_with_quotes_controls_and_formula_prefixes(example, tmp_path):
    example.company.name = "\ufeff\t＝1+1"
    example.dd.unanswered = [
        DDQuestion(id="+1", category="risk", question='  =1+1, "資料"\r\nnext', follow_up="\u200b@name"),
        DDQuestion(id="", category="risk", question="－2+1"),
    ]
    plan = example.report_data["expected_impact"]["evidence_plan"]
    plan[:] = [{"kind": "-risk", "action": "\n＋1+1", "why": " @text"}]
    path = write_evidence_request_register(example, tmp_path / "requests.csv")
    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and raw.count(b"\r\n") == 4 and b"\r\r\n" not in raw
    rows = _read(path)
    assert all(r["Company"].startswith("'") and r["Request"].startswith("'") for r in rows)
    assert rows[0]["Rationale"].startswith("'") and rows[0]["Topic"].startswith("'")
    question = next(r for r in rows if r["Question ID"])
    assert question["Question ID"] == "'+1" and question["Follow-up"].startswith("'")
    assert '"資料"' in question["Request"] and "next" in question["Request"]


def test_empty_result_produces_headers_not_a_fake_task(example, tmp_path):
    example.dd = DDChecklistResult(total_questions=0)
    example.report_data.pop("expected_impact")
    assert _read(write_evidence_request_register(example, tmp_path / "empty.csv")) == []


def test_spreadsheet_conflict_becomes_one_localized_open_request(example, tmp_path):
    warnings = [
        {"code": "value_conflict", "excluded": True, "metric_id": "OI2496", "source": "source-a.xlsx"},
        {"code": "unit_conflict", "excluded": True, "metric_id": "OI2496", "source": "source-b.csv"},
        {"code": "invalid_value", "excluded": True, "metric_id": "OI6525"},
    ]
    example.report_data["metric_import_quality"] = {"warnings": warnings}
    for lang in ("en", "zh-HK", "zh-CN"):
        warnings.reverse()
        path = write_evidence_request_register(example, tmp_path / f"{lang}.csv", lang=lang)
        added = [r for r in _read(path) if r["Origin"] == "Spreadsheet checks"]
        assert len(added) == 1 and added[0]["Request ID"] == "KPI-OI2496"
        assert added[0]["Status"] == "Open" and added[0]["Source reference"] == ""
        assert "OI2496" in added[0]["Request"] and "source-a.xlsx" not in added[0]["Request"]
        assert ("Reconcile" in added[0]["Request"]) == (lang == "en")


@pytest.mark.parametrize(("audience", "report_type"), [
    ("public", ""), ("lp", ""), ("regulator", ""), ("ic", "public_summary"), ("full", "lp_ready"),
])
def test_internal_only_even_if_called_directly(example, tmp_path, audience, report_type):
    example.report_data.update(audience=audience, report_type=report_type)
    with pytest.raises(ValueError, match="internal"):
        write_evidence_request_register(example, tmp_path / "blocked.csv")
    files = write_deliverables(example, tmp_path, include_docx=False)
    assert not any(p.suffix == ".csv" for p in files)
    assert not list(tmp_path.glob("*.csv"))


def test_sunpath_reconciles_to_the_full_checklist_and_plan(solar, tmp_path):
    bundle = deepcopy(solar)
    plan = bundle.report_data["expected_impact"]["evidence_plan"]
    files = write_deliverables(bundle, tmp_path, include_docx=False)
    figures, register = [p for p in files if p.suffix == ".csv"]
    assert figures.name.endswith("_data.csv") and register.name.endswith("_evidence_requests.csv")
    summary = next(p for p in files if p.name.endswith("_summary.json"))
    assert register.name in json.loads(summary.read_text(encoding="utf-8"))["files"]
    gallery = write_gallery([bundle], tmp_path).read_text(encoding="utf-8")
    assert register.name in gallery and "Evidence requests · internal" in gallery
    rows = _read(register)
    assert [r["Request"] for r in rows if r["Origin"] == "Evidence plan"] == [p["action"] for p in plan]
    checklist = {r["Question ID"]: r["Request"] for r in rows if r["Origin"] == "DD checklist"}
    assert checklist == {q.id: q.question for q in bundle.dd.unanswered}
    assert len({r["Request ID"] for r in rows}) == len(checklist) + len(plan) == len(rows)
    original = register.read_bytes()
    bundle.report_data["audience"] = "ic"
    for lang in ("zh-HK", "zh-CN"):
        localized = write_deliverables(bundle, tmp_path / lang, include_docx=False, lang=lang)
        translated = _read(next(p for p in localized if p.name.endswith("_evidence_requests.csv")))
        assert [r["Request ID"] for r in translated] == [r["Request ID"] for r in rows]
        assert translated[0]["Request"] != rows[0]["Request"]
    without = write_deliverables(bundle, tmp_path, include_docx=False, include_data=False)
    assert not any(p.suffix == ".csv" for p in without)
    assert register.read_bytes() == original
