"""Client & investee data room (roadmap-v4 Track 3).

Wraps the v3 investee-collection / questionnaire / surveys surfaces into the
consultant-facing "data room" concept used by Rimm, Holtara and Impact
Institute: the client uploads evidence, the consultant sees completeness /
quality / multi-entity rollup signals, and every gap turns into a coaching
card instead of a silent omission.

Design goals:

* **No v3 fork.** We reuse `investee_collection`, `questionnaire_v2`,
  `surveys`, `roadmap_v2.build_collection_tracker`, and
  `roadmap_v2.issue_collection_link` where they already exist.
* **Engagement-scoped.** Every data-request pack, exception, and coaching
  card is bound to an engagement so the audit trail covers the whole flow.
* **Bundle-aware.** Data request packs pull their field list from the
  engagement bundle's recommended metrics plus a sector/geography overlay.
"""

from __future__ import annotations

import secrets
from collections import defaultdict
from datetime import datetime, timezone
from typing import Iterable, Literal

from pydantic import BaseModel, Field, computed_field


ExceptionKind = Literal[
    "missing",
    "stale",
    "inconsistent",
    "proxy",
    "unverified",
    "outlier",
]


class DataRequestField(BaseModel):
    """One field on a smart data-request pack (Track 3.3)."""

    field_id: str = Field(default_factory=lambda: f"fld_{secrets.token_hex(4)}")
    metric_id: str
    label: str
    required: bool = True
    unit: str = ""
    definition: str = ""
    examples: list[str] = Field(default_factory=list)
    acceptable_evidence: list[str] = Field(default_factory=list)
    common_mistakes: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)


class DataRequestPack(BaseModel):
    """Productised data-request pack bound to an engagement.

    Wraps the v3 `InvesteeQuestionnaireSchema` style list of fields with the
    Track 3.6 "guidance cards": definition + examples + acceptable evidence
    + common mistakes, so the client knows *how* to answer, not just *what*
    to answer.
    """

    pack_id: str = Field(default_factory=lambda: f"pack_{secrets.token_hex(6)}")
    engagement_id: str = ""
    bundle_id: str = ""
    title: str
    description: str = ""
    fields: list[DataRequestField] = Field(default_factory=list)
    sector: str = ""
    geography: str = ""
    created_at: str = Field(default_factory=lambda: _now())
    issued_links: list[str] = Field(default_factory=list)
    version: int = 1
    vsme_ceiling_applied: bool = False
    ceiling_notes: list[str] = Field(default_factory=list)


class FieldSubmission(BaseModel):
    """A single client response to a data-request pack field."""

    field_id: str
    metric_id: str
    value: str = ""
    unit: str = ""
    period: str = ""
    evidence_refs: list[str] = Field(default_factory=list)
    notes: str = ""
    submitted_at: str = Field(default_factory=lambda: _now())
    submitted_by: str = ""


class DataRoomSubmission(BaseModel):
    """All responses for a single reporting entity on a given pack.

    This mirrors the v3 :class:`~impact_vision.impact.investee_collection.CollectionSubmission`
    but is engagement-scoped so the reviewer queue can surface exceptions
    per-engagement rather than per-fund.
    """

    submission_id: str = Field(default_factory=lambda: f"sub_{secrets.token_hex(6)}")
    pack_id: str
    engagement_id: str = ""
    entity_name: str
    reporting_period: str = ""
    responses: list[FieldSubmission] = Field(default_factory=list)
    submitted_at: str = Field(default_factory=lambda: _now())
    submitted_by: str = ""


class DataQualityException(BaseModel):
    """One row in the data-quality exception workflow (Track 3.5)."""

    exception_id: str = Field(default_factory=lambda: f"ex_{secrets.token_hex(4)}")
    submission_id: str
    field_id: str
    metric_id: str
    kind: ExceptionKind
    severity: Literal["low", "medium", "high"] = "medium"
    details: str = ""
    suggested_action: str = ""
    status: Literal["open", "in_review", "resolved", "waived"] = "open"
    raised_at: str = Field(default_factory=lambda: _now())
    resolved_at: str = ""
    resolved_by: str = ""


