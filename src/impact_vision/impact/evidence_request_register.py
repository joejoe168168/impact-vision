"""Internal, offline handoff for unanswered DD questions and evidence-plan actions.

The register is a fresh template, never a record of receipt, approval or sign-off.
Edit a separate copy: regenerating the bundle replaces the template. No import,
message delivery or persisted workflow state is implied by the tracking columns.
"""

from __future__ import annotations

import csv
import hashlib
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

from impact_vision.impact.exports import CSV_ENCODING
from impact_vision.impact.report_templates.dd_report_html import (
    _category_label,
    _evidence_asks_for,
    _question_sort_key,
)
from impact_vision.impact.report_templates.localize_html import localize_text
from impact_vision.impact.report_templates.review_design import review_label

if TYPE_CHECKING:
    from impact_vision.impact.pipeline import AssessmentBundle

# Consistent field names for spreadsheet filters across localized editions.
REGISTER_COLUMNS = (
    "Request ID", "Question ID", "Origin", "Topic", "Priority", "Request",
    "Suggested evidence", "Follow-up", "Rationale", "Status", "Owner",
    "Due date", "Response", "Source reference", "Company", "Use",
)

_IMPORT_CONFLICTS = {"mixed_periods", "unit_conflict", "value_conflict"}
_IMPORT_REQUEST = {
    "en": ("Reconcile {metric} across the source files before using it.",
           "An agreed source record with the reporting period, unit, value and reconciliation note.",
           "Comparable inputs were not established. Review Spreadsheet checks in the technical report."),
    "zh-HK": ("使用 {metric} 前，請核對各來源檔案。",
              "載明報告期間、單位、數值及差異說明的統一來源紀錄。",
              "未能確定可比較的輸入。請查閱技術報告的試算表檢查。"),
    "zh-CN": ("使用 {metric} 前，请核对各来源文件。",
              "注明报告期间、单位、数值及差异说明的统一来源记录。",
              "未能确定可比较的输入。请查阅技术报告的电子表格检查。"),
}


def _cell(text: str) -> str:
    """Emit single-line text, never a spreadsheet expression, including after whitespace."""
    value = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in text)
    # Use NFKC for detection only. Keep full-width characters in the source text.
    for ch in unicodedata.normalize("NFKC", value):
        if ch.isspace() or unicodedata.category(ch) == "Cf":
            continue
        return "'" + value if ch in "=+-@" else value
    return value


def _fingerprint(kind: str, text: str) -> str:
    """Use the source, not translated wording, rank or run time, for a repeatable reference."""
    return hashlib.sha256(f"{kind}\0{text}".encode()).hexdigest()[:16].upper()


def _requests(bundle: AssessmentBundle, lang: str) -> Iterator[dict[str, str]]:
    block = bundle.report_data.get("expected_impact") or {}
    for rank, item in enumerate(block.get("evidence_plan") or [], 1):
        action = str(item.get("action") or "")
        if not action.strip():
            continue
        kind = str(item.get("kind") or "evidence_plan")
        yield {
            "Request ID": "PLAN-" + _fingerprint(kind, action),
            "Origin": "Evidence plan",
            "Topic": kind.replace("_", " ").capitalize(),
            # The model ranks plan actions but does not assign a DD severity.
            "Priority": f"Plan {rank}",
            "Request": localize_text(action, lang),
            "Rationale": localize_text(str(item.get("why") or ""), lang),
        }

    quality = bundle.report_data.get("metric_import_quality") or {}
    disputed = {
        str(w.get("metric_id", ""))
        for w in quality.get("warnings") or []
        if w.get("excluded") and w.get("code") in _IMPORT_CONFLICTS
    }
    request, evidence, reason = _IMPORT_REQUEST.get(lang, _IMPORT_REQUEST["en"])
    for metric in sorted(disputed):
        if re.fullmatch(r"[A-Z]{2}[0-9]{4}", metric):
            yield {
                "Request ID": f"KPI-{metric}",
                "Origin": "Spreadsheet checks",
                "Topic": metric,
                "Priority": "Review",
                "Request": request.format(metric=metric),
                "Suggested evidence": evidence,
                "Rationale": reason,
            }

    for question in sorted(bundle.dd.unanswered, key=_question_sort_key):
        if question.ask != "company" or not question.question.strip():
            continue
        qid = question.id
        ref = (f"DD-{qid}" if re.fullmatch(r"[A-Za-z0-9_.-]+", qid)
               else "DD~" + _fingerprint(question.category, question.question))
        asks = _evidence_asks_for(question) or [review_label("response", lang)]
        yield {
            "Request ID": ref,
            "Question ID": qid,
            "Origin": "DD checklist",
            "Topic": localize_text(_category_label(question.category), lang),
            "Priority": question.priority.capitalize(),
            "Request": localize_text(question.question, lang),
            "Suggested evidence": "; ".join(localize_text(ask, lang) for ask in asks),
            "Follow-up": localize_text(question.follow_up or "", lang),
            "Rationale": review_label("missing", lang),
        }


def write_evidence_request_register(bundle: AssessmentBundle, path: Path, *, lang: str = "en") -> Path:
    """Write the internal register. Keep all tracking fields blank except opening status."""
    data = bundle.report_data
    audience = str(data.get("audience", "full")).strip().casefold()
    edition = str(data.get("report_type") or "").strip().casefold()
    if audience not in {"ic", "full"} or "public" in edition or edition in {"lp", "lp_ready", "regulator"}:
        raise ValueError("The evidence request register is for internal full/IC bundles only.")

    counts: Counter[str] = Counter()
    with path.open("w", encoding=CSV_ENCODING, newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=REGISTER_COLUMNS, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for row in _requests(bundle, lang):
            # Keep distinct rows even for repeating plan actions or custom duplicate checklist IDs.
            key = row["Request ID"]
            counts[key] += 1
            if counts[key] > 1:
                row["Request ID"] = f"{key}:{counts[key]}"
            row.update(Status="Open", Company=bundle.company.name, Use="Internal only · automated draft")
            writer.writerow({key: _cell(value) for key, value in row.items()})
    return path
