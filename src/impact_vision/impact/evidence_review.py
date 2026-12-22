"""Offline DD workpaper, deliberately separate from investee metric ingestion.

The original assessment is always read-only. A reviewer can accept a *note*,
never verify evidence, edit a metric or approve a deal here. Hashes bind copies
to a snapshot and reply set; they do not authenticate submitters or reviewers.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple, Sequence

from impact_vision.impact.bundle_manifest import BundleError, _regular, _unique_fields, verified_snapshot
from impact_vision.impact.evidence_request_register import REGISTER_COLUMNS, _cell
from impact_vision.impact.exports import CSV_ENCODING
from impact_vision.impact.report_templates.decision_report import _env
from impact_vision.utils.fs import atomic_write_text

_BOUND = ("Review schema", "Snapshot SHA256", "Register SHA256")
_EDITABLE = ("Owner", "Due date", "Response", "Source reference")
_DECISIONS = ("Status", "Selected reply", "Reviewer", "Review rationale")
_REVIEW = ("Request ID", "Company", "Priority", "Request", *_BOUND, "Replies SHA256", "Conflict", *_DECISIONS)
_TODO = ("Request ID", "Priority", "Status", "Next action", "Request", "Owner", "Due date", "Company", *_BOUND)
_MAX_BYTES = 8 * 1024 * 1024
_LABELS = {
    "title": ("Evidence review", "佐證審閱", "佐证审阅"),
    "private": ("Internal DD / technical annex", "盡職審查及技術附件 · 只供內部審閱", "尽职调查及技术附件 · 仅供内部审阅"),
    "limits": (
        "Internal notes only. Accepting a note does not verify its source, resolve a KPI discrepancy, "
        "change the assessment or approve a deal. References are not opened. Checksums do not prove authorship.",
        "僅作內部記錄。接納備註不代表核實來源、消除指標差異、更改評估或批准投資。未開啟所列來源。校驗碼不能證明作者身分。",
        "仅作内部记录。采纳备注不代表核实来源、消除指标差异、更改评估或批准投资。未打开所列来源。校验码不能证明作者身份。"),
    "total": ("Requests", "要求總數", "请求总数"),
    "outstanding": ("Outstanding", "待處理", "待处理"),
    "open": ("Open", "待回覆", "待回复"),
    "needs-review": ("Needs review", "待審閱", "待审阅"),
    "accepted-note": ("Accepted as note", "已接納為備註", "已采纳为备注"),
    "rejected": ("Rejected", "不接納", "已拒绝"),
    "conflicts": ("Differing answers", "回覆不一致", "回复不一致"),
    "reviewer": ("Reviewer", "審閱人", "审阅人"),
    "due": ("Due", "到期日", "截止日期"),
    "owner": ("Owner", "負責人", "负责人"),
    "reference": ("Source reference", "來源參照", "来源参考"),
    "selected": ("Selected note", "已選備註", "已选备注"),
    "request": ("Request a response with a source reference.", "索取回覆和來源參照。", "索取回复和来源参考。"),
    "source": ("Ask for the supporting record and page or section.", "索取佐證紀錄及頁碼或章節。", "索取佐证记录及页码或章节。"),
    "reconcile": ("Compare the different replies against the source records.", "對照來源紀錄核對不同回覆。", "对照来源记录核对不同回复。"),
    "revise": ("Request a revision addressing the reviewer’s rationale.", "要求按審閱意見修訂。", "要求按审阅意见修订。"),
    "review": ("Check the source and record a review decision.", "核對來源並記錄審閱結論。", "核对来源并记录审阅结论。"),
    "how": ("How to continue", "下一步", "下一步"),
    "workflow": (
        "In a copy of response_template.csv, fill only Owner, Due date (YYYY-MM-DD), Response and Source reference. "
        "Run evidence-review again with the original manifest and all completed copies. In review.csv set Status to "
        "accepted-note or rejected, enter Reviewer and Review rationale, and select R1, R2, etc. in Selected reply "
        "when accepting one of several replies. Re-run with the same replies, --decisions and a new --out folder.",
        "在 response_template.csv 副本中只填寫 Owner、Due date（YYYY-MM-DD）、Response 和 Source reference。用原始清單和所有回覆副本重新執行 evidence-review。在 review.csv 設定 Status 為 accepted-note 或 rejected，填寫 Reviewer 和 Review rationale。如從多則回覆接納其中一則，在 Selected reply 填寫 R1、R2 等。沿用相同回覆，以 --decisions 和新的 --out 資料夾再次執行。",
        "在 response_template.csv 副本中只填写 Owner、Due date（YYYY-MM-DD）、Response 和 Source reference。用原始清单和所有回复副本重新执行 evidence-review。在 review.csv 设置 Status 为 accepted-note 或 rejected，填写 Reviewer 和 Review rationale。如从多条回复采纳其中一条，在 Selected reply 填写 R1、R2 等。沿用相同回复，以 --decisions 和新的 --out 文件夹再次执行。"),
}
_REFERENCE = re.compile(r"(?:KPI-[A-Z]{2}[0-9]{4}|PLAN-[0-9A-F]{16}|DD-[\w.-]+|DD~[0-9A-F]{16})(?::[0-9]+)?")


class _Reply(NamedTuple):
    owner: str
    due: str
    answer: str
    source: str


def _read(path: Path, digest: str = "") -> bytes:
    with _regular(path) as stream:
        raw: bytes = stream.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        raise BundleError("Review input exceeds 8 MiB.")
    if digest and hashlib.sha256(raw).hexdigest() != digest:
        raise BundleError("Source changed during review. Verify the original snapshot.")
    return raw


def _records(raw: bytes, columns: tuple[str, ...]) -> dict[str, dict[str, str]]:
    result: dict[str, dict[str, str]] = {}
    try:
        reader = csv.reader(io.StringIO(raw.decode(CSV_ENCODING), newline=""), strict=True)
        if next(reader, None) != list(columns):
            raise BundleError("Unexpected CSV columns. Use the unmodified template header.")
        for line, fields in enumerate(reader, 2):
            if len(fields) != len(columns) or any("\x00" in s or len(s) > 16000 for s in fields):
                raise BundleError(f"Malformed or oversized CSV row {line}.")
            key = fields[0]
            if not _REFERENCE.fullmatch(key) or key in result:
                raise BundleError(f"Missing, unsupported or duplicate request ID at row {line}.")
            if len(result) >= 5000:
                raise BundleError("Review input exceeds 5,000 requests.")
            result[key] = dict(zip(columns, fields, strict=True))
    except (UnicodeError, csv.Error) as exc:
        raise BundleError("Expected a valid UTF-8 CSV file.") from exc
    return result


def _original(manifest: Path) -> tuple[str, dict[str, str], dict[str, dict[str, str]]]:
    data, snapshot = verified_snapshot(manifest)
    files = {item["name"]: item["sha256"] for item in data["files"]}
    stem = manifest.name.removesuffix("_manifest.json")
    register, summary = f"{stem}_evidence_requests.csv", f"{stem}_summary.json"
    if (stem == manifest.name or register not in files or summary not in files
            or sum(name.endswith("_evidence_requests.csv") for name in files) != 1):
        raise BundleError("Expected one original internal evidence register and matching case summary.")
    try:
        info = json.loads(_read(manifest.with_name(summary), files[summary]).decode("utf-8"),
                          object_pairs_hook=_unique_fields)
    except (ValueError, RecursionError) as exc:
        raise BundleError("Invalid original case summary.") from exc
    if (not isinstance(info, dict) or not isinstance(info.get("company"), str) or not info["company"].strip()
            or not isinstance(info.get("files"), list) or register not in info["files"]
            or manifest.name not in info["files"]):
        raise BundleError("The summary does not identify this case and register.")
    company = _cell(info["company"])
    binding = dict(zip(_BOUND, ("IV-EVIDENCE/1", snapshot, files[register]), strict=True))
    rows = _records(_read(manifest.with_name(register), files[register]), REGISTER_COLUMNS)
    for row in rows.values():
        if (row["Company"] != company or row["Use"] != "Internal only · automated draft"
                or row["Status"] != "Open" or not row["Request"].strip() or any(row[f] for f in _EDITABLE)):
            raise BundleError("The original register must be a blank internal template for this case.")
        row.update(binding)
    return company, binding, rows


def _match(rows: dict[str, dict[str, str]], expected: dict[str, dict[str, str]],
           editable: tuple[str, ...]) -> None:
    if rows.keys() != expected.keys():
        raise BundleError("Unknown or missing request IDs. Keep every row of this snapshot's template.")
    for key, row in rows.items():
        if any(value != expected[key][field] for field, value in row.items() if field not in editable):
            raise BundleError(f"Changed request or stale case, snapshot or replies for {key}. Regenerate the copy.")


def _collect(paths: Sequence[Path], requests: dict[str, dict[str, str]]) -> dict[str, list[_Reply]]:
    if len(paths) > 10:
        raise BundleError("Review at most 10 response copies together.")
    replies: dict[str, set[_Reply]] = {key: set() for key in requests}
    seen: set[str] = set()
    for path in paths:
        raw = _read(path)
        digest = hashlib.sha256(raw).hexdigest()
        if digest in seen:
            raise BundleError("Duplicate response copy.")
        seen.add(digest)
        records = _records(raw, (*REGISTER_COLUMNS, *_BOUND))
        _match(records, requests, _EDITABLE)
        for key, row in records.items():
            reply = _Reply(*(row[field].strip() for field in _EDITABLE))
            if reply.due:
                try:
                    if date.fromisoformat(reply.due).isoformat() != reply.due:
                        raise ValueError
                except ValueError as exc:
                    raise BundleError(f"Use YYYY-MM-DD for the due date on {key}.") from exc
            if any(reply):
                replies[key].add(reply)
    # R1, R2, ... cannot silently switch owners if the CLI input order changes.
    return {key: sorted(items) for key, items in replies.items()}


def _review_row(request: dict[str, str], replies: list[_Reply]) -> dict[str, str]:
    answers = {r.answer for r in replies if r.answer}
    fingerprint = hashlib.sha256(json.dumps(replies, ensure_ascii=False).encode()).hexdigest()
    return {**request, "Replies SHA256": fingerprint, "Conflict": "yes" if len(answers) > 1 else "no",
            "Status": "needs-review" if answers else "open", "Reviewer": "", "Review rationale": "",
            "Selected reply": ""}


def _apply(row: dict[str, str], decision: dict[str, str], replies: list[_Reply]) -> None:
    key = row["Request ID"]
    status, selected, reviewer, why = (decision[k].strip() for k in _DECISIONS)
    if status == row["Status"] and not any((selected, reviewer, why)):
        return
    if row["Status"] == "open" or status not in ("accepted-note", "rejected") or not reviewer or not why:
        raise BundleError(f"{key}: only answered requests can be reviewed; supply a reviewer and rationale.")
    if status == "accepted-note":
        if not selected and len(replies) == 1:
            selected = "R1"
        choices = {f"R{i}": reply for i, reply in enumerate(replies, 1)}
        choice = choices.get(selected)
        if not choice or not choice.answer or not choice.source:
            raise BundleError(f"{key}: select one reply (R1, R2, etc.) with both an answer and source reference.")
    elif selected:
        raise BundleError(f"{key}: leave Selected reply empty when rejecting the response set.")
    row.update({"Status": status, "Selected reply": selected, "Reviewer": reviewer, "Review rationale": why})


def _action(row: dict[str, str], replies: list[_Reply]) -> str:
    if row["Status"] == "open":
        return "request"
    if row["Status"] == "rejected":
        return "revise"
    if row["Conflict"] == "yes":
        return "reconcile"
    if not any(r.source and r.answer for r in replies):
        return "source"
    return "review"


def _write(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow(fields)
    for row in rows:
        writer.writerow([_cell(row[k]) for k in fields])
    atomic_write_text(path, buf.getvalue(), encoding=CSV_ENCODING, mode=0o600)


def review_evidence(manifest: Path, replies: Sequence[Path], *, out: Path,
                    decisions: Path | None = None, lang: str = "en") -> dict[str, Any]:
    """Prepare or review internal response copies, writing only to a new private directory."""
    if lang not in {"en", "zh-HK", "zh-CN"}:
        raise BundleError("Expected language en, zh-HK or zh-CN.")
    if out.exists() or out.is_symlink():
        raise BundleError("Choose a new directory. Existing files will not be replaced.")
    company, binding, originals = _original(manifest)
    responses = _collect(replies, originals)
    rows = {key: _review_row(request, responses[key]) for key, request in originals.items()}
    if decisions is not None:
        edits = _records(_read(decisions), _REVIEW)
        _match(edits, rows, _DECISIONS)
        for key, edit in edits.items():
            _apply(rows[key], edit, responses[key])

    labels = {k: values[("en", "zh-HK", "zh-CN").index(lang)] for k, values in _LABELS.items()}
    counts = Counter(row["Status"] for row in rows.values())
    todo = []
    for key, row in rows.items():
        if row["Status"] == "accepted-note":
            continue
        items = responses[key]
        todo.append({**row, "Next action": labels[_action(row, items)],
                     "Owner": "; ".join(dict.fromkeys(r.owner for r in items if r.owner)),
                     "Due date": "; ".join(sorted({r.due for r in items if r.due}))})
    totals = {"total": len(rows), "outstanding": len(todo), "open": counts["open"],
              "needs_review": counts["needs-review"], "accepted_note": counts["accepted-note"],
              "rejected": counts["rejected"], "conflicts": sum(r["Conflict"] == "yes" for r in rows.values()),
              "snapshot_sha256": binding["Snapshot SHA256"], "register_sha256": binding["Register SHA256"]}
    html = _env().get_template("evidence_review.html.j2").render(
        lang=lang, l=labels, company=company, counts=totals, rows=rows, responses=responses,
        actions={r["Request ID"]: r["Next action"] for r in todo},
    )
    out.mkdir(parents=True, mode=0o700)
    _write(out / "response_template.csv", (*REGISTER_COLUMNS, *_BOUND), list(originals.values()))
    _write(out / "review.csv", _REVIEW, list(rows.values()))
    _write(out / "outstanding.csv", _TODO, todo)
    atomic_write_text(out / "evidence_review.html", html, mode=0o600)
    return totals
