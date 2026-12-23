"""EDCI 2027 reporting year: core cybersecurity, trajectory question, turnover split.

Source: EDCI "Updates for the 2027 Reporting Year" (October 2026), read 2026-12-22.
"""

from __future__ import annotations

import pytest

from impact_vision.impact.frameworks.edci import (
    assess_edci_2027_readiness,
    assess_edci_completeness,
    assess_edci_coverage,
    get_edci_metrics,
)


def test_cybersecurity_testing_is_core_from_2027_only() -> None:
    def cyber(cycle: str):  # noqa: ANN202
        return next(m for m in get_edci_metrics(cycle=cycle) if m.id == "EDCI-G1")  # type: ignore[arg-type]

    assert cyber("2026").required is False
    assert cyber("2027").required is True and cyber("2027").reporting_cycle == "2027"
    # 2026 has 14 core fields (19 less Scope 3, under-represented groups, two survey fields and
    # cybersecurity); 2027 adds cybersecurity.
    assert len(get_edci_metrics(required_only=True)) == 14
    assert len(get_edci_metrics(required_only=True, cycle="2027")) == 15


def test_2027_adds_three_non_core_fields() -> None:
    new = {m.id: m for m in get_edci_metrics(cycle="2027")}
    assert len(new) == 24
    for key in ("EDCI-E9", "EDCI-S12", "EDCI-S13", "EDCI-G2"):
        assert new[key].required is False and new[key].reporting_cycle == "2027"


def test_missing_cybersecurity_lowers_2027_core_coverage() -> None:
    core_2026 = {m.id: "1" for m in get_edci_metrics(required_only=True)}
    assert assess_edci_coverage(core_2026)["required_coverage_pct"] == 100.0
    ready = assess_edci_2027_readiness(reported_data=core_2026)
    assert ready["core_2026_coverage_pct"] == 100.0
    assert ready["core_2027_coverage_pct"] == 93.3          # 14 / 15
    assert ready["cybersecurity_testing_status"] == "missing_core"
    full = assess_edci_2027_readiness(reported_data={**core_2026, "EDCI-G1": "Penetration testing"})
    assert full["core_2027_coverage_pct"] == 100.0 and full["cybersecurity_testing_status"] == "reported"
    report = assess_edci_completeness(company_name="A", reported_data=core_2026, cycle="2027")
    assert report.required_missing == 1 and report.reporting_cycle == "2027"


@pytest.mark.parametrize(("answer", "status"), [
    ("Yes", "reported_on_track_unverified"), ("N", "reported_behind_target"),
    ("N.A.", "reported_not_applicable_review_no_short_term_target"), ("maybe", "invalid_answer"), ("", "missing"),
])
def test_trajectory_answer(answer: str, status: str) -> None:
    assert assess_edci_2027_readiness(reported_data={"EDCI-E9": answer})["emissions_trajectory_status"] == status


@pytest.mark.parametrize(("voluntary", "involuntary", "total", "status"), [
    ("12", "8", "20", "adds_up"),
    ("12", "8", "25", "does_not_add_up"),
    ("12", "", "20", "incomplete"),
    ("12%", "8", "20", "invalid_or_mixed_units"),
    ("0", "0", "0", "adds_up"),
    ("", "", "20", "not_reported_optional"),
])
def test_turnover_split_must_equal_the_total(voluntary: str, involuntary: str, total: str, status: str) -> None:
    data = {"EDCI-S12": voluntary, "EDCI-S13": involuntary, "EDCI-S8": total}
    assert assess_edci_2027_readiness(reported_data=data)["turnover_split_status"] == status