class CompletenessRow(BaseModel):
    """Per-entity completeness snapshot."""

    entity_name: str
    required_count: int
    submitted_count: int
    missing_metrics: list[str] = Field(default_factory=list)
    coverage_pct: float = 0.0


class CompletenessReport(BaseModel):
    """Deliverable-level evidence completeness (Track 3.4)."""

    pack_id: str
    engagement_id: str
    rows: list[CompletenessRow] = Field(default_factory=list)
    exceptions: list[DataQualityException] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def overall_coverage_pct(self) -> float:
        if not self.rows:
            return 0.0
        return round(sum(r.coverage_pct for r in self.rows) / len(self.rows), 3)


class MultiEntityRollup(BaseModel):
    """Multi-entity consolidation (Track 3.7)."""

    engagement_id: str
    pack_id: str
    entity_count: int = 0
    metrics_covered: int = 0
    metrics_missing: list[str] = Field(default_factory=list)
    per_entity_coverage: dict[str, float] = Field(default_factory=dict)
    per_metric_fill_rate: dict[str, float] = Field(default_factory=dict)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def fill_rate(self) -> float:
        if not self.per_metric_fill_rate:
            return 0.0
        values = list(self.per_metric_fill_rate.values())
        return round(sum(values) / len(values), 3)


class CoachingCard(BaseModel):
    """Investee coaching card generated from a failed validation."""

    card_id: str = Field(default_factory=lambda: f"card_{secrets.token_hex(4)}")
    entity_name: str
    metric_id: str
    message: str
    suggested_action: str
    evidence_refs: list[str] = Field(default_factory=list)
    severity: Literal["low", "medium", "high"] = "medium"


# ----------------------------------------------------------------- builders


# Canonical default fields, keyed by intent. Each metric_id is an IRIS+ 5.3c
# catalogue ID whose name matches the label (enforced by
# tests/test_data_room_defaults.py).
_BENEFICIARIES = ("PI4060", "Client individuals served (total beneficiaries)", "people")
_REVENUE_GROWTH = ("FP4761", "Revenue growth", "%")
_JOBS = ("OI5479", "Full-time employees hired (jobs created)", "count")
_GHG = ("OI1479", "Greenhouse gas emissions: total", "tCO2e")
_IMPACT_REVENUE = (
    "PI8168",
    "Percent revenue from social/environmental products and services (impact-weighted revenue)",
    "%",
)
_WORKFORCE_DIVERSITY = ("OI6213", "Full-time female employees (workforce diversity)", "count")
_CLIENT_SATISFACTION = (
    "PI7163",
    "Client satisfaction (target stakeholder satisfaction ratio)",
    "score",
)


def _f(
    base: tuple[str, str, str], frameworks: list[str]
) -> tuple[str, str, str, list[str]]:
    return (*base, frameworks)


_DEFAULT_FIELDS_BY_BUNDLE: dict[str, list[tuple[str, str, str, list[str]]]] = {
    # Each tuple: (metric_id, label, unit, frameworks)
    "strategy_imm": [
        _f(_BENEFICIARIES, ["IRIS+", "SDG"]),
        _f(_REVENUE_GROWTH, ["IRIS+"]),
        _f(_JOBS, ["IRIS+", "GRI"]),
    ],
    "dd_light": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_REVENUE_GROWTH, ["IRIS+"]),
    ],
    "dd_mid": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_REVENUE_GROWTH, ["IRIS+"]),
        _f(_JOBS, ["IRIS+", "GRI"]),
        _f(_GHG, ["IRIS+", "TCFD"]),
    ],
    "dd_full_iwa": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_REVENUE_GROWTH, ["IRIS+"]),
        _f(_JOBS, ["IRIS+", "GRI"]),
        _f(_GHG, ["IRIS+", "TCFD"]),
        _f(_IMPACT_REVENUE, ["IRIS+", "IWA"]),
    ],
    "esg_baseline": [
        _f(_GHG, ["IRIS+", "TCFD", "ISSB"]),
        _f(_JOBS, ["IRIS+", "GRI"]),
        _f(_WORKFORCE_DIVERSITY, ["IRIS+", "GRI", "ESRS"]),
    ],
    "annual_impact_report": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_REVENUE_GROWTH, ["IRIS+"]),
        _f(_GHG, ["IRIS+", "TCFD"]),
    ],
    "lp_ddq": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_GHG, ["IRIS+", "EDCI"]),
        _f(_WORKFORCE_DIVERSITY, ["IRIS+", "EDCI", "GRI"]),
    ],
    "verification_3pillar": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_GHG, ["IRIS+"]),
    ],
    "exit_vdd": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_REVENUE_GROWTH, ["IRIS+"]),
    ],
    "regulatory": [
        _f(_GHG, ["SFDR PAI", "CSRD"]),
        _f(_WORKFORCE_DIVERSITY, ["SFDR PAI"]),
    ],
    "stakeholder_voice": [
        _f(_BENEFICIARIES, ["IRIS+"]),
        _f(_CLIENT_SATISFACTION, ["IRIS+", "Lean Data"]),
    ],
    "capacity_training": [
        _f(_JOBS, ["IRIS+"]),
        _f(_CLIENT_SATISFACTION, ["IRIS+"]),
    ],
}


