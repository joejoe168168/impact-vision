"""v8 Wave 3: the company record — stages, expected vs actual, review events."""
from __future__ import annotations


import pytest

from impact_vision.impact.company_record import (
    add_event,
    company_timeline,
    list_companies,
    set_stage,
)
from impact_vision.impact.pipeline import assess_document, save_bundle

DECK = """# Sunlit Homes — Seed pitch

Sunlit Homes sells solar lanterns to off-grid households in rural Uganda.

## Traction
- {reach} households served in 2024.
- Household lighting costs fell 35% versus their previous kerosene spend (customer survey, before and after).
"""


def _bundle(reach: str = "12,000"):
    return assess_document(DECK.format(reach=reach), name="Sunlit Homes")


def _actual_bundle(reach: str):
    from impact_vision.impact.expected_impact import assess_actual_impact

    bundle = _bundle(reach)
    bundle.report_data["expected_impact"] = assess_actual_impact(
        bundle.assessment.impact_claims, DECK.format(reach=reach),
        sector=bundle.company.sector, company_name=bundle.company.name,
    )
    return bundle


def test_assessment_is_filed_as_an_expectation_in_screening():
    save_bundle(_bundle())
    t = company_timeline("Sunlit Homes")
    assert t["stage"] == "screening" and len(t["assessments"]) == 1
    rec = t["outcomes"][0]
    assert rec["record_kind"] == "expected" and rec["outcome"] == "people" and rec["reach"] == 12_000
    assert t["expected_vs_actual"][0]["status"] == "no actual yet"


def test_post_investment_projections_do_not_replace_the_baseline_or_reported_actuals():
    baseline = save_bundle(_bundle(), stage="ic_review")
    projection = save_bundle(_bundle("2,000"), stage="invested", period="2025")
    t = company_timeline("Sunlit Homes")
    assert [r["record_kind"] for r in t["outcomes"]] == ["expected", "projection"]
    assert t["outcomes"][1]["assessment_id"] == projection
    assert t["transitions"][-1]["to_stage"] == "invested"
    row = t["expected_vs_actual"][0]
    assert row["expected"]["assessment_id"] == baseline
    assert row["actual"] is None and row["status"] == "no actual yet"

    actual = save_bundle(_actual_bundle("6,000"), source_label="Annual results", period="2025")
    save_bundle(_bundle("20,000"), stage="monitoring")
    row = company_timeline("Sunlit Homes")["expected_vs_actual"][0]
    assert row["expected"]["assessment_id"] == baseline
    assert row["actual"]["assessment_id"] == actual
    assert row["actual"]["source"] == "Annual results"


def test_legacy_mislabelled_forecasts_are_excluded_without_rewriting_history():
    from impact_vision.impact.storage import get_assessment_store

    save_bundle(_bundle())
    save_bundle(_bundle("2,000"), stage="invested")
    store = get_assessment_store()
    projection = store.list_outcome_records("Sunlit Homes")[-1]
    store.add_outcome_record("Sunlit Homes", {**projection, "record_kind": "actual"})
    t = company_timeline("Sunlit Homes")
    assert t["outcomes"][-1]["record_kind"] == "projection"
    assert t["expected_vs_actual"][0]["actual"] is None
    assert store.list_outcome_records("Sunlit Homes")[-1]["record_kind"] == "actual"


def test_invalid_stage_does_not_create_an_assessment_or_pipeline_entry():
    with pytest.raises(ValueError, match="Unknown stage"):
        save_bundle(_bundle(), stage="not-a-stage")
    assert not company_timeline("Sunlit Homes")["assessments"]
    assert not list_companies()


def test_partial_filing_failure_identifies_the_committed_snapshot(monkeypatch):
    from impact_vision.impact import company_record
    from impact_vision.impact.storage import get_assessment_store

    def fail(*args, **kwargs):
        raise OSError("filing unavailable")

    monkeypatch.setattr(company_record, "record_assessment", fail)
    with pytest.raises(RuntimeError, match="company record update failed") as error:
        save_bundle(_bundle())
    saved, = get_assessment_store().list_assessments()
    assert f"Assessment {saved['id']} saved" in str(error.value)


