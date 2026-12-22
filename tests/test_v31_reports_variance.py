"""0.31: variance explanations, negative impacts and editions in the LP report."""
from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact import annual_monitoring as am
from impact_vision.impact.company_record import (
    add_event,
    company_texts,
    lp_report_view,
    render_lp_report,
    review_company_text,
    set_stage,
)
from impact_vision.impact.identity import Identity, acting_as
from impact_vision.impact.pipeline import assess_file, sample_deck_path, save_bundle


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    from impact_vision.impact import state_store

    monkeypatch.setattr(state_store, "_STORE", state_store.MemoryStateStore())


SECRET = "Two county permits arrived late <b>."


def invest(deck: str = "solar") -> str:
    bundle = assess_file(sample_deck_path(deck))
    save_bundle(bundle)
    name = bundle.company.name
    set_stage(name, "invested", actor="Ivy Internal", rationale="approved")
    add_event(name, "approval", author="Dana Lee", text="Approved, subject to conditions")
    return name


def answer(company: str, period: str = "2026", **over: str) -> dict:
    made = am.create_request(company, period, contact_email="cfo@investee.example")
    return am.submit_response(made["token"], {"reach": "30,000", "depth_measure": "household energy spend",
                                              "depth_pct": "-25", "evidence": "before_after", "tco2e": "4000", **over})


def page(edition: str = "internal", **kw: str) -> str:
    return render_lp_report(lp_report_view("Fund", edition=edition, **kw))


def test_internal_edition_shows_drivers_explanation_and_a_review_mark():
    name = invest()
    answer(name, variance=SECRET)
    html = page()
    assert "reach -29% against plan (30,000 vs 42,000)" in html
    assert "Two county permits arrived late &lt;b&gt;." in html  # escaped
    assert "Needs review before external use" in html and "Internal edition" in html
    assert "Forced or child labour" in html and "no control described" in html


def test_no_explanation_is_said_out_loud():
    name = invest()
    answer(name)
    assert "No explanation supplied" in page() and "No explanation supplied" in page("external")


def test_external_edition_withholds_text_until_that_wording_is_reviewed():
    name = invest()
    answer(name, variance=SECRET)
    view = lp_report_view("Fund", edition="external")
    blob = json.dumps(view) + render_lp_report(view)
    for leak in ("county permits", "Dana Lee", "Ivy Internal", "cfo@investee.example", "Annual monitoring 2026",
                 "household energy spend", "subject to conditions"):
        assert leak not in blob
    assert "has not been reviewed for external use" in blob
    with pytest.raises(ValueError, match="name"):
        review_company_text(name, "variance 2026", " ")
    review_company_text(name, "variance 2026", "Rae Reviewer")
    html = page("external")
    assert "county permits" in html and "Reviewed for external use" in html and "Rae Reviewer" not in html
    # A new wording is a new text: the old clearance doesn't carry over.
    add_event(name, "comment", author="cfo", target="variance 2026", text="Actually the supplier failed.")
    html = page("external")
    assert "supplier failed" not in html and "county permits" not in html
    review_company_text(name, "variance 2026", "Rae Reviewer")
    review_company_text(name, "variance 2026", "", withdraw=True)
    assert "supplier failed" not in page("external")


def test_a_worse_outcome_is_reported_as_a_negative_impact():
    name = invest("microfinance")
    answer(name, reach="90000", depth_measure="household income", depth_pct="-4", tco2e="")
    html = page("external")
    assert "Measured outcome got worse (-4%)" in html and "household income" not in html
    assert "the measured outcome did not improve" in html
    assert "household income" in page()


def test_annual_statement_does_not_erase_the_control_described_in_the_deck():
    name = invest("microfinance")
    before = lp_report_view("Fund")["companies"][0]["negatives"]["material"]
    answer(name, reach="90000", depth_pct="3")
    assert lp_report_view("Fund")["companies"][0]["negatives"]["material"] == before


def test_drivers_are_not_computed_across_a_population_change():
    from impact_vision.impact.storage import get_assessment_store

    name = invest()
    answer(name)
    last = [r for r in get_assessment_store().list_outcome_records(name) if r["outcome"] == "people"][-1]
    get_assessment_store().add_outcome_record(name, {**last, "stakeholder": "schools", "period": "2027"})
    people = next(v for v in am.variance_explanations(name) if v["outcome"] == "people")
    assert "stakeholder changed" in people["status"] and people["variance_pct"] is None
    assert not any("against plan" in d for d in people["drivers"])


def test_reviews_stay_inside_the_tenant():
    name = invest()
    answer(name, variance=SECRET)
    review_company_text(name, "variance 2026", "Rae")
    with acting_as(Identity(sub="b", tenant_id="other-fund")):
        assert lp_report_view("Fund")["companies"] == []
        with pytest.raises(ValueError, match="on record"):
            company_texts(name)
        assert invest() == name
        answer(name, variance=SECRET)
        assert company_texts(name)[0]["status"] == "needs_review"  # same text, other fund's review


@pytest.mark.parametrize(("lang", "heading", "none"), [("zh-HK", "結果為何偏離計劃", "公司未有提供解釋"),
                                                       ("zh-CN", "结果为何偏离计划", "公司未提供解释")])
def test_chinese_editions(lang: str, heading: str, none: str):
    answer(invest())
    html = page("external", lang=lang)
    assert heading in html and none in html and f'<html lang="{lang}"' in html
    assert "against plan" not in html and "expected range" not in html


def test_cli(tmp_path):
    name = invest()
    answer(name, variance=SECRET)
    run = CliRunner().invoke
    out = tmp_path / "lp.html"
    done = run(app, ["portfolio", "lp-report", "--edition", "external", "--out", str(out)])
    assert done.exit_code == 0, done.output
    assert "county permits" not in out.read_text(encoding="utf-8")
    assert "needs review" in run(app, ["company", "texts", name]).output
    assert run(app, ["company", "review-text", name, "variance 2026", "--reviewer", "Rae"]).exit_code == 0
    assert run(app, ["company", "review-text", name, "nothing", "--reviewer", "Rae"]).exit_code == 1
    run(app, ["portfolio", "lp-report", "--edition", "external", "--out", str(out)])
    assert "county permits" in out.read_text(encoding="utf-8")
    assert run(app, ["portfolio", "lp-report", "--edition", "press", "--out", str(out)]).exit_code == 1