def edci_request_fields(*, required_only: bool = False) -> list[DataRequestField]:
    """Build data-request fields from the EDCI metric set.

    EDCI is the LP-side automation anchor (ILPA guidance): collecting against
    the standardized EDCI fields serves LP reports, benchmarking, and most
    bespoke DDQs at once. Non-core fields are marked optional.
    """
    from impact_vision.impact.frameworks.edci import get_edci_metrics

    fields: list[DataRequestField] = []
    for metric in get_edci_metrics(required_only=required_only):
        frameworks = ["EDCI"]
        if metric.iris_cross_refs:
            frameworks.append("IRIS+")
        if metric.gri_cross_refs:
            frameworks.append("GRI")
        if metric.sfdr_cross_refs:
            frameworks.append("SFDR PAI")
        fields.append(
            DataRequestField(
                metric_id=metric.id,
                label=metric.name,
                required=metric.required,
                unit=metric.unit,
                definition=metric.description,
                acceptable_evidence=_default_evidence(metric.id),
                common_mistakes=[
                    "Reporting an AI-modelled estimate as a measured value without "
                    "labelling it as an estimate and disclosing the methodology",
                ],
                frameworks=frameworks,
            )
        )
    return fields


def vsme_request_fields(module: str = "basic") -> list[DataRequestField]:
    """Build data-request fields from the VSME template (Basic or Comprehensive)."""
    from impact_vision.impact.frameworks.vsme import vsme_template_fields

    return [
        DataRequestField(
            metric_id=row["field_id"],
            label=row["label"],
            required=row["module"] == "basic",
            unit=row["unit"],
            definition=row["definition"],
            acceptable_evidence=_default_evidence(row["field_id"]),
            frameworks=["VSME", f"VSME {row['disclosure']}"],
        )
        for row in vsme_template_fields(module)
    ]


def apply_vsme_ceiling(
    pack: DataRequestPack,
    *,
    counterparty_employees: int | None,
    requester_in_csrd_scope: bool = True,
) -> DataRequestPack:
    """Enforce the VSME value-chain cap on a request pack (hard rule).

    When a CSRD reporter asks a partner with up to 1,000 employees for data,
    every field outside the VSME data set is made optional and labelled as
    voluntary: it cannot be demanded (Delegated Reg (EU) 2026/1560, from
    FY2027). Fields inside VSME are left untouched.
    """
    from impact_vision.impact.frameworks.vsme import value_chain_cap_applies, vsme_ceiling_keys

    if not value_chain_cap_applies(
        counterparty_employees=counterparty_employees,
        requester_in_csrd_scope=requester_in_csrd_scope,
    ):
        return pack
    keys = vsme_ceiling_keys()
    notes: list[str] = []
    for field in pack.fields:
        inside = (
            "VSME" in field.frameworks
            or field.metric_id in keys
            or field.metric_id.upper() in keys
        )
        if inside or not field.required:
            continue
        field.required = False
        field.common_mistakes = [
            *field.common_mistakes,
            "Beyond the VSME value-chain cap: the partner may answer voluntarily but "
            "cannot be required to.",
        ]
        notes.append(f"{field.metric_id} ({field.label}) made voluntary: outside the VSME data set.")
    pack.vsme_ceiling_applied = True
    pack.ceiling_notes = [
        f"VSME value-chain cap applied: partner has {counterparty_employees} employees "
        "(≤1,000) and the requester reports under CSRD.",
        *notes,
    ]
    return pack


