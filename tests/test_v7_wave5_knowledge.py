"""Roadmap v7 W5.1 — knowledge as data."""

from __future__ import annotations

from datetime import date

import pytest


def test_bundled_knowledge_is_sourced_and_fresh_at_snapshot() -> None:
    from impact_vision.impact.knowledge import freshness_report

    report = freshness_report(today=date(2026, 12, 12))
    assert report.ok, report.summary()
    assert report.rows_checked > 300 and report.illustrative > 0


def test_living_wage_checks_every_benchmark_not_aliases() -> None:
    from impact_vision.impact.knowledge import freshness_report, load_knowledge

    data = load_knowledge("living_wage_benchmarks.yaml")
    report = freshness_report(today=date(2026, 12, 12), names=["living_wage_benchmarks"])
    assert report.ok, report.summary()
    assert report.rows_checked == len(data["benchmarks"]) >= 65
    assert report.illustrative == report.rows_checked


@pytest.mark.parametrize("key", ["as_of", "last_verified"])
def test_living_wage_row_metadata_beyond_fifth_row_cannot_be_future_dated(monkeypatch, key) -> None:
    from impact_vision.impact import knowledge

    data = {
        "as_of": "2026-01-01", "last_verified": "2026-12-12",
        "source": "test", "data_status": "illustrative",
        "benchmarks": {**{f"place-{i}": 100 for i in range(5)}, "last": {key: date(2026, 12, 13)}},
    }
    monkeypatch.setattr(knowledge, "load_knowledge", lambda _: data)
    report = knowledge.freshness_report(today=date(2026, 12, 12), names=["living_wage_benchmarks"])
    assert not report.ok and report.rows_checked == 6 and report.verified == 5
    assert f"last: future {key}" in report.summary()


@pytest.mark.parametrize("key", ["as_of", "last_verified"])
def test_future_provenance_is_invalid_but_future_effective_date_is_allowed(monkeypatch, key) -> None:
    from impact_vision.impact import knowledge

    data = {
        "as_of": "2026-12-12", "last_verified": "2026-12-12", "source": "test",
        "milestones": [{"event": "future obligation", "event_date": "2030-01-01"}],
    }
    monkeypatch.setattr(knowledge, "load_knowledge", lambda _: data)
    today = date(2026, 12, 12)
    assert knowledge.freshness_report(today=today, names=["watchlist"]).ok
    data[key] = "2026-12-13"
    report = knowledge.freshness_report(today=today, names=["watchlist"])
    assert not report.ok and f"future {key}" in report.summary()


def test_freshness_gate_flags_stale_and_unsourced_rows() -> None:
    from impact_vision.impact.knowledge import freshness_report

    later = freshness_report(today=date(2027, 9, 1), names=["watchlist"])
    assert later.stale and not later.ok
    assert all("days old" in issue.problem for issue in later.stale)
    # illustrative benchmark rows never fail the gate
    bench = freshness_report(today=date(2030, 1, 1), names=["benchmarks"])
    assert bench.illustrative and all(i.row for i in bench.stale)
    assert len(bench.stale) < bench.rows_checked


def test_row_inherits_file_provenance() -> None:
    from impact_vision.impact.knowledge import effective_provenance

    prov = effective_provenance({"source": "FCA"}, {"as_of": "2026-10-06", "source_url": "https://x"})
    assert prov["as_of"] == "2026-10-06" and prov["source"] == "FCA" and prov["source_url"] == "https://x"
    assert prov["data_status"] == "published"


def test_modules_read_their_data_from_yaml() -> None:
    from impact_vision.impact.benchmarks import SECTOR_BENCHMARKS
    from impact_vision.impact.engagements.regulatory import JURISDICTION_PROFILES
    from impact_vision.impact.frameworks.cross_reference import CROSS_REFERENCE_MAP, lookup_by_iris
    from impact_vision.impact.knowledge import load_knowledge
    from impact_vision.impact.regulatory_packs import get_pack
    from impact_vision.impact.standards_registry import default_standards_registry

    assert len(JURISDICTION_PROFILES) == len(load_knowledge("regulatory/jurisdictions.yaml")["jurisdictions"])
    assert JURISDICTION_PROFILES["HK"].source.startswith("HKEX")
    assert len(CROSS_REFERENCE_MAP) == len(load_knowledge("concordance.yaml")["crosswalk"])
    assert lookup_by_iris("OI4112")
    assert len(SECTOR_BENCHMARKS) == 18
    assert get_pack("US-CA-CLIMATE").filings[1].cadence == "biennial"
    assert default_standards_registry().get("ISSA 5000").last_verified == "2026-10-06"


def test_one_benchmark_provider_answers_every_question() -> None:
    from impact_vision.impact.benchmark_provider import get_impact_benchmark_provider
    from impact_vision.impact.engagements.value_creation import BenchmarkQuery
    from impact_vision.impact.external_benchmarks import get_benchmark_provider

    provider = get_impact_benchmark_provider()
    assert get_benchmark_provider("impact_vision") is provider
    assert provider.percentiles("energy", "what").p50 > 0
    assert provider.sector_profile("Healthcare") is not None
    assert provider.kpi("energy", "ghg_avoided_tco2e") is not None
    assert provider.survey()["survey_year"] == 2023
    giin = provider.fetch(BenchmarkQuery(metric_id="ghg_avoided_tco2e", sector="energy"))
    sample = provider.fetch(BenchmarkQuery(metric_id="PI4060", sector="energy"))
    assert giin.sample_size and sample.sample_size and giin.provider == sample.provider == "impact_vision"
    assert provider.provenance("kpi")["data_status"] == "illustrative"
