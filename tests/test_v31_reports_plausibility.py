"""0.31: unusual annual answers are questioned before filing, and never corrected."""
from __future__ import annotations

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact import annual_monitoring as am
from impact_vision.impact.company_indicators import corrections, file_figure, indicator_view, render_indicator_page
from impact_vision.impact.company_record import company_timeline, lp_report_view, set_stage
from impact_vision.impact.identity import Identity, acting_as
from impact_vision.impact.plausibility import check_figure

CO = "Sunlit Homes"


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    from impact_vision.impact import state_store

    monkeypatch.setattr(state_store, "_STORE", state_store.MemoryStateStore())
    set_stage(CO, "invested", actor="IC")


def ask(year: str) -> str:
    return am.create_request(CO, year, contact_email="cfo@investee.example")["token"]


def codes(*args, **kw) -> list[str]:
    return [f["code"] for f in check_figure(*args, **kw)]


def test_thousandfold_answer_needs_a_reason_and_five_percent_passes_silently():
    am.submit_response(ask("2024"), {"reach": "4,000"})
    token = ask("2025")
    with pytest.raises(am.ConfirmationNeeded, match="about 1,000 times") as stop:
        am.submit_response(token, {"reach": "4,000,000"})
    assert stop.value.findings[0]["codes"] == ["scale_last"]
    assert [r["period"] for r in company_timeline(CO)["outcomes"]] == ["2024"]  # nothing was filed
    for half in ({"confirm_reach": "4,000,000"}, {"reason_reach": "National rollout"},
                 {"confirm_reach": "4,000", "reason_reach": "National rollout"}):  # ticked for another figure
        with pytest.raises(am.ConfirmationNeeded):
            am.submit_response(token, {"reach": "4,000,000", **half})
    am.submit_response(token, {"reach": "4,000,000", "confirm_reach": "4,000,000", "reason_reach": "National rollout"})
    filed = am.annual_submissions(CO)[-1]
    assert filed["answers"]["reach"] == "4,000,000"  # as typed
    check, = filed["checks"]
    assert check["reason"] == "National rollout" and check["by"] == "cfo@investee.example" and check["previous"] == 4000
    am.submit_response(ask("2026"), {"reach": "4,200,000"})  # 5% more
    assert am.annual_submissions(CO)[-1]["checks"] == []


@pytest.mark.parametrize(("args", "kw", "expected"), [
    ((4_000_000,), {"previous": 4000}, ["scale_last"]),
    ((4,), {"previous": 4000}, ["scale_last"]),
    ((4200,), {"previous": 4000}, []),
    ((4000,), {"previous": 4000}, ["same"]),
    ((0,), {"previous": 0}, []),
    ((3,), {"previous": 3}, []),                       # small counts repeat
    ((4,), {"previous": 2}, []),                       # and double
    ((9000,), {"previous": 4000}, ["large"]),
    ((0,), {"previous": 4000}, ["large"]),
    ((50,), {"previous": 0}, ["large"]),
    ((-5,), {}, ["negative"]),
    ((42_000_000,), {"plan": 42_000}, ["scale_plan"]),
    ((30_000,), {"plan": 42_000}, []),                 # missing a plan is not an error
    ((500_000,), {"plan": 42_000}, ["plan"]),
    ((140,), {"kind": "share"}, ["share"]),
    ((100,), {"kind": "share"}, []),
    ((-130,), {"kind": "change"}, ["fall"]),
    ((180,), {"kind": "change"}, []),                  # incomes can nearly triple
    ((0.25,), {"kind": "change", "previous": 26}, ["fraction"]),
    ((95,), {"kind": "change", "previous": 20}, ["large"]),
])
def test_checks(args, kw, expected):
    assert codes(*args, **kw) == expected


def test_a_new_population_or_measure_is_not_compared_with_last_year():
    am.submit_response(ask("2024"), {"reach": "4000", "depth_measure": "income", "depth_pct": "80"})
    request = {**am.resolve_token(ask("2025"))[1], "expected": [{"outcome": "people", "stakeholder": "schools"}]}
    assert am.plausibility_findings(request, {"reach": "12", "depth_measure": "income", "depth_pct": "3"}) == []
    same = am.resolve_token(ask("2025"))[1]
    assert am.plausibility_findings(same, {"reach": "4100", "depth_measure": "school days", "depth_pct": "3"}) == []