def build_data_request_pack(
    *,
    engagement_id: str,
    bundle_id: str,
    title: str = "",
    sector: str = "",
    geography: str = "",
    extra_fields: Iterable[DataRequestField] | None = None,
    counterparty_employees: int | None = None,
    requester_in_csrd_scope: bool = False,
) -> DataRequestPack:
    """Build a smart data-request pack for the given bundle.

    ``bundle_id="edci_core"`` scaffolds the pack from the EDCI metric set
    (the default LP-reporting collection target) instead of a bundle template.
    ``bundle_id="vsme_basic"`` / ``"vsme_comprehensive"`` scaffold it from the
    VSME template. With ``requester_in_csrd_scope=True`` and a partner of up
    to 1,000 employees, :func:`apply_vsme_ceiling` is enforced.
    """
    fields: list[DataRequestField] = []
    if bundle_id == "edci_core":
        fields.extend(edci_request_fields())
    elif bundle_id in ("vsme_basic", "vsme_comprehensive"):
        fields.extend(vsme_request_fields(bundle_id.split("_", 1)[1]))
    else:
        defaults = _DEFAULT_FIELDS_BY_BUNDLE.get(bundle_id, [])
        for metric_id, label, unit, frameworks in defaults:
            fields.append(
                DataRequestField(
                    metric_id=metric_id,
                    label=label,
                    unit=unit,
                    frameworks=list(frameworks),
                    definition=_default_definition(metric_id, label),
                    examples=_default_examples(metric_id),
                    acceptable_evidence=_default_evidence(metric_id),
                    common_mistakes=_default_mistakes(metric_id),
                )
            )
    for extra in extra_fields or []:
        fields.append(extra)
    pack_title = title or f"Data request pack: {bundle_id}"
    pack = DataRequestPack(
        engagement_id=engagement_id,
        bundle_id=bundle_id,
        title=pack_title,
        fields=fields,
        sector=sector,
        geography=geography,
    )
    return apply_vsme_ceiling(
        pack,
        counterparty_employees=counterparty_employees,
        requester_in_csrd_scope=requester_in_csrd_scope,
    )


def score_completeness(
    pack: DataRequestPack,
    submissions: list[DataRoomSubmission],
) -> CompletenessReport:
    """Per-entity completeness + exception scan."""
    required = [f for f in pack.fields if f.required]
    required_metric_ids = [f.metric_id.upper() for f in required]

    rows: list[CompletenessRow] = []
    exceptions: list[DataQualityException] = []

    for submission in submissions:
        # Only count a response as "covering" a required metric when the
        # value is non-empty; empty strings still leave the required metric
        # unsatisfied (but will surface as a per-response 'missing'
        # exception below rather than as a metric-level gap).
        responses_by_metric = {r.metric_id.upper(): r for r in submission.responses}
        non_empty_metrics = {
            metric_id for metric_id, r in responses_by_metric.items() if r.value.strip()
        }
        missing = [
            metric_id for metric_id in required_metric_ids if metric_id not in non_empty_metrics
        ]
        submitted = len(required_metric_ids) - len(missing)
        coverage = submitted / len(required_metric_ids) if required_metric_ids else 1.0
        rows.append(
            CompletenessRow(
                entity_name=submission.entity_name,
                required_count=len(required_metric_ids),
                submitted_count=submitted,
                missing_metrics=missing,
                coverage_pct=round(coverage, 3),
            )
        )
        for metric_id in missing:
            field = next(
                (f for f in pack.fields if f.metric_id.upper() == metric_id),
                None,
            )
            exceptions.append(
                DataQualityException(
                    submission_id=submission.submission_id,
                    field_id=field.field_id if field else "",
                    metric_id=metric_id,
                    kind="missing",
                    severity="high",
                    details=f"{submission.entity_name} did not submit {metric_id}.",
                    suggested_action=(
                        f"Follow up with {submission.entity_name} to collect {metric_id}."
                    ),
                )
            )
        already_flagged_missing = set(missing)
        for response in submission.responses:
            value_empty = not response.value.strip()
            no_evidence = not response.evidence_refs
            metric_key = response.metric_id.upper()
            if value_empty and metric_key not in already_flagged_missing:
                exceptions.append(
                    DataQualityException(
                        submission_id=submission.submission_id,
                        field_id=response.field_id,
                        metric_id=response.metric_id,
                        kind="missing",
                        severity="high",
                        details=f"{submission.entity_name} submitted an empty value.",
                        suggested_action="Request a numeric value or narrative substitute.",
                    )
                )
            elif not value_empty and no_evidence:
                exceptions.append(
                    DataQualityException(
                        submission_id=submission.submission_id,
                        field_id=response.field_id,
                        metric_id=response.metric_id,
                        kind="unverified",
                        severity="medium",
                        details=f"{submission.entity_name} did not attach evidence for {response.metric_id}.",
                        suggested_action="Link to a source document, workbook, or interview note.",
                    )
                )

    return CompletenessReport(
        pack_id=pack.pack_id,
        engagement_id=pack.engagement_id,
        rows=rows,
        exceptions=exceptions,
    )


