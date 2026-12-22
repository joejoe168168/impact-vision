"""Standards conformance regressions for conservative impact tooling."""

from __future__ import annotations

from impact_vision.impact.database import get_metric_store
from impact_vision.impact.exit_impact import ExitImpactPlan
from impact_vision.impact.frameworks.cross_reference import get_all_cross_references
from impact_vision.impact.frameworks.edci import assess_edci_2027_readiness, assess_edci_coverage, get_edci_metrics
from impact_vision.impact.frameworks.sfdr_pai import assess_sfdr_compliance, get_pai_indicators
from impact_vision.impact.models import Company
from impact_vision.impact.sdk import ImpactVision


def _assert_iris_ids_exist(metric_ids: list[str], context: str) -> None:
    store = get_metric_store()
    missing = [metric_id for metric_id in metric_ids if store.get(metric_id) is None]
    assert missing == [], f"Missing IRIS+ catalog IDs in {context}: {missing}"


def test_opim_exit_impact_uses_principle_7_with_principle_8_learning_context() -> None:
    plan = ExitImpactPlan(company=Company(name="ExitCo"))

    assert plan.opim_principle == "OPIM Principle 7"
    assert plan.learning_principle == "OPIM Principle 8"


def test_edci_2026_kpi_set_matches_public_categories() -> None:
    metrics = get_edci_metrics()
    ids = {metric.id for metric in metrics}
    names = {metric.name for metric in metrics}

    assert len(metrics) == 19
    assert {"EDCI-E1", "EDCI-E2", "EDCI-E3", "EDCI-E7", "EDCI-G1"} <= ids
    assert "Cybersecurity Testing" in names
    assert "Living Wage" not in names
    assert "Board Independence" not in names
    assert next(metric for metric in metrics if metric.id == "EDCI-E3").required is False
    assert next(metric for metric in metrics if metric.id == "EDCI-G1").required is False


def test_edci_mentions_do_not_count_as_reportable_coverage() -> None:
    result = assess_edci_coverage(
        document_text=(
            "The company discusses Scope 1 emissions, renewable energy, and "
            "penetration testing but has not supplied KPI data."
        )
    )
    rows = {row["id"]: row for row in result["metrics"]}

    assert result["addressed"] == 0
    assert rows["EDCI-E1"]["evidence_status"] == "heuristic"
    assert rows["EDCI-E7"]["evidence_status"] == "heuristic"
    assert rows["EDCI-G1"]["evidence_status"] == "heuristic"


def test_edci_2027_preserves_no_and_not_applicable_without_reusing_text_as_evidence() -> None:
    denied = assess_edci_2027_readiness(
        document_text="We have no AI governance policy and no EVIC available.",
        reported_data={"EDCI-G2": "No", "EDCI-E8": "0"},
    )
    assert denied["ai_policy_response_status"] == "reported_no" and not denied["ai_governance_ready"]
    assert denied["pcaf_attribution_status"] == "invalid_or_nonpositive"
    unknown = assess_edci_2027_readiness(
        document_text="We have no AI governance policy.", reported_data={"EDCI-E8": "NaN"},
    )
    assert unknown["ai_policy_response_status"] == "unverified_mention" and not unknown["ai_governance_ready"]
    assert not unknown["pcaf_attribution_ready"]
    optional = assess_edci_2027_readiness(reported_data={"EDCI-G2": "N/A"})
    assert optional["ai_policy_response_status"] == "reported_not_applicable_review_no_use"
    observed = assess_edci_2027_readiness(reported_data={"EDCI-G2": "Yes", "EDCI-E8": "100000"})
    assert observed["ai_policy_response_status"] == "reported_yes_unverified"
    assert observed["pcaf_attribution_status"] == "reported_positive_unverified"


def test_sfdr_mentions_do_not_count_as_pai_coverage() -> None:
    result = assess_sfdr_compliance(
        company_description="We discuss GHG emissions, board diversity, and fossil fuel exposure."
    )
    rows = {row["number"]: row for row in result["indicators"]}

    assert result["addressed"] == 0
    assert rows[1]["status"] == "mentioned"
    assert rows[13]["status"] == "mentioned"
    assert rows[1]["data_points_needed"]


def test_sfdr_accepts_direct_and_proxy_data_without_keyword_inference() -> None:
    result = assess_sfdr_compliance(
        reported_data={"SFDR PAI 1": "100 tCO2e", "OI1582": "12%"},
        proxy_data={"PAI-13": "40%"},
    )
    rows = {row["number"]: row for row in result["indicators"]}

    assert rows[1]["status"] == "available"
    assert rows[12]["status"] == "proxy"
    assert rows[13]["status"] == "proxy"


