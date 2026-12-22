"""0.31: the company indicator page and its series breaks."""
from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact import annual_monitoring as am
from impact_vision.impact.company_indicators import (
    define_indicator,
    file_figure,
    indicator_view,
    render_indicator_page,
)
from impact_vision.impact.company_record import set_stage
from impact_vision.impact.identity import Identity, acting_as

CO = "Sunlit Homes"


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    from impact_vision.impact import state_store

    monkeypatch.setattr(state_store, "_STORE", state_store.MemoryStateStore())
    set_stage(CO, "invested", actor="IC")


def indicator(metric: str, **kw: str) -> dict:
    return next(i for i in indicator_view(CO, **kw)["indicators"] if i["metric"] == metric)


def water(**kw):
    define_indicator(CO, "water", label="Water saved", unit="m3", population="farmers", baseline=1000,
                     baseline_period="2022", target=4000, target_period="2026", owner="Olu Owner", **kw)


def test_page_shows_every_required_field():
    water()
    file_figure(CO, "water", 2000, "2024", source="Meter log 7", evidence="records", author="Ann")
    file_figure(CO, "water", 3000, "2025", source="Meter log 8", evidence="third_party", author="Ann")
    i = indicator("water")
    last = i["runs"][0]["points"][-1]
    assert last["change"] == {"abs": 1000, "pct": 50, "points": False, "since": "2024"}
    assert last["gap"]["abs"] == -1000 and last["gap"]["pct"] == -25
    assert last["since_baseline"]["pct"] == 200
    html = render_indicator_page(indicator_view(CO))
    for text in ("Water saved", "m3", "farmers", "Olu Owner", "Meter log 7", "Meter log 8", "Third-party verified",
                 "2024", "2025", "1,000", "4,000", "-1,000 (-25%)"):
        assert text in html


@pytest.mark.parametrize("change", [{"unit": "megalitres"}, {"population": "schools"}, {"period": "FY2025"}])
def test_series_breaks_and_no_percentage_crosses_it(change):
    water()
    file_figure(CO, "water", 2000, "2024")
    file_figure(CO, "water", 3, **{"period": "2025", **change})
    runs = indicator("water")["runs"]
    assert len(runs) == 2 and "changed" in runs[1]["reason"]
    after = runs[1]["points"][-1]
    assert after["change"] is None and after["since_baseline"] is None
    assert after["gap"]["reason"] and "pct" not in after["gap"]
    html = render_indicator_page(indicator_view(CO))
    assert "Series break:" in html and "Not comparable" in html


def test_returning_to_the_first_unit_does_not_reach_back_over_the_break():
    water()
    file_figure(CO, "water", 2000, "2023")
    file_figure(CO, "water", 2, "2024", unit="megalitres")
    file_figure(CO, "water", 2500, "2025")
    runs = indicator("water")["runs"]
    assert [len(r["points"]) for r in runs] == [1, 1, 1]
    assert runs[2]["points"][0]["change"] is None and runs[2]["points"][0]["since_baseline"] is None


def test_zero_and_missing_look_different():
    water()
    file_figure(CO, "water", 0, "2023")
    file_figure(CO, "water", 50, "2025", confirm=True, reason="Pumps installed")
    points = indicator("water")["runs"][0]["points"]
    assert [(p["period"], p["value"]) for p in points] == [("2023", 0), ("2024", None), ("2025", 50)]
    assert points[2]["change"]["pct"] is None  # from zero: no percentage
    html = render_indicator_page(indicator_view(CO))
    rows = {m[1]: m[0] for m in re.findall(r'(<tr[^>]*>\s*<th scope="row">(\d{4})</th>.*?</tr>)', html, re.S)}
    assert "fill zero" in rows["2023"] and "track missing" not in rows["2023"]
    assert "track missing" in rows["2024"] and "No figure filed" in rows["2024"]
    assert ">0 <" not in rows["2024"]