def rollup_multi_entity(
    pack: DataRequestPack,
    submissions: list[DataRoomSubmission],
) -> MultiEntityRollup:
    """Consolidate multiple entities onto a single fill-rate view."""
    required_metric_ids = [f.metric_id.upper() for f in pack.fields if f.required]
    per_entity_coverage: dict[str, float] = {}
    per_metric_counts: dict[str, int] = defaultdict(int)
    entity_count = len(submissions)

    for submission in submissions:
        responses = {r.metric_id.upper() for r in submission.responses if r.value.strip()}
        covered = len([m for m in required_metric_ids if m in responses])
        per_entity_coverage[submission.entity_name] = round(
            covered / len(required_metric_ids) if required_metric_ids else 1.0, 3
        )
        for metric in responses:
            per_metric_counts[metric] += 1

    per_metric_fill_rate = {
        metric_id: round(count / entity_count, 3) if entity_count else 0.0
        for metric_id, count in per_metric_counts.items()
    }
    metrics_missing = sorted(
        metric_id for metric_id in required_metric_ids if per_metric_counts.get(metric_id, 0) == 0
    )
    return MultiEntityRollup(
        engagement_id=pack.engagement_id,
        pack_id=pack.pack_id,
        entity_count=entity_count,
        metrics_covered=len([m for m in required_metric_ids if m in per_metric_counts]),
        metrics_missing=metrics_missing,
        per_entity_coverage=per_entity_coverage,
        per_metric_fill_rate=per_metric_fill_rate,
    )


def build_coaching_cards(
    report: CompletenessReport,
    *,
    pack: DataRequestPack,
    submissions: Iterable[DataRoomSubmission] | None = None,
) -> list[CoachingCard]:
    """Convert exceptions into investee coaching cards (Track 3.6 + 6.3).

    ``submissions`` is optional but recommended: without it the card can
    only derive the entity name from ``missing_metrics`` rows, which
    means ``unverified`` / ``stale`` / ``proxy`` exceptions on non-missing
    responses fall back to "Unknown". Passing the original submissions
    re-establishes the entity context via ``submission_id``.
    """
    cards: list[CoachingCard] = []
    field_index = {f.field_id: f for f in pack.fields}
    submission_index = {s.submission_id: s.entity_name for s in (submissions or [])}
    for exc in report.exceptions:
        field = field_index.get(exc.field_id)
        entity_name = submission_index.get(exc.submission_id, "")
        if not entity_name:
            row = next(
                (r for r in report.rows if _submission_matches(r, exc)),
                None,
            )
            entity_name = row.entity_name if row else "Unknown"
        message_parts = [exc.details or f"{exc.kind} exception for {exc.metric_id}"]
        if field and field.common_mistakes:
            message_parts.append("Common mistakes: " + "; ".join(field.common_mistakes))
        suggested = exc.suggested_action or (f"Refer to the guidance card for {exc.metric_id}.")
        if field and field.acceptable_evidence:
            suggested += " Acceptable evidence: " + "; ".join(field.acceptable_evidence)
        cards.append(
            CoachingCard(
                entity_name=entity_name,
                metric_id=exc.metric_id,
                message=" ".join(message_parts),
                suggested_action=suggested,
                severity=exc.severity,
            )
        )
    return cards