def test_framework_iris_cross_references_exist_in_bundled_catalog() -> None:
    store = get_metric_store()
    missing: dict[str, list[str]] = {}

    for indicator in get_pai_indicators(mandatory_only=False):
        for metric_id in indicator.iris_cross_refs:
            if store.get(metric_id) is None:
                missing.setdefault(metric_id, []).append(f"SFDR PAI {indicator.number}")

    for metric in get_edci_metrics():
        for metric_id in metric.iris_cross_refs:
            if store.get(metric_id) is None:
                missing.setdefault(metric_id, []).append(metric.id)

    for cross_ref in get_all_cross_references():
        for metric_id in cross_ref.iris_plus:
            if store.get(metric_id) is None:
                missing.setdefault(metric_id, []).append(cross_ref.concept)

    assert missing == {}


def test_curated_iso_bcorp_and_concordance_refs_resolve() -> None:
    from impact_vision.impact.knowledge import load_knowledge

    iso = load_knowledge("frameworks/iso_53001.yaml")
    assert iso["source_url"] == "https://www.iso.org/standard/53001"
    bcorp = load_knowledge("frameworks/b_corp_v2.yaml")
    for rows in (iso["clauses"], bcorp["topics"]):
        for row in rows:
            _assert_iris_ids_exist(row.get("iris_refs", []), row["id"])
    concordance = load_knowledge("concordance.yaml")
    for entry in concordance["entries"]:
        _assert_iris_ids_exist(
            [ref["datapoint_id"] for ref in entry.get("refs", []) if ref["framework"] == "iris"],
            entry["concept_id"],
        )


def test_sdk_country_argument_maps_to_company_geography() -> None:
    assessment = ImpactVision().assess_company_text(
        "GeoCo",
        text="We serve rural clients with clean energy access.",
        sector="energy",
        country="KE",
    )

    assert assessment.company.geography == "KE"


def test_production_tool_iris_mappings_are_catalog_backed() -> None:
    from impact_vision.impact.frameworks.cdp import CDP_TO_IRIS
    from impact_vision.impact.frameworks.issb_ifrs_s1 import get_ifrs_s1_framework
    from impact_vision.impact.frameworks.issb_ifrs_s2 import get_ifrs_s2_framework
    from impact_vision.impact.frameworks.tnfd import TNFD_DISCLOSURES
    from impact_vision.impact.greenwashing import _ADVERSE_METRICS_BY_SECTOR
    from impact_vision.impact.investee_collection import SECTOR_METRIC_TEMPLATES
    from impact_vision.tools.impact.improvement_advisor_tool import (
        _DIMENSION_IMPROVEMENT_STRATEGIES,
        _SECTOR_PEER_PATTERNS,
    )
    from impact_vision.tools.impact.product_passport_tool import DPP_CATEGORIES

    for category, config in DPP_CATEGORIES.items():
        _assert_iris_ids_exist(config["iris_mappings"], f"DPP {category}")

    for sector, metric_ids in SECTOR_METRIC_TEMPLATES.items():
        _assert_iris_ids_exist(metric_ids, f"investee template {sector}")

    for dimension, strategies in _DIMENSION_IMPROVEMENT_STRATEGIES.items():
        metric_ids = [strategy["metric"] for strategy in strategies]
        _assert_iris_ids_exist(metric_ids, f"improvement strategy {dimension}")

    for sector, pattern in _SECTOR_PEER_PATTERNS.items():
        _assert_iris_ids_exist(pattern["common_metrics"], f"peer pattern {sector}")

    for code, metric_ids in CDP_TO_IRIS.items():
        _assert_iris_ids_exist(metric_ids, f"CDP {code}")

    for disclosure in TNFD_DISCLOSURES:
        _assert_iris_ids_exist(disclosure.iris_cross_refs, f"TNFD {disclosure.code}")

    for framework in (get_ifrs_s1_framework(), get_ifrs_s2_framework()):
        for pillar in framework.pillars:
            for disclosure in pillar.disclosures:
                _assert_iris_ids_exist(
                    disclosure.iris_cross_refs,
                    f"{framework.name} {disclosure.code}",
                )

    for sector, metric_ids in _ADVERSE_METRICS_BY_SECTOR.items():
        iris_ids = [
            metric_id for metric_id in metric_ids
            if not metric_id.startswith(("CUSTOM:", "EDCI-"))
        ]
        _assert_iris_ids_exist(iris_ids, f"greenwashing adverse set {sector}")