def test_reported_actuals_are_compared_after_investment():
    save_bundle(_bundle("12,000"))
    set_stage("Sunlit Homes", "invested", actor="IC", rationale="approved 2026-10")
    save_bundle(_actual_bundle("2,000"))  # the company served far fewer than expected
    t = company_timeline("Sunlit Homes")
    kinds = [r["record_kind"] for r in t["outcomes"]]
    assert kinds == ["expected", "actual"]
    row = t["expected_vs_actual"][0]
    assert row["status"] == "below the expected range" and row["variance_pct"] < -50
    assert any(e["kind"] == "stage" and e["target"] == "invested" for e in t["events"])
    assert [tr["to_stage"] for tr in t["transitions"]][-1] == "invested"


def test_review_events_and_ic_decision():
    save_bundle(_bundle())
    with pytest.raises(ValueError):
        add_event("Sunlit Homes", "approval", author="", text="ok")
    add_event("Sunlit Homes", "comment", author="Ann", text="Checked the survey sample (n=400).")
    t = add_event("Sunlit Homes", "approval", author="IC chair", text="Approved with an evidence plan.")
    assert t["ic_decision"]["author"] == "IC chair" and t["ic_decision"]["kind"] == "approval"
    with pytest.raises(ValueError):
        set_stage("Sunlit Homes", "launched")


def test_list_splits_portfolio_and_pipeline():
    save_bundle(_bundle())
    save_bundle(assess_document(DECK.format(reach="900").replace("Sunlit Homes", "Moonlit Co"), name="Moonlit Co"))
    set_stage("Moonlit Co", "monitoring")
    rows = {r["company"]: r for r in list_companies()}
    assert rows["Moonlit Co"]["portfolio"] and not rows["Sunlit Homes"]["portfolio"]
    assert rows["Sunlit Homes"]["expected_impact"]["unit"] == "depth-weighted household-years"


def test_schema_is_versioned(tmp_path):
    from impact_vision.impact.storage import SCHEMA_VERSION, AssessmentStore

    store = AssessmentStore(tmp_path / "old.db")
    assert store.schema_version == SCHEMA_VERSION >= 2
    AssessmentStore(tmp_path / "old.db")  # re-opening applies nothing twice
    assert store.schema_version == SCHEMA_VERSION


def test_web_api(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("IMPACT_VISION_API_KEY", raising=False)
    from impact_vision.web.app import app

    save_bundle(_bundle())
    with TestClient(app, base_url="http://127.0.0.1:8787") as client:
        assert client.get("/api/v1/chat/companies").json()["companies"][0]["company"] == "Sunlit Homes"
        t = client.get("/api/v1/chat/companies/Sunlit Homes").json()
        assert t["stage"] == "screening"
        moved = client.post("/api/v1/chat/companies/Sunlit Homes/stage", json={"stage": "ic_review", "actor": "Ann"})
        assert moved.status_code == 200 and moved.json()["stage"] == "ic_review"
        bad = client.post("/api/v1/chat/companies/Sunlit Homes/events", json={"kind": "approval", "author": ""})
        assert bad.status_code == 400
        assert client.get("/api/v1/chat/companies/Nobody").status_code == 404


def test_every_assessment_is_kept_as_history():
    save_bundle(_bundle("12,000"))
    save_bundle(_bundle("13,000"))
    assert len(company_timeline("Sunlit Homes")["assessments"]) == 2


def test_exit_assessment_and_lp_report_from_the_record():
    from impact_vision.impact.company_record import exit_assessment, lp_report_view, render_lp_report

    save_bundle(_bundle("12,000"))
    set_stage("Sunlit Homes", "invested", actor="IC")
    save_bundle(_actual_bundle("2,000"))
    out = exit_assessment("Sunlit Homes")
    assert 0 <= out["score"]["residual_score"] <= 100
    assert any(r["risk_id"].startswith("under-") for r in out["risks"])  # actual below the IC range
    assert [f["period"] for f in out["follow_ups"]] == ["12m", "24m", "36m"]
    view = lp_report_view("Test Fund")
    assert view["companies"][0]["company"] == "Sunlit Homes" and view["totals"]
    html = render_lp_report(view)
    assert "Expected vs actual" in html and "below the expected range" in html
    assert 'name="iptc:digitalsourcetype"' in html
    with pytest.raises(ValueError):
        exit_assessment("Nobody")