# ------------------------------------------------------------- default content


def _default_definition(metric_id: str, label: str) -> str:
    return (
        f"IRIS+ metric {metric_id} ({label}). Report the audited value for the "
        "reporting period in the requested unit; if an estimate is used, flag it "
        "as a proxy with a note."
    )


def _default_examples(metric_id: str) -> list[str]:
    return [
        "Annual audited value for the reporting entity.",
        "Portfolio-weighted rollup when the metric is calculated at fund level.",
    ]


def _default_evidence(metric_id: str) -> list[str]:
    return [
        "Audited financial statement or impact report extract",
        "Management approved data pack",
        "Interview note with the CFO/ESG lead",
    ]


def _default_mistakes(metric_id: str) -> list[str]:
    return [
        "Submitting a planned/budget figure instead of the actual value",
        "Omitting the unit or period",
        "Pasting a ratio when the metric asks for the absolute value",
    ]


def _submission_matches(row: CompletenessRow, exc: DataQualityException) -> bool:
    return any(m == exc.metric_id for m in row.missing_metrics)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def dedupe_requests(packs: list[dict]) -> dict:
    from impact_vision.impact.concordance import load_concordance

    concordance = load_concordance()
    routing = {}
    consolidated = []
    aliases = {
        "scope 1": "ghg_scope1_emissions",
        "scope1": "ghg_scope1_emissions",
        "direct ghg": "ghg_scope1_emissions",
    }
    for pack in packs:
        pack_id = str(pack.get("pack_id", pack.get("id", "pack")))
        for field in pack.get("fields", []):
            field_id = str(field.get("field_id", field.get("id", "field")))
            framework = str(field.get("framework", "iris"))
            datapoint = str(field.get("datapoint_id", field.get("metric_id", field_id)))
            entry = concordance.lookup(framework, datapoint)
            label = str(field.get("label", field.get("name", field_id))).lower()
            concept = (
                entry.concept_id
                if entry
                else next(
                    (value for key, value in aliases.items() if key in label),
                    f"unmapped:{pack_id}:{field_id}",
                )
            )
            if concept not in routing:
                consolidated.append(
                    {
                        "concept_id": concept,
                        "label": field.get("label", field.get("name", field_id)),
                        "unmapped": concept.startswith("unmapped:"),
                    }
                )
            routing.setdefault(concept, []).append(
                (pack_id, field_id, field.get("format", "value"))
            )
    return {"consolidated": consolidated, "routing": routing}


def answer_fanout(consolidated_answers: dict, routing: dict) -> dict[str, dict]:
    packs = {}
    for concept, routes in routing.items():
        if concept not in consolidated_answers:
            continue
        record = consolidated_answers[concept]
        value = record.model_dump(mode="json") if hasattr(record, "model_dump") else record
        for pack_id, field_id, fmt in routes:
            packs.setdefault(pack_id, {})[field_id] = {
                "value": value,
                "format": fmt,
                "period_alignment": "as reported; not silently re-based",
            }
    return packs


def burden_report(packs: list[dict], consolidated) -> dict:
    before = sum(len(pack.get("fields", [])) for pack in packs)
    after = len(consolidated.get("consolidated", consolidated))
    return {
        "fields_before": before,
        "fields_after": after,
        "estimated_hours_saved": round(max(0, before - after) * 5 / 60, 2),
        "assumption": "5 minutes per field; UpMetrics portfolio data-collection benchmark",
    }


