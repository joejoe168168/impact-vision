"""0.31: the investor share sits beside the investee total and never replaces it."""
from __future__ import annotations

import json
import re

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact.company_indicators import file_figure, indicator_view, render_indicator_page
from impact_vision.impact.company_record import lp_report_view, render_lp_report, set_stage
from impact_vision.impact.identity import Identity, acting_as
from impact_vision.impact.portfolio_rollup import (
    investment_terms,
    investor_factor,
    investor_share,
    is_additive,
    set_investment_terms,
)
from impact_vision.impact.storage import get_assessment_store

CO = "Sunlit Homes"


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    from impact_vision.impact import state_store

    monkeypatch.setattr(state_store, "_STORE", state_store.MemoryStateStore())
    set_stage(CO, "invested", actor="IC")


def visible(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html.split("<body>")[1]).split())


def test_total_first_then_the_share():
    share = investor_share(120_000, {"ownership_pct": 60})
    assert share["investee_total"] == 120_000 and share["investor_share"] == 72_000
    assert list(share)[:2] == ["investee_total", "investor_share"]
    file_figure(CO, "homes", 120_000, "2025", unit="count", population="households")
    set_investment_terms(CO, ownership_pct=60, as_of="2025-12-31", source="secret cap table")
    text = visible(render_indicator_page(indicator_view(CO, show_investor_share=True)))
    assert text.index("120,000 households") < text.index("Investor share: 72,000")
    assert "60% ownership (2025-12-31)" in text and "does not show what the investor caused" in text
    assert "attribut" not in text.lower()


def test_it_is_optional_and_needs_a_basis():
    file_figure(CO, "homes", 120_000, "2025", unit="count", population="households")
    assert "Investor share" not in render_indicator_page(indicator_view(CO))
    page = visible(render_indicator_page(indicator_view(CO, show_investor_share=True)))
    assert "No investor share: no ownership on file" in page and "Investor share:" not in page
    assert investor_share(120_000, None) is None and investor_share(120_000, {}) is None
    assert investor_share(120_000, {"ownership_pct": 0}) is None
    assert investor_share(None, {"ownership_pct": 60}) is None


def test_capital_method():
    basis = investor_factor({"investment": 2, "equity": 6, "debt": 2})
    assert basis["factor"] == 0.25 and basis["method"] == "capital"


@pytest.mark.parametrize("terms", [
    {"ownership_pct": 101}, {"ownership_pct": -1}, {"ownership_pct": float("nan")},
    {"ownership_pct": 60, "investment": 1, "equity": 2}, {"investment": 5, "equity": 2, "debt": 1},
    {"investment": 5}, {"investment": 1, "equity": -3, "debt": 1}, {}])
def test_bad_terms_are_refused(terms):
    with pytest.raises(ValueError):
        set_investment_terms(CO, **terms)
    assert investment_terms(CO) is None


def test_rates_and_scores_are_not_pro_rated():
    assert is_additive("tCO2e") and is_additive("depth-weighted household-years") and is_additive("count")
    assert not any(map(is_additive, ("%", "kWh/m2", "litres per person", "satisfaction score", "survival rate")))
    set_investment_terms(CO, ownership_pct=60)
    file_figure(CO, "women", 40, "2025", unit="%")
    point = indicator_view(CO, show_investor_share=True)["indicators"][0]["runs"][0]["points"][0]
    assert point["investor_share"] is None


def test_lp_report_and_edition_and_tenant():
    for kind, p50 in (("expected", 100_000), ("actual", 120_000)):
        get_assessment_store().add_outcome_record(CO, {
            "assessment_id": "", "record_kind": kind, "outcome": "climate", "unit": "tCO2e", "stakeholder": "tCO2e",
            "reach": 1, "p10": p50, "p50": p50, "p90": p50, "period": "2025", "source": "s"})
    set_investment_terms(CO, ownership_pct=60, source="secret cap table")
    view = lp_report_view("F", edition="external", show_investor_share=True)
    text = visible(render_lp_report(view))
    assert text.index("120,000 tCO2e") < text.index("Investor share: 72,000 (60%)")
    assert view["totals"][0]["actual"] == 120_000  # fund totals stay investee totals
    assert "secret cap table" not in json.dumps(view) + text
    assert "Investor share" not in render_lp_report(lp_report_view("F"))
    with acting_as(Identity(sub="b", tenant_id="other-fund")):
        assert investment_terms(CO) is None


def test_cli(tmp_path):
    run, out = CliRunner().invoke, tmp_path / "i.html"
    file_figure(CO, "homes", 120_000, "2025", unit="count", population="households")
    assert run(app, ["company", "set-terms", CO]).exit_code == 1
    assert "60%" in run(app, ["company", "set-terms", CO, "--ownership-pct", "60"]).output
    assert run(app, ["company", "indicators", CO, "--investor-share", "--out", str(out)]).exit_code == 0
    assert "72,000" in out.read_text(encoding="utf-8")
    assert run(app, ["portfolio", "lp-report", "--investor-share", "--out", str(out)]).exit_code == 0
