"""An explicit OI6525 mandate is a separate criterion, not a default assumption."""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from impact_vision.impact.deal_gate import FATALITIES_CHECK, evaluate_deal
from impact_vision.impact.fund_thesis import AdverseThresholds, FundThesis, load_fund_thesis
from impact_vision.impact.metric_import import import_metrics, merge_imports
from impact_vision.impact.models import Assessment, Company
from impact_vision.impact.pipeline import assess_files, sample_deck_path
from impact_vision.impact.report_templates.decision_report import render_decision_report


def _sheet(tmp_path, rows, *, name="safety.csv", header="Metric,Value,Period,Unit"):
    path = tmp_path / name
    path.write_text(f"{header}\n{rows}\n", encoding="utf-8")
    return path


def _check(imported, limit=0):
    assessment = Assessment(company=Company(name="Example", reported_metrics=imported.metrics))
    thesis = FundThesis(adverse_thresholds=AdverseThresholds(worker_fatality_max_per_year=limit))
    score = evaluate_deal(assessment, thesis, metric_import=imported)
    return next(c for c in score.checks if c.name == FATALITIES_CHECK)


@pytest.mark.parametrize(("row", "value", "state"), [
    ("OI6525,0,FY2023,cases", 0, "ready"),
    ("OI6525,1,FY2023,cases", 1, "fails_thesis"),
    ("OI6525,,FY2023,cases", None, "evidence_plan"),
])
def test_explicit_policy_flows_through_scorecard_memo_and_gate(tmp_path, row, value, state):
    policy = tmp_path / "policy.yaml"
    policy.write_text("adverse_thresholds:\n  worker_fatality_max_per_year: 0\n", encoding="utf-8")
    sheet = _sheet(tmp_path, "OI6525,0,FY2022,cases\n" + row)
    bundle = assess_files([sample_deck_path("pig-farm"), sheet], thesis_path=policy)
    data = bundle.report_data
    check = next(c for c in data["decision"]["checks"] if c["name"] == FATALITIES_CHECK)
    assert check["threshold"] == 0 and check["actual"] == value
    assert check["data_gap"] == (value is None)
    assert check["status"] == ("pass" if value == 0 else "fail")
    impact = data["expected_impact"]
    assert impact["gate"]["state"] == state
    if value is not None:
        assert "FY2023" in check["message"]
    if state == "fails_thesis":
        assert bundle.scorecard.overall_status == "fail"
        assert check["message"] in impact["gate"]["reasons"]
        assert "OI6525" in render_decision_report(data, audience="ic")
        assert not bundle.summary()["suggested_conditions"]
    if state == "evidence_plan":
        assert impact["gate"]["plan"] == impact["evidence_plan"]
        assert impact["gate"]["plan"][0]["kind"] == "worker_fatalities"
        assert "OI6525" in bundle.summary()["recommendation"]


@pytest.mark.parametrize("rows", [
    "OI3757,0,2023,cases", "OI6525,0,2023-Q4,cases", "OI6525,0,,cases",
    "OI6525,0,2023,", "OI6525,0,2023,%", "OI6525,1,2023,per 1000 workers",
    "OI6525,-1,2023,cases", "OI6525,0.25,2023,count", "OI6525,unknown,2023,count",
    "OI6525,0,2022,cases\nOI6525,,2023,cases", "OI6525,0,2022,cases\nOI6525,0,unknown,cases",
    "OI6525,0,2022,cases\nOI6525,0,2023,cases\nOI6525,1,2023,cases",
    "OI6525,0,2022,cases\nOI6525,0,2023-Q4,cases", "OI6525,0,2022,cases\nOI6525,1,2023,count",
    f"OI6525,0,{datetime.now(timezone.utc).year},cases", "OI6525,0,FY9999,cases",
])
def test_unsupported_count_or_period_is_an_evidence_gap(tmp_path, rows):
    check = _check(merge_imports([import_metrics(_sheet(tmp_path, rows))]))
    assert check.data_gap and check.status == "fail" and check.actual is None


@pytest.mark.parametrize(("header", "row"), [
    ("Metric,Value,Year,Unit,Basis", "OI6525,0,2023,cases,target"),
    ("Metric,Value,Year,Unit,Status", "OI6525,0,2023,cases,forecast"),
    ("Metric,Value,Year,Unit,Notes", "OI6525,0,2023,cases,projected"),
    ("Metric,Target,Year,Unit", "OI6525,0,2023,cases"),
    ("Metric,Value,Year,Unit", "OI6525 (forecast),0,2023,cases"),
])
def test_non_actual_entries_never_satisfy_the_policy(tmp_path, header, row):
    imported = merge_imports([import_metrics(_sheet(tmp_path, row, header=header))])
    assert "OI6525" not in imported.selected
    assert _check(imported).data_gap


def test_threshold_inclusive_and_latest_valid_actual_wins(tmp_path):
    annual = import_metrics(_sheet(tmp_path, "OI6525,1,2023,count,actual", header="ID,Actual,FY,Unit,Status"))
    old = import_metrics(_sheet(tmp_path, "OI6525,2,FY2022,count", name="prior.csv"))
    for order in ([old, annual], [annual, old]):
        imported = merge_imports(order)
        check = _check(imported, limit=1)
        assert check.status == "pass" and check.actual == 1 and "FY2023" in check.message
        assert _check(imported, limit=0).status == "fail"
    assert _check(merge_imports([annual], overrides={"OI6525"})).data_gap


def test_no_default_thesis_or_flat_metric_clearance():
    assessment = Assessment(company=Company(name="Example", reported_metrics={"OI6525": 0}, reporting_period="2023"))
    limits = AdverseThresholds(worker_fatality_max_per_year=0)
    for thesis in (FundThesis(), FundThesis(is_example=True, adverse_thresholds=limits),
                   FundThesis(is_default=True, adverse_thresholds=limits)):
        assert not any(c.name == FATALITIES_CHECK for c in evaluate_deal(assessment, thesis).checks)
    result = evaluate_deal(assessment, FundThesis(adverse_thresholds=limits))
    assert result.display_status == "INSUFFICIENT EVIDENCE" and result.checks[0].actual is None
    for invalid in (False, -1, 0.25):
        with pytest.raises(ValidationError):
            AdverseThresholds(worker_fatality_max_per_year=invalid)


@pytest.mark.parametrize("contents", ["bad: [", "[]", "fund: false", "unknown_only: true", ""])
def test_unreadable_or_invalid_explicit_mandate_never_uses_placeholder(tmp_path, contents):
    mandate = tmp_path / "mandate.yaml"
    mandate.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError, match="Fund mandate|fund mandate"):
        load_fund_thesis(str(mandate))


def test_missing_explicit_or_env_mandate_fails_closed(tmp_path, monkeypatch):
    missing = tmp_path / "missing.yaml"
    with pytest.raises(FileNotFoundError, match="Fund mandate not found"):
        load_fund_thesis(str(missing))
    monkeypatch.setenv("IMPACT_VISION_FUND_THESIS", str(missing))
    with pytest.raises(FileNotFoundError, match="Fund mandate not found"):
        load_fund_thesis()
    policy = tmp_path / "policy.yaml"
    policy.write_text("adverse_thresholds:\n  worker_fatality_max_per_year: 0\n", encoding="utf-8")
    assert load_fund_thesis(str(policy)).adverse_thresholds.worker_fatality_max_per_year == 0