def test_annual_answers_become_indicators_and_blank_is_not_zero():
    for year, reach, employees in (("2025", "5000", ""), ("2026", "5200", "0")):
        made = am.create_request(CO, year, contact_email="cfo@investee.example")
        am.submit_response(made["token"], {"reach": reach, "employees": employees, "evidence": "records",
                                           "depth_measure": f"measure {year}", "depth_pct": "12"})
    points = indicator("employees")["runs"][0]["points"]
    assert [p["value"] for p in points] == [None, 0]
    reach = indicator("reach")
    assert reach["runs"][0]["points"][0]["source"] == "Annual monitoring 2025"
    assert reach["reported"] == 2  # not doubled by the scored record of the same submission
    assert indicator("depth_pct")["runs"][1]["reason"] == "measure changed"
    assert "Asked for, never reported" in render_indicator_page(indicator_view(CO))


def test_percent_indicators_change_in_points():
    file_figure(CO, "women", 40, "2025", unit="%")
    file_figure(CO, "women", 50, "2026")
    change = indicator("women")["runs"][0]["points"][1]["change"]
    assert change["points"] and change["pct"] is None and change["abs"] == 10


def test_external_page_has_no_names_sources_or_unreviewed_text():
    water()
    file_figure(CO, "water", 2000, "2024", source="secret-file.xlsx", owner="Pat Private", author="Ann Author")
    file_figure(CO, "water", 2100, "2024", source="secret-file.xlsx", reason="Typo by finance", author="Ann Author")
    made = am.create_request(CO, "2026", contact_email="cfo@investee.example")
    am.submit_response(made["token"], {"reach": "5000", "depth_measure": "private wording", "depth_pct": "3"})
    view = indicator_view(CO, edition="external")
    blob = json.dumps(view) + render_indicator_page(view)
    for leak in ("secret-file", "Pat Private", "Ann Author", "Typo by finance", "cfo@investee", "private wording",
                 "Olu Owner"):
        assert leak not in blob
    assert "Restated, was 2,000 m3." in blob and "On file" in blob
    with pytest.raises(ValueError):
        indicator_view(CO, edition="press")


def test_other_tenant_sees_nothing():
    water()
    file_figure(CO, "water", 2000, "2024")
    with acting_as(Identity(sub="b", tenant_id="other-fund")):
        with pytest.raises(ValueError, match="on record"):
            indicator_view(CO)
        set_stage(CO, "invested")
        assert indicator_view(CO)["indicators"] == []


def test_input_errors():
    with pytest.raises(ValueError, match="on record"):
        file_figure("Sunlit Hoems", "water", 1, "2025", unit="m3")
    for bad in ({"value": float("nan")}, {"period": "last year"}, {"evidence": "vibes"}, {"metric": "model_people"},
                {"unit": ""}):
        with pytest.raises(ValueError):
            file_figure(CO, **{"metric": "water", "value": 1.0, "period": "2025", "unit": "m3", **bad})
    with pytest.raises(ValueError, match="baseline period"):
        define_indicator(CO, "water", unit="m3", baseline=3)


def test_cli_and_chinese(tmp_path):
    run = CliRunner().invoke
    assert run(app, ["company", "define-indicator", CO, "water", "--unit", "m3", "--target", "4000",
                     "--target-period", "2026"]).exit_code == 0
    assert run(app, ["company", "file-figure", CO, "water", "2000", "--period", "2024"]).exit_code == 0
    out = tmp_path / "i.html"
    done = run(app, ["company", "indicators", CO, "--lang", "zh-HK", "--out", str(out)])
    assert done.exit_code == 0, done.output
    assert "歷年指標" in out.read_text(encoding="utf-8")
    assert run(app, ["company", "indicators", "Nobody", "--out", str(out)]).exit_code == 1


def test_owner_is_escaped_when_an_email_may_wrap():
    define_indicator(CO, "wells", unit="wells", population="", owner="<script>x</script>a@b.example")
    file_figure(CO, "wells", 3, "2025")
    page = render_indicator_page(indicator_view(CO))
    assert "<script>x" not in page and "a@<wbr>b.example" in page
