"""Approved-data-only ILPA DDQ 2.0 / PRI 2026 response drafting."""

from __future__ import annotations
import io
import json
from datetime import datetime, timezone
from typing import Literal
import yaml
from openpyxl import Workbook
from pydantic import BaseModel, Field
from impact_vision.impact.concordance import load_concordance
from impact_vision.impact.models import MetricRecord
from impact_vision.impact.portfolio_nlq import ApprovedDataPolicy
from impact_vision.impact.evidence_workflow import ExtractionReviewPolicy, ReviewQueue
from impact_vision.impact.ai_review import AIExtractionReview
from impact_vision.impact._paths import data_path


class DDQQuestion(BaseModel):
    qid: str
    framework: Literal["ilpa_ddq2", "pri_2026", "ilpa_climate_module"]
    section: str
    text: str
    answer_kind: Literal["narrative", "metric", "boolean", "attachment"]
    maps_to: list[str] = Field(default_factory=list)
    source: str = ""


def load_ddq_bank() -> list[DDQQuestion]:
    path = data_path("ddq_bank.yaml")
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw_questions = payload.get("questions") or []
    if raw_questions:
        return [DDQQuestion.model_validate(row) for row in raw_questions]
    # Legacy fixture: synthesise intents from counts (kept so older YAML still loads).
    questions = []
    concepts = payload.get("metric_concepts") or ["ghg_scope1_emissions"]
    sources = payload.get("sources") or {}
    for framework, count in (payload.get("framework_counts") or {}).items():
        for i in range(1, int(count) + 1):
            is_metric = i % 4 == 0
            questions.append(
                DDQQuestion(
                    qid=f"{framework}-{i:02d}",
                    framework=framework,
                    section="climate" if "climate" in framework else "responsible investment",
                    text=(
                        "Describe the fund's "
                        f"{'verified performance for ' + concepts[(i // 4 - 1) % len(concepts)] if is_metric else 'policy, governance and implementation evidence'}"
                        f" (intent {i})."
                    ),
                    answer_kind="metric" if is_metric else "narrative",
                    maps_to=[concepts[(i // 4 - 1) % len(concepts)]]
                    if is_metric
                    else ["fund_profile"],
                    source=sources.get(framework, ""),
                )
            )
    return questions


_DDQ_QUEUE_NAME = "ddq_drafts"


def _draft_queue() -> ReviewQueue:
    """DDQ draft review queue, persisted in the state store (W5.3)."""
    from impact_vision.impact.evidence_workflow import load_review_queue

    return load_review_queue(
        _DDQ_QUEUE_NAME,
        policy=ExtractionReviewPolicy(min_source_refs=0, auto_approve_threshold=1.0),
    )


def draft_answers(
    questions: list[DDQQuestion],
    fund_profile: dict,
    records: list[MetricRecord],
    policy: ApprovedDataPolicy,
) -> list[dict]:
    concordance = load_concordance()
    approved = [
        record
        for record in records
        if record.quality_score >= policy.minimum_quality_score
        and (record.is_verified or not policy.require_verified)
    ]
    answers = []
    queue = _draft_queue()
    for question in questions:
        citations = []
        answer = ""
        confidence = 0.0
        gap = ""
        if question.answer_kind == "metric":
            matches = [
                record
                for record in approved
                if (entry := concordance.lookup("iris", record.metric_id))
                and entry.concept_id in question.maps_to
            ]
            if matches:
                answer = "; ".join(
                    f"{r.metric_id}: {r.value} {r.unit} ({r.period})" for r in matches
                )
                citations = [ref for r in matches for ref in (r.evidence_refs or [r.source])]
                confidence = min(r.quality_score for r in matches) / 100
            else:
                gap = "No approved/verified MetricRecord maps to this question"
        else:
            answer = str(fund_profile.get(question.section, fund_profile.get("narrative", "")))
            confidence = 0.5 if answer else 0
            gap = "" if answer else "Fund profile lacks an approved narrative input"
        row = {
            "qid": question.qid,
            "question": question.text,
            "draft_answer": answer,
            "evidence_citations": citations,
            "confidence": confidence,
            "needs_human": question.answer_kind == "narrative" or not answer,
            "gap": gap,
            "review_status": "pending",
            "drafted_at": datetime.now(timezone.utc).isoformat(),
        }
        review_item = queue.add(
            AIExtractionReview(
                item_id=f"ddq:{question.qid}:{len(queue.items)}",
                extracted_text=answer or gap,
                confidence=confidence,
                rationale="Approved-data-only DDQ draft",
                source_refs=citations,
            ),
            prompt_version="ddq-responder-v1",
            model_version="deterministic",
        )
        row["review_item_id"] = review_item.review.item_id
        answers.append(row)
    from impact_vision.impact.evidence_workflow import save_review_queue

    save_review_queue(queue, _DDQ_QUEUE_NAME)
    return answers


def export_ddq(answers, format: Literal["xlsx", "docx_outline", "json"]):
    if format == "json":
        return json.dumps(answers, indent=2, default=str)
    if format == "docx_outline":
        return "\n\n".join(
            f"{row['qid']} {row['question']}\nDRAFT: {row['draft_answer'] or '[GAP]'}"
            for row in answers
        )
    wb = Workbook()
    ws = wb.active
    ws.title = "DDQ Draft"
    ws.append(["Question ID", "Question", "Draft answer", "Citations", "Review status"])
    for row in answers:
        ws.append(
            [
                row["qid"],
                row["question"],
                row["draft_answer"],
                "; ".join(row["evidence_citations"]),
                row["review_status"],
            ]
        )
    output = io.BytesIO()
    from impact_vision.impact.exports import text_only_workbook

    text_only_workbook(wb).save(output)
    return output.getvalue()


def review_status() -> dict:
    exported = _draft_queue().export()
    return {
        "total": exported.summary.total,
        "pending": exported.summary.pending,
        "items": [item.model_dump(mode="json") for item in exported.items],
    }


__all__ = ["DDQQuestion", "draft_answers", "export_ddq", "load_ddq_bank", "review_status"]