def build_lp_dataroom(fund, companies, records) -> dict:
    """Build an in-memory, signed LP data-room artifact bundle."""
    import csv
    import hashlib
    import io
    import json
    from openpyxl import Workbook
    from impact_vision.impact.cids_export import export_cids
    from impact_vision.impact.concordance import load_concordance
    from impact_vision.impact.exports import text_only
    from impact_vision.impact.metric_records import portfolio_comparability_index
    from impact_vision.impact.signed_feed import get_signer
    from impact_vision.impact.xbrl_export import render_xbrl_json, tag_records

    fund_name = (
        fund.get("name", "Fund") if isinstance(fund, dict) else getattr(fund, "name", "Fund")
    )
    by_company = (
        records if isinstance(records, dict) else {company.name: [] for company in companies}
    )
    flat = [record for rows in by_company.values() for record in rows]
    concordance = load_concordance()
    tags, untaggable = tag_records(flat, "esrs_set1", concordance)
    artifacts: dict[str, bytes] = {}
    artifacts["portfolio.xbrl.json"] = json.dumps(
        render_xbrl_json(tags, fund_name, "current"), default=str, indent=2
    ).encode()
    csv_out = io.StringIO()
    writer = csv.DictWriter(
        csv_out, fieldnames=list(flat[0].model_dump(mode="json").keys()) if flat else ["metric_id"]
    )
    writer.writeheader()
    for record in flat:
        writer.writerow(text_only(record.model_dump(mode="json")))
    artifacts["metrics.csv"] = csv_out.getvalue().encode()
    coverage = {
        framework: {
            name: concordance.coverage_report(rows, framework) for name, rows in by_company.items()
        }
        for framework in ("issb", "esrs", "gri")
    }
    coverage["untaggable"] = untaggable
    artifacts["concordance_coverage.json"] = json.dumps(coverage, default=str, indent=2).encode()
    comparability = portfolio_comparability_index(by_company, concordance)
    artifacts["comparability.json"] = json.dumps(comparability, default=str, indent=2).encode()
    wb = Workbook()
    ws = wb.active
    ws.append(["Question", "Draft answer", "Review status"])
    ws.append(
        [
            "Evidence-bound DDQ responses",
            "Run ddq_responder and replace this reviewed artifact",
            "pending",
        ]
    )
    stream = io.BytesIO()
    wb.save(stream)
    artifacts["ddq_answers.xlsx"] = stream.getvalue()
    cids_docs = [
        export_cids(company, None, by_company.get(company.name, []), company.impact_targets)
        for company in companies
    ]
    artifacts["portfolio.cids.json"] = json.dumps(
        {"portfolio": cids_docs}, default=str, indent=2
    ).encode()
    hashes = {name: hashlib.sha256(blob).hexdigest() for name, blob in artifacts.items()}
    signer = get_signer("lp_dataroom")
    signature = signer.sign(json.dumps(hashes, sort_keys=True).encode())
    manifest = {"fund": fund_name, "files": hashes, "signature": signature, "signer_id": signer.id}
    artifacts["manifest.json"] = json.dumps(manifest, indent=2).encode()
    return {"manifest": manifest, "artifacts": artifacts}


def write_lp_dataroom_bundle(target_dir, fund, companies, records) -> dict:
    """Assemble the LP data-room bundle as actual files in ``target_dir``."""
    from pathlib import Path

    target = Path(target_dir).resolve()
    target.mkdir(parents=True, exist_ok=True)
    bundle = build_lp_dataroom(fund, companies, records)
    written = []
    for name, blob in bundle["artifacts"].items():
        if Path(name).name != name:
            raise ValueError(f"unsafe artifact name: {name}")
        artifact_path = target / name
        artifact_path.write_bytes(blob)
        written.append(str(artifact_path))
    return {"target_dir": str(target), "files": written, "manifest": bundle["manifest"]}


__all__ = [
    "answer_fanout",
    "burden_report",
    "dedupe_requests",
    "build_lp_dataroom",
    "write_lp_dataroom_bundle",
    "CoachingCard",
    "CompletenessReport",
    "CompletenessRow",
    "DataQualityException",
    "DataRequestField",
    "DataRequestPack",
    "DataRoomSubmission",
    "ExceptionKind",
    "FieldSubmission",
    "MultiEntityRollup",
    "build_coaching_cards",
    "build_data_request_pack",
    "apply_vsme_ceiling",
    "edci_request_fields",
    "vsme_request_fields",
    "rollup_multi_entity",
    "score_completeness",
]