def test_reopening_a_year_asks_why_and_logs_the_correction():
    am.submit_response(ask("2025"), {"reach": "4000", "employees": "20", "variance": "Old story"})
    token = ask("2025")
    with pytest.raises(am.ConfirmationNeeded, match="already on file"):
        am.submit_response(token, {"reach": "4100", "employees": "20"})
    am.submit_response(token, {"reach": "4100", "employees": "20", "confirm_reach": "4100",
                               "reason_reach": "Two branches were missing"})
    reach = next(c for c in corrections(CO) if c["metric"] == "reach")
    assert (reach["old"], reach["new"]) == (4000, 4100)
    assert reach["reason"] == "Two branches were missing" and reach["author"] == "cfo@investee.example"
    modelled = next(c for c in corrections(CO) if c["metric"] == "model_people")
    assert modelled["reason"] == "Two branches were missing"
    assert not [c for c in corrections(CO) if c["metric"] == "employees"]
    # The first submission's explanation was about the replaced figures.
    assert all(v["explanation_status"] == "none" for v in lp_report_view("F")["companies"][0]["variance"])


def test_blanking_a_filed_figure_is_a_withdrawal():
    am.submit_response(ask("2025"), {"reach": "4000", "employees": "20"})
    token = ask("2025")
    with pytest.raises(am.ConfirmationNeeded):
        am.submit_response(token, {"reach": "4000"})
    am.submit_response(token, {"reach": "4000", "confirm_employees": "blank", "reason_employees": "Counted contractors"})
    change, = [c for c in corrections(CO) if c["metric"] == "employees"]
    assert change["old"] == 20 and change["new"] is None
    assert "Withdrawn" in render_indicator_page(indicator_view(CO))


def test_not_a_number_is_refused():
    for bad in ("nan", "inf", "lots"):
        with pytest.raises(ValueError, match="not a number"):
            am.submit_response(ask("2025"), {"reach": bad})


def test_portal_asks_in_the_page_and_stays_inside_the_tenant():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.web.app import app as web

    fund_b = Identity(sub="b", tenant_id="fund-b")
    with acting_as(fund_b):
        set_stage(CO, "invested")
        am.submit_response(ask("2024"), {"reach": "4000"})
        token = ask("2025")
    client = TestClient(web, base_url="http://127.0.0.1:8788")
    head = {"origin": "http://127.0.0.1:8788"}
    first = client.post(f"/portal/{token}", data={"reach": "4000000"}, headers=head)
    assert first.status_code == 400
    assert "about 1,000 times" in first.text and 'name="confirm_reach" value="4000000"' in first.text
    assert 'value="4000000"' in first.text  # the answer is still there, unchanged
    own = ask("2025")  # the default tenant has no 2024 figure
    assert "1,000 times" not in am.render_portal(am.resolve_token(own)[1], values={"reach": "4000000"})
    done = client.post(f"/portal/{token}", headers=head, data={
        "reach": "4000000", "confirm_reach": "4000000", "reason_reach": "<b>Rollout</b>"})
    assert done.status_code == 200 and "Thank you" in done.text
    with acting_as(fund_b):
        assert "&lt;b&gt;Rollout" in render_indicator_page(indicator_view(CO))
        assert "Rollout" not in render_indicator_page(indicator_view(CO, edition="external"))


def test_figures_filed_by_the_team_are_checked_too():
    file_figure(CO, "water", 4000, "2024", unit="m3")
    file_figure(CO, "water", 4200, "2025")
    with pytest.raises(ValueError, match="Nothing was filed"):
        file_figure(CO, "water", 4_200_000, "2026", confirm=True)
    file_figure(CO, "water", 4_200_000, "2026", confirm=True, reason="New pumps", author="Ann")
    assert "Unusual figure confirmed: New pumps" in " ".join(render_indicator_page(indicator_view(CO)).split())
    run = CliRunner().invoke
    args = ["company", "file-figure", CO, "water", "9", "--period", "2027"]
    refused = run(app, args)
    assert refused.exit_code == 1
    assert run(app, [*args, "--confirm", "--reason", "Pumps failed", "--author", "Ann"]).exit_code == 0
