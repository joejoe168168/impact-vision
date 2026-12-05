"""FastAPI REST endpoints for Impact Vision — full tool coverage.

Usage:
    pip install fastapi uvicorn
    uvicorn impact_vision.api_gateway.router:app --reload

Endpoints (v1):
    GET  /api/v1/health               - Health check (version + live tool count)
    GET  /api/v1/tools                - Every impact tool with its JSON input schema
    GET  /api/v1/tools/{name}         - One tool's schema
    POST /api/v1/tools/{name}         - Run any impact tool (generated from the registry)
    GET  /api/v1/playbooks            - Advisor playbooks (multi-tool workflows)
    POST /api/v1/score                - 5-Dimension impact scoring
    POST /api/v1/sdg-map              - SDG alignment mapping
    POST /api/v1/data-quality         - Metric data quality assessment
    POST /api/v1/greenwashing         - Greenwashing risk detection
    POST /api/v1/gap-analysis         - Core metric gap analysis
    POST /api/v1/validate             - Metric data validation pipeline
    POST /api/v1/framework            - Multi-framework ESG assessment
    POST /api/v1/cross-reference      - Cross-framework metric lookup
    POST /api/v1/risk-opportunity     - Impact risk/opportunity assessment
    POST /api/v1/metric-recommend     - IRIS+ metric recommendations
    POST /api/v1/exclusion-screen     - Exclusion criteria screening
    POST /api/v1/report               - Impact report generation
    POST /api/v1/decision-workflow    - Quick screen, IC workflow, deal comparison, LP readiness
    POST /api/v1/regulatory-calendar  - Regulatory deadline calendar
    POST /api/v1/pitch-deck           - Pitch deck analysis
    POST /api/v1/ddq-export           - LP DDQ export
    POST /api/v1/pipeline             - Pipeline management
    POST /api/v1/monitoring           - Continuous monitoring
    POST /api/v1/improvement-advisor  - Improvement recommendations
    POST /api/v1/narrative            - Narrative generation
    POST /api/v1/esg-toolbox          - ESG toolbox recommendation/readiness workflow
    POST /api/v1/batch                - Batch multi-company assessment
    POST /api/v1/webhook              - Register webhook
    GET  /api/v1/webhooks             - List webhooks
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any

try:
    from fastapi import Depends, FastAPI, HTTPException, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
except ImportError:
    raise ImportError(
        "FastAPI is required for the REST API gateway. Install with: pip install fastapi uvicorn"
    )

from pydantic import BaseModel, Field, ValidationError

from impact_vision.impact.database import get_metric_store
from impact_vision.impact.five_dimensions import assess_five_dimensions
from impact_vision.impact.gap_analysis import analyze_gaps
from impact_vision.impact.greenwashing import assess_greenwashing
from impact_vision.impact.models import Company
from impact_vision.impact.sdg_mapper import map_sdg_alignment
from impact_vision.tools.impact.common import infer_themes, normalize_metric_map, normalize_sdg_goals

from impact_vision.api_gateway.security import (
    LocalGuardMiddleware,
    configured_api_key,
    parse_origins,
    token_matches,
)

logger = logging.getLogger(__name__)


def _parse_cors_origins(raw: str | None) -> list[str]:
    """Parse comma-separated CORS origins. Empty = same-origin only (v8 W0.1).

    ``*`` is still accepted when set explicitly, but never with credentials.
    """
    return parse_origins(raw)


_CORS_ORIGINS = _parse_cors_origins(os.environ.get("IMPACT_VISION_CORS_ORIGINS"))
_CORS_ALLOW_CREDENTIALS = bool(_CORS_ORIGINS) and "*" not in _CORS_ORIGINS


def _package_version() -> str:
    from impact_vision.web.chat_api import _version

    return _version()


app = FastAPI(
    title="Impact Vision API",
    description=(
        "AI-powered impact measurement and SDG alignment API for "
        "VC and impact investment funds. Every impact agent tool is available at "
        "POST /api/v1/tools/{name} (schemas at GET /api/v1/tools); the named "
        "endpoints below are kept for existing integrations."
    ),
    version=_package_version(),
)

from impact_vision.api_gateway.oidc import IdentityMiddleware, build_auth_router  # noqa: E402

app.add_middleware(IdentityMiddleware)  # inner: who is calling, and may they (v8 W5.3)
app.include_router(build_auth_router())
app.add_middleware(LocalGuardMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=_CORS_ALLOW_CREDENTIALS,
    allow_methods=["*"],
    allow_headers=["*"],
)

for _middleware in app.user_middleware:
    if _middleware.cls is CORSMiddleware and not hasattr(_middleware, "kwargs"):
        _middleware.kwargs = _middleware.options  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# Authentication (API Key)
# ---------------------------------------------------------------------------


def _reject_server_paths(**fields: Any) -> None:
    """Legacy routes get the same rule as /api/v1/tools/*: no server paths/URLs."""
    from impact_vision.impact.surfaces import ALLOW_PATHS_ENV, _allow_paths

    blocked = sorted(name for name, value in fields.items() if value)
    if blocked and not _allow_paths(None):
        raise HTTPException(
            status_code=400,
            detail=(f"{', '.join(blocked)} cannot be set over this API (the server would read "
                    f"its own files/URLs). Send the content inline, or set {ALLOW_PATHS_ENV}=1 "
                    "on a trusted single-user deployment."),
        )


async def _ensure_webhook_target(url: str) -> None:
    from impact_vision.utils.network_guard import NetworkGuardError, ensure_public_http_url

    try:
        await ensure_public_http_url(url)
    except NetworkGuardError as exc:
        raise HTTPException(status_code=400, detail=f"Webhook URL refused: {exc}") from exc

_bearer_scheme = HTTPBearer(auto_error=False)


async def verify_api_key(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> None:
    """Verify the bearer token when IMPACT_VISION_API_KEY is set (read per request)."""
    if not configured_api_key():
        return
    from impact_vision.impact.identity import current_identity

    if current_identity().auth in {"oidc", "api_key"}:  # signed in through IdentityMiddleware
        return
    if request.url.path in {"/api/v1/health", "/health"}:
        return
    token = credentials.credentials if credentials else request.headers.get("x-api-key", "")
    if not token_matches(token):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ---------------------------------------------------------------------------
# Request/Response Models
# ---------------------------------------------------------------------------


class CompanyRequest(BaseModel):
    company_name: str
    company_description: str = ""
    sector: str = ""
    geography: str = ""
    impact_themes: list[str] = Field(default_factory=list)
    reported_metrics: dict[str, str] = Field(default_factory=dict)
    sdg_claims: list[int] = Field(default_factory=list)


class SurveyWebhookRequest(BaseModel):
    dispatch: dict[str, Any]
    consent: dict[str, Any]
    payload: dict[str, Any]


class FrameworkRequest(BaseModel):
    framework: str = Field(
        description="Framework ID: gri, sasb, tcfd, sfdr, edci, unpri, issb_s1, issb_s2, esrs, opim, all"
    )
    action: str = "assess"
    company_name: str = ""
    company_description: str = ""
    document_text: str = ""
    sector: str = ""
    reported_metrics: dict[str, str] = Field(default_factory=dict)
    structured_inputs: dict[str, Any] = Field(default_factory=dict)


class CrossReferenceRequest(BaseModel):
    action: str = "lookup"
    metric_id: str = ""
    standard: str = "any"
    framework: str = ""
    concept: str = ""


class ReportRequest(CompanyRequest):
    impact_targets: dict[str, str] | list[dict[str, Any]] = Field(default_factory=dict)
    metric_history: list[dict[str, Any]] = Field(default_factory=list)
    impact_claims: list[dict[str, Any]] = Field(default_factory=list)
    output_format: str = Field(
        default="json", description="Output format: text, html, csv, json, xlsx, pdf"
    )
    report_type: str = Field(
        default="full", description="Report type: full, target_progress, lp_ready"
    )


class DecisionWorkflowRequest(CompanyRequest):
    action: str = Field(
        default="quick_screen", description="quick_screen, ic_workflow, deal_compare, lp_readiness"
    )
    claims: list[dict[str, Any]] = Field(default_factory=list)
    metric_records: list[dict[str, Any]] = Field(default_factory=list)
    company_a: dict[str, Any] = Field(default_factory=dict)
    company_b: dict[str, Any] = Field(default_factory=dict)
    thesis_path: str = ""
    dd_coverage_pct: float | None = None
    exclusion_pass: bool | None = None
    memo_format: str = "markdown"
    output_format: str = "json"


class RegulatoryCalendarRequest(BaseModel):
    action: str = Field(default="schedule", description="schedule or list_jurisdictions")
    jurisdiction: str = "EU"
    fiscal_year_end: str = ""
    engagement_id: str = ""
    owner: str = ""
    output_format: str = "json"


class PipelineRequest(BaseModel):
    action: str = Field(
        description="Action: add, update, list, get, delete, transition, history, summary"
    )
    company_name: str = ""
    stage: str = ""
    sector: str = ""
    notes: str = ""
    priority: str = "medium"
    sdg_focus: list[int] = Field(default_factory=list)


class MonitoringRequest(BaseModel):
    action: str = Field(
        description="Action: set_schedule, get_schedule, list_due, record_metric, check_alerts, reassess, dashboard"
    )
    company_name: str = ""
    metric_id: str = ""
    value: float | str | None = None
    frequency: str = "quarterly"


class MetricValidationRequest(BaseModel):
    metrics: dict[str, Any] = Field(description="Metric ID -> value mapping to validate")
    sector: str = ""


class NarrativeRequest(BaseModel):
    section: str = Field(
        default="executive_summary",
        description="Section: executive_summary, key_findings, impact_narrative, case_study, full",
    )
    company_name: str = ""
    company_description: str = ""
    sector: str = ""
    reported_metrics: dict[str, str] = Field(default_factory=dict)
    audience: str = "investor"


class ESGToolboxRequest(BaseModel):
    action: str = Field(
        default="recommend",
        description="recommend, workflow, input_plan, list, search, get, methodology, checklist, assess, crosswalk, source_profile",
    )
    tool_id: str = Field(
        default="", description="Optional toolbox module ID or alias, e.g. ghg, cbam, battery."
    )
    category: str = Field(
        default="all", description="all, disclosure, rating, export, supplier, carbon"
    )
    query: str = Field(default="", description="Plain-English search query.")
    sector: str = ""
    jurisdiction: str = ""
    company_description: str = ""
    document_text: str = ""
    reported_metrics: dict[str, Any] = Field(default_factory=dict)
    product_code: str = ""
    country: str = ""
    supplier_profile: str = ""
    output_format: str = "json"


class BatchRequest(BaseModel):
    companies: list[CompanyRequest]
    analyses: list[str] = Field(
        default_factory=lambda: ["score"],
        description="Analyses to run: score, sdg_map, greenwashing, gap_analysis, risk_opportunity",
    )


class WebhookRegistration(BaseModel):
    url: str = Field(description="Webhook callback URL")
    events: list[str] = Field(
        default_factory=lambda: ["metric_update"],
        description="Events: metric_update, score_change, threshold_breach, assessment_complete, alert_fired, tool_complete",
    )
    company_name: str = ""
    secret: str = Field(
        default="", description="Optional HMAC secret for webhook signature verification"
    )


# Webhooks and batch jobs live in the state store so they survive a restart
# and are shared by every worker (v8 W5.4).
_GATEWAY = "gateway"
_running_jobs: set[str] = set()


def _state():  # noqa: ANN202
    from impact_vision.impact.state_store import get_state_store

    return get_state_store()


def _webhook_list() -> list[dict]:
    store = _state()
    return [w for k in store.keys(_GATEWAY, "webhook") if (w := store.get(_GATEWAY, "webhook", k))]


def _save_job(job_id: str, job: dict) -> None:
    _state().put(_GATEWAY, "batch_job", job_id, job)


def _build_company(req: CompanyRequest) -> Company:
    reported_metrics, _ = normalize_metric_map(req.reported_metrics)
    sdg_claims, _ = normalize_sdg_goals(req.sdg_claims)
    return Company(
        name=req.company_name,
        description=req.company_description,
        sector=req.sector,
        geography=req.geography,
        impact_themes=infer_themes(f"{req.company_description} {req.sector}", req.impact_themes),
        reported_metrics=reported_metrics,
        sdg_claims=sdg_claims,
    )


def _get_tool_context():
    from impact_vision.tools.base import ToolExecutionContext

    return ToolExecutionContext(cwd=Path.cwd())


def _coerce_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


async def _fire_webhooks(event: str, payload: dict) -> None:
    """Fire registered webhooks for an event (best-effort, non-blocking)."""
    try:
        import httpx
    except ImportError:
        return
    for wh in _webhook_list():
        if event not in wh["events"]:
            continue
        if wh.get("company_name") and wh["company_name"] != payload.get("company", ""):
            continue
        body = {"event": event, "timestamp": time.time(), "data": payload}
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if wh.get("secret"):
            import json as _json

            sig = hashlib.sha256(
                (wh["secret"] + _json.dumps(body, sort_keys=True)).encode()
            ).hexdigest()
            headers["X-Webhook-Signature"] = sig
        try:
            await _ensure_webhook_target(wh["url"])  # DNS may have changed since registration
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                await client.post(wh["url"], json=body, headers=headers)
        except Exception as exc:
            logger.warning("Webhook delivery failed for %s: %s", wh["url"], exc)


# ---------------------------------------------------------------------------
# Core Endpoints
# ---------------------------------------------------------------------------


@app.get("/health", include_in_schema=False)
@app.get("/api/v1/health")
async def health():
    import impact_vision.tools.impact as impact_tools
    from impact_vision.web.chat_api import _version

    return {
        "status": "ok",
        "version": _version(),
        "engine": "impact-vision",
        "tools": len(impact_tools.__all__),
    }


# ---------------------------------------------------------------------------
# Registry-generated tool routes (v7 W3.1)
# ---------------------------------------------------------------------------


@app.get("/api/v1/tools", dependencies=[Depends(verify_api_key)])
async def list_tools(schemas: bool = False):
    from impact_vision.impact.surfaces import AREAS, tool_manifest

    return {"tools": tool_manifest(include_schema=schemas), "areas": list(AREAS) + ["More"]}


@app.get("/api/v1/tools/{name}", dependencies=[Depends(verify_api_key)])
async def describe_tool(name: str):
    from impact_vision.impact.surfaces import ToolNotFound, get_surface_tool, tool_entry

    try:
        return tool_entry(get_surface_tool(name))
    except ToolNotFound:
        raise HTTPException(status_code=404, detail=f"Unknown tool {name!r}; see GET /api/v1/tools")


@app.post("/api/v1/tools/{name}", dependencies=[Depends(verify_api_key)])
async def call_tool(name: str, payload: dict[str, Any] | None = None):
    from impact_vision.impact.surfaces import PathFieldRejected, ToolNotFound, run_tool

    try:
        result = await run_tool(name, payload or {}, cwd=_get_tool_context().cwd)
    except ToolNotFound:
        raise HTTPException(status_code=404, detail=f"Unknown tool {name!r}; see GET /api/v1/tools")
    except PathFieldRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False))
    if result["is_error"]:
        raise HTTPException(status_code=400, detail=result["output"])
    await _fire_webhooks("tool_complete", {"tool": name})
    return result


@app.get("/api/v1/playbooks", dependencies=[Depends(verify_api_key)])
async def playbooks():
    from impact_vision.impact.tool_advisor import list_playbooks

    return {"playbooks": list_playbooks()}


@app.post("/api/v1/score", dependencies=[Depends(verify_api_key)])
async def score_company(req: CompanyRequest):
    try:
        store = get_metric_store()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    company = _build_company(req)
    result = assess_five_dimensions(company, store)
    payload = {
        "company": req.company_name,
        "overall_score": result.overall_score,
        "overall_grade": result.overall_grade,
        "overall_provenance": result.overall_provenance,
        "dimensions": {
            dim: {
                "score": getattr(result, dim).score,
                "provenance": getattr(result, dim).provenance,
                "metrics_reported": getattr(result, dim).metrics_reported,
            }
            for dim in ("what", "who", "how_much", "contribution", "risk")
        },
    }
    await _fire_webhooks("score_change", payload)
    return payload


@app.post("/api/v1/sdg-map", dependencies=[Depends(verify_api_key)])
async def sdg_map(req: CompanyRequest):
    try:
        store = get_metric_store()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    company = _build_company(req)
    alignments = map_sdg_alignment(company, store)
    return {
        "company": req.company_name,
        "alignments": [
            {
                "goal": a.goal,
                "goal_name": a.goal_name,
                "score": a.score,
                "confidence": a.confidence,
                "provenance": a.provenance,
                "matched_metrics": a.matched_metrics,
            }
            for a in alignments
            if a.score > 0
        ],
    }


@app.post("/api/v1/data-quality", dependencies=[Depends(verify_api_key)])
async def data_quality(req: CompanyRequest):
    try:
        store = get_metric_store()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    metrics = req.reported_metrics
    unknown_ids = [mid for mid in metrics if store.get(mid) is None]
    placeholder_values = [
        mid
        for mid, val in metrics.items()
        if str(val).strip().lower() in ("tbd", "n/a", "na", "pending", "")
    ]

    total = len(metrics)
    valid = total - len(unknown_ids) - len(placeholder_values)
    quality_score = round((valid / total) * 100, 1) if total > 0 else 0

    return {
        "company": req.company_name,
        "total_metrics": total,
        "valid_metrics": valid,
        "unknown_ids": unknown_ids,
        "placeholder_values": placeholder_values,
        "quality_score": quality_score,
    }


@app.post("/api/v1/greenwashing", dependencies=[Depends(verify_api_key)])
async def greenwashing_check(req: CompanyRequest):
    company = _build_company(req)
    result = assess_greenwashing(company)
    return {
        "company": req.company_name,
        "overall_score": result.overall_score,
        "classification": result.classification,
        "flags": result.flags,
        "sub_scores": {
            "claim_metric_gap": result.claim_metric_gap,
            "adverse_omission": result.adverse_omission,
            "specificity": result.specificity,
            "selectivity": result.selectivity,
            "verification": result.verification,
        },
        "recommendations": result.recommendations,
    }


@app.post("/api/v1/gap-analysis", dependencies=[Depends(verify_api_key)])
async def gap_analysis_endpoint(req: CompanyRequest):
    try:
        store = get_metric_store()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    company = _build_company(req)
    result = analyze_gaps(company, store)
    return {
        "company": req.company_name,
        "coverage_percentage": result["coverage_percentage"],
        "metrics_reported": result["metrics_reported"],
        "metrics_missing": result["metrics_missing"],
        "recommendations": result.get("recommendations", []),
    }


@app.post("/api/v1/validate", dependencies=[Depends(verify_api_key)])
async def validate_metrics(req: MetricValidationRequest):
    try:
        store = get_metric_store()
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e))

    issues: list[dict] = []
    valid_count = 0
    for mid, val in req.metrics.items():
        metric_def = store.get(mid)
        if metric_def is None:
            issues.append({"metric_id": mid, "issue": "unknown_metric_id", "severity": "error"})
            continue
        val_str = str(val).strip()
        if val_str.lower() in ("tbd", "n/a", "na", "pending", ""):
            issues.append(
                {
                    "metric_id": mid,
                    "issue": "placeholder_value",
                    "severity": "warning",
                    "value": val_str,
                }
            )
            continue
        try:
            float(val_str.replace(",", "").replace("%", ""))
            valid_count += 1
        except ValueError:
            if len(val_str) < 500:
                valid_count += 1
            else:
                issues.append(
                    {
                        "metric_id": mid,
                        "issue": "invalid_format",
                        "severity": "warning",
                        "value": val_str[:100],
                    }
                )

    return {
        "total": len(req.metrics),
        "valid": valid_count,
        "issues_count": len(issues),
        "issues": issues,
        "passed": len(issues) == 0,
    }


# ---------------------------------------------------------------------------
# New Endpoints (Phase 10)
# ---------------------------------------------------------------------------


@app.post("/api/v1/framework", dependencies=[Depends(verify_api_key)])
async def framework_assess(req: FrameworkRequest):
    from pydantic import ValidationError as PydanticValidationError

    from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool

    tool = FrameworkTool()
    fw_aliases = {"sfdr": "sfdr_pai", "eu_tax": "eu_taxonomy"}
    fw_key = fw_aliases.get(req.framework.strip().lower(), req.framework)
    try:
        args = FrameworkInput(
            framework=fw_key,  # type: ignore[arg-type]
            action=req.action,  # type: ignore[arg-type]
            description=req.company_description,
            document_text=req.document_text,
            sector=req.sector,
            reported_metrics=req.reported_metrics,
            structured_inputs=req.structured_inputs,
        )
    except PydanticValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result = await tool.execute(args, _get_tool_context())
    if result.is_error:
        raise HTTPException(status_code=400, detail=result.output)
    return {"result": result.output, "metadata": result.metadata}


@app.post("/api/v1/assessments/diff", dependencies=[Depends(verify_api_key)])
async def assessments_diff_endpoint(req: dict[str, Any]):
    """Compare two stored assessment IDs or two inline assessment payloads longitudinally."""
    from impact_vision.impact.company_record import diff_assessments, diff_assessments_by_id

    older_id = str(req.get("older_id") or "").strip()
    newer_id = str(req.get("newer_id") or "").strip()
    if older_id and newer_id:
        diff = diff_assessments_by_id(older_id, newer_id)
        if diff is None:
            raise HTTPException(status_code=404, detail=f"Assessment not found: {older_id!r} or {newer_id!r}")
        return diff
    older = req.get("older")
    newer = req.get("newer")
    if isinstance(older, dict) and isinstance(newer, dict):
        return diff_assessments(older, newer)
    raise HTTPException(
        status_code=400,
        detail="Provide either {'older_id': ..., 'newer_id': ...} or {'older': {...}, 'newer': {...}}.",
    )


@app.post("/api/v1/cross-reference", dependencies=[Depends(verify_api_key)])
async def cross_reference_endpoint(req: CrossReferenceRequest):
    from impact_vision.tools.impact.cross_reference_tool import (
        CrossReferenceInput,
        CrossReferenceTool,
    )

    tool = CrossReferenceTool()
    normalized_action = req.action
    if req.concept and not req.metric_id and req.action == "lookup":
        normalized_action = "search"
    args = CrossReferenceInput(
        action=normalized_action,
        metric_id=req.metric_id,
        standard=req.standard if req.standard != "any" else req.framework or "any",
        query=req.concept,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/risk-opportunity", dependencies=[Depends(verify_api_key)])
async def risk_opportunity(req: CompanyRequest):
    from impact_vision.tools.impact.impact_risk_opportunity_tool import (
        ImpactRiskOpportunityInput,
        ImpactRiskOpportunityTool,
    )

    tool = ImpactRiskOpportunityTool()
    args = ImpactRiskOpportunityInput(
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        reported_metrics=req.reported_metrics,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/metric-recommend", dependencies=[Depends(verify_api_key)])
async def metric_recommend(req: CompanyRequest):
    from impact_vision.tools.impact.metric_recommender_tool import (
        MetricRecommenderInput,
        MetricRecommenderTool,
    )

    tool = MetricRecommenderTool()
    args = MetricRecommenderInput(
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        impact_themes=req.impact_themes,
        reported_metrics=req.reported_metrics,
        sdg_claims=req.sdg_claims,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/exclusion-screen", dependencies=[Depends(verify_api_key)])
async def exclusion_screen(req: CompanyRequest):
    from impact_vision.tools.impact.exclusion_screening_tool import (
        ExclusionScreeningInput,
        ExclusionScreeningTool,
    )

    tool = ExclusionScreeningTool()
    args = ExclusionScreeningInput(
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        reported_metrics=req.reported_metrics,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/report", dependencies=[Depends(verify_api_key)])
async def generate_report(req: ReportRequest):
    from impact_vision.tools.impact.impact_report_tool import ImpactReportInput, ImpactReportTool

    tool = ImpactReportTool()
    args = ImpactReportInput(
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        geography=req.geography,
        impact_themes=req.impact_themes,
        reported_metrics=req.reported_metrics,
        sdg_claims=req.sdg_claims,
        impact_targets=req.impact_targets,
        metric_history=req.metric_history,
        impact_claims=req.impact_claims,
        output_format=req.output_format,
        report_type=req.report_type,
    )
    result = await tool.execute(args, _get_tool_context())
    payload = {"result": result.output, "format": req.output_format, "report_type": req.report_type}
    await _fire_webhooks(
        "assessment_complete", {"company": req.company_name, "report_type": req.report_type}
    )
    return payload


@app.post("/api/v1/decision-workflow", dependencies=[Depends(verify_api_key)])
async def decision_workflow_endpoint(req: DecisionWorkflowRequest):
    from impact_vision.tools.impact.decision_workflow_tool import (
        DecisionWorkflowInput,
        DecisionWorkflowTool,
    )

    _reject_server_paths(thesis_path=req.thesis_path)
    tool = DecisionWorkflowTool()
    args = DecisionWorkflowInput(
        action=req.action,  # type: ignore[arg-type]
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        geography=req.geography,
        impact_themes=req.impact_themes,
        reported_metrics=req.reported_metrics,
        sdg_claims=req.sdg_claims,
        claims=req.claims,
        metric_records=req.metric_records,
        company_a=req.company_a,
        company_b=req.company_b,
        thesis_path=req.thesis_path,
        dd_coverage_pct=req.dd_coverage_pct,
        exclusion_pass=req.exclusion_pass,
        memo_format=req.memo_format,  # type: ignore[arg-type]
        output_format=req.output_format,  # type: ignore[arg-type]
    )
    result = await tool.execute(args, _get_tool_context())
    if result.is_error:
        raise HTTPException(status_code=400, detail=result.output)
    return {"result": result.output, "metadata": result.metadata}


@app.post("/api/v1/regulatory-calendar", dependencies=[Depends(verify_api_key)])
async def regulatory_calendar_endpoint(req: RegulatoryCalendarRequest):
    from impact_vision.tools.impact.regulatory_calendar_tool import (
        RegulatoryCalendarInput,
        RegulatoryCalendarTool,
    )

    tool = RegulatoryCalendarTool()
    args = RegulatoryCalendarInput(
        action=req.action,  # type: ignore[arg-type]
        jurisdiction=req.jurisdiction,  # type: ignore[arg-type]
        fiscal_year_end=req.fiscal_year_end,
        engagement_id=req.engagement_id,
        owner=req.owner,
        output_format=req.output_format,  # type: ignore[arg-type]
    )
    result = await tool.execute(args, _get_tool_context())
    if result.is_error:
        raise HTTPException(status_code=400, detail=result.output)
    return {"result": result.output, "metadata": result.metadata}


@app.post("/api/v1/pitch-deck", dependencies=[Depends(verify_api_key)])
async def analyze_pitch_deck(req: dict[str, Any]):
    from impact_vision.tools.impact.pitch_deck_analyze_tool import (
        PitchDeckAnalyzeInput,
        PitchDeckAnalyzeTool,
    )

    _reject_server_paths(
        file_path=req.get("file_path"),
        url=req.get("url"),
        save_company_yaml=req.get("save_company_yaml"),
    )
    tool = PitchDeckAnalyzeTool()
    args = PitchDeckAnalyzeInput(
        file_path=req.get("file_path", ""),
        text=req.get("text", ""),
        url=req.get("url", ""),
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


class DdqExportRequest(CompanyRequest):
    template: str = "ilpa"


@app.post("/api/v1/ddq-export", dependencies=[Depends(verify_api_key)])
async def ddq_export(req: DdqExportRequest):
    from impact_vision.tools.impact.lp_ddq_export_tool import LpDdqExportInput, LpDdqExportTool

    tool = LpDdqExportTool()
    args = LpDdqExportInput(
        template=req.template,  # type: ignore[arg-type]
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        geography=req.geography,
        impact_themes=req.impact_themes,
        reported_metrics=req.reported_metrics,
        sdg_claims=req.sdg_claims,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/pipeline", dependencies=[Depends(verify_api_key)])
async def pipeline_endpoint(req: PipelineRequest):
    from impact_vision.tools.impact.pipeline_tool import PipelineInput, PipelineTool

    tool = PipelineTool()
    args = PipelineInput(
        action=req.action,
        company_name=req.company_name,
        pipeline_stage=req.stage or "sourcing",
        sector=req.sector,
        notes=req.notes,
        priority=req.priority,
        sdg_focus=req.sdg_focus,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/monitoring", dependencies=[Depends(verify_api_key)])
async def monitoring_endpoint(req: MonitoringRequest):
    from impact_vision.tools.impact.monitoring_tool import MonitoringInput, MonitoringTool

    tool = MonitoringTool()
    args = MonitoringInput(
        action=req.action,
        company_name=req.company_name,
        metric_id=req.metric_id,
        metric_value=_coerce_float(req.value),
        frequency=req.frequency,
    )
    result = await tool.execute(args, _get_tool_context())
    if req.action == "record_metric" and "alert" in result.output.lower():
        await _fire_webhooks(
            "alert_fired", {"company": req.company_name, "metric_id": req.metric_id}
        )
    return {"result": result.output}


@app.post("/api/v1/improvement-advisor", dependencies=[Depends(verify_api_key)])
async def improvement_advisor_endpoint(req: CompanyRequest):
    from impact_vision.tools.impact.improvement_advisor_tool import (
        ImprovementAdvisorInput,
        ImprovementAdvisorTool,
    )

    tool = ImprovementAdvisorTool()
    args = ImprovementAdvisorInput(
        action="recommend",
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        geography=req.geography,
        reported_metrics=req.reported_metrics,
        sdg_claims=req.sdg_claims,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/narrative", dependencies=[Depends(verify_api_key)])
async def narrative_endpoint(req: NarrativeRequest):
    from impact_vision.tools.impact.narrative_tool import NarrativeInput, NarrativeTool

    tool = NarrativeTool()
    normalized_action = "full_narrative" if req.section == "full" else req.section
    normalized_audience = "lp" if req.audience == "investor" else req.audience
    args = NarrativeInput(
        action=normalized_action,
        company_name=req.company_name,
        company_description=req.company_description,
        sector=req.sector,
        reported_metrics=req.reported_metrics,
        audience=normalized_audience,
    )
    result = await tool.execute(args, _get_tool_context())
    return {"result": result.output}


@app.post("/api/v1/esg-toolbox", dependencies=[Depends(verify_api_key)])
async def esg_toolbox_endpoint(req: ESGToolboxRequest):
    from impact_vision.tools.impact.esg_toolbox_tool import ESGToolboxInput, ESGToolboxTool

    tool = ESGToolboxTool()
    try:
        args = ESGToolboxInput(
            action=req.action,  # type: ignore[arg-type]
            tool_id=req.tool_id,
            category=req.category,  # type: ignore[arg-type]
            query=req.query,
            sector=req.sector,
            jurisdiction=req.jurisdiction,
            company_description=req.company_description,
            document_text=req.document_text,
            reported_metrics=req.reported_metrics,
            product_code=req.product_code,
            country=req.country,
            supplier_profile=req.supplier_profile,
            output_format=req.output_format,  # type: ignore[arg-type]
        )
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=exc.errors()) from exc
    result = await tool.execute(args, _get_tool_context())
    if result.is_error:
        raise HTTPException(status_code=400, detail=result.output)
    return {"result": result.output, "metadata": result.metadata}


# ---------------------------------------------------------------------------
# Batch API (10.3.3)
# ---------------------------------------------------------------------------


@app.post("/api/v1/batch", dependencies=[Depends(verify_api_key)])
async def batch_assess(req: BatchRequest):
    """Submit multiple companies for assessment. Returns a job ID for async processing."""
    job_id = str(uuid.uuid4())
    job: dict[str, Any] = {
        "status": "processing",
        "total": len(req.companies),
        "completed": 0,
        "results": [],
    }
    _save_job(job_id, job)
    _running_jobs.add(job_id)

    async def _run_batch():
        for company_req in req.companies:
            entry: dict[str, Any] = {"company": company_req.company_name}
            try:
                company = _build_company(company_req)
                store = get_metric_store()

                if "score" in req.analyses:
                    r = assess_five_dimensions(company, store)
                    entry["score"] = {
                        "overall_score": r.overall_score,
                        "overall_grade": r.overall_grade,
                        "dimensions": {
                            d: {"score": getattr(r, d).score}
                            for d in ("what", "who", "how_much", "contribution", "risk")
                        },
                    }
                if "sdg_map" in req.analyses:
                    alignments = map_sdg_alignment(company, store)
                    entry["sdg_map"] = [
                        {"goal": a.goal, "score": a.score} for a in alignments if a.score > 0
                    ]
                if "greenwashing" in req.analyses:
                    gw = assess_greenwashing(company)
                    entry["greenwashing"] = {
                        "score": gw.overall_score,
                        "classification": gw.classification,
                    }
                if "gap_analysis" in req.analyses:
                    gaps = analyze_gaps(company, store)
                    missing_count = gaps.get("metrics_missing")
                    if not isinstance(missing_count, int):
                        missing_count = len(missing_count or gaps.get("missing") or [])
                    entry["gap_analysis"] = {
                        "coverage": gaps["coverage_percentage"],
                        "missing": missing_count,
                    }
                if "risk_opportunity" in req.analyses:
                    from impact_vision.impact.risk_opportunity import assess_impact_risk_opportunity

                    ro = assess_impact_risk_opportunity(company)
                    entry["risk_opportunity"] = {
                        "risks": len(ro["risks"]),
                        "opportunities": len(ro["opportunities"]),
                        "risk_score": ro["risk_score"],
                        "opportunity_score": ro["opportunity_score"],
                        "net_risk_score": round(ro["risk_score"] - ro["opportunity_score"], 1),
                    }
            except Exception as exc:
                entry["error"] = str(exc)

            job["results"].append(entry)
            job["completed"] += 1
            _save_job(job_id, job)

        job["status"] = "complete"
        _save_job(job_id, job)
        _running_jobs.discard(job_id)
        await _fire_webhooks(
            "assessment_complete",
            {
                "batch_job_id": job_id,
                "total": len(req.companies),
            },
        )

    asyncio.create_task(_run_batch())
    return {"job_id": job_id, "status": "processing", "total": len(req.companies)}


@app.get("/api/v1/batch/{job_id}", dependencies=[Depends(verify_api_key)])
async def batch_status(job_id: str):
    job = _state().get(_GATEWAY, "batch_job", job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Batch job not found")
    if job["status"] == "processing" and job_id not in _running_jobs:
        job["status"] = "interrupted"  # the process running it stopped; results so far are kept
    return job


@app.post("/api/v1/surveys/webhook/{channel_id}", dependencies=[Depends(verify_api_key)])
async def survey_delivery_webhook(channel_id: str, request: SurveyWebhookRequest):
    """Normalize a delivery-provider webhook and ingest it under active consent."""
    from impact_vision.impact.audit_trail import AuditTrail
    from impact_vision.impact.evidence_graph import EvidenceGraph
    from impact_vision.impact.stakeholder_voice import ConsentRecord
    from impact_vision.impact.survey_delivery import (
        SurveyDispatch,
        build_webhook_payload_parser,
        ingest_response,
    )

    if channel_id not in {"whatsapp", "sms", "voice", "web_link"}:
        raise HTTPException(status_code=404, detail="Unknown survey delivery channel")
    try:
        dispatch = SurveyDispatch.model_validate(request.dispatch)
        consent = ConsentRecord.model_validate(request.consent)
        parsed = build_webhook_payload_parser(channel_id)(request.payload)
        return ingest_response(dispatch, parsed, EvidenceGraph(), AuditTrail(), consent)
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Webhook Management (10.3.4)
# ---------------------------------------------------------------------------


@app.post("/api/v1/webhook", dependencies=[Depends(verify_api_key)])
async def register_webhook(reg: WebhookRegistration):
    await _ensure_webhook_target(reg.url)
    webhook_id = str(uuid.uuid4())
    _state().put(_GATEWAY, "webhook", webhook_id, {
        "id": webhook_id,
        "url": reg.url,
        "events": reg.events,
        "company_name": reg.company_name,
        "secret": reg.secret,
    })
    return {
        "status": "registered",
        "webhook_id": webhook_id,
        "url": reg.url,
        "events": reg.events,
        "note": "Webhooks trigger on: assessment_complete, score_change, alert_fired, metric_update, threshold_breach, tool_complete",
    }


@app.get("/api/v1/webhooks", dependencies=[Depends(verify_api_key)])
async def list_webhooks():
    return {
        "webhooks": [
            {
                "id": w["id"],
                "url": w["url"],
                "events": w["events"],
                "company_name": w.get("company_name", ""),
            }
            for w in _webhook_list()
        ]
    }


@app.delete("/api/v1/webhook/{webhook_id}", dependencies=[Depends(verify_api_key)])
async def delete_webhook(webhook_id: str):
    if not _state().get(_GATEWAY, "webhook", webhook_id):
        raise HTTPException(status_code=404, detail="Webhook not found")
    _state().delete(_GATEWAY, "webhook", webhook_id)
    return {"status": "deleted", "webhook_id": webhook_id}
