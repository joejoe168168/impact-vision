"""Reports in the web app: analyse a deck, view it inline, share it read-only (v7 W3.2).

``POST /api/v1/chat/assess``                       run the offline pipeline on an upload
``GET  /api/v1/chat/reports``                      saved reports, newest first
``GET  /api/v1/chat/reports/{id}``                 one report's summary and files
``GET  /api/v1/chat/reports/{id}/view``            decision report HTML (audience/lang/theme)
``GET  /api/v1/chat/reports/{id}/files/{name}``    a deliverable (HTML, DOCX, XLSX, CSV, JSON)
``POST /api/v1/chat/reports/{id}/share``           signed, expiring read-only link
``GET  /api/v1/chat/portfolio/view``               portfolio home across all saved reports (W3.4)
``GET  /api/v1/chat/engagements``                  saved consultant engagements (summaries)
``GET  /api/v1/chat/engagements/view``             engagement view: deliverables, checklist, due dates
``GET  /shared/{token}``                           the shared report (no API key needed)

Share links are HMAC-signed with ``IMPACT_VISION_SHARE_HMAC_KEY`` (or
``IMPACT_VISION_HMAC_KEY``). Without one, a random per-install secret is
created next to the reports (never the public development key, which would
make links forgeable). Deleting a report revokes its links.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any

try:
    from fastapi import APIRouter, Depends, HTTPException, Request
    from fastapi.responses import FileResponse, HTMLResponse
except ImportError as _exc:  # pragma: no cover - optional
    APIRouter = None  # type: ignore[assignment]
    _FASTAPI_IMPORT_ERROR: Exception | None = _exc
else:
    _FASTAPI_IMPORT_ERROR = None

from pydantic import BaseModel, Field

from impact_vision.utils.file_lock import exclusive_file_lock
from impact_vision.utils.fs import atomic_write_text

_ID_RE = re.compile(r"^[0-9a-f]{16}$")
_AUDIENCES = ("full", "ic", "lp", "regulator", "public")
_LANGS = ("en", "zh-HK", "zh-CN")
SHARE_MAX_DAYS = 90
_SHARE_HEADERS = {
    "Cache-Control": "private, no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex, nofollow",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; img-src data: https:; "
        "script-src 'unsafe-inline'; font-src data:; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'self'"
    ),
}


# ---------------------------------------------------------------- storage


def _web_home() -> Path:
    return Path(os.environ.get("IMPACT_VISION_WEB_HOME", Path.home() / ".openharness"))


def reports_dir() -> Path:
    from impact_vision.impact.identity import tenant_home

    target = tenant_home(_web_home()) / "web-reports"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _report_path(report_id: str) -> Path:
    if not _ID_RE.fullmatch(report_id or ""):
        raise HTTPException(status_code=404, detail="Report not found")
    home = reports_dir()
    folder = home / report_id
    if not (folder / "report.json").is_file() or folder.resolve().parent != home.resolve():
        raise HTTPException(status_code=404, detail="Report not found")
    return folder


def load_report(report_id: str) -> dict[str, Any]:
    return json.loads((_report_path(report_id) / "report.json").read_text(encoding="utf-8"))


def _report_lock_path(report_id: str) -> Path:
    # Validate before creating a lock. Keep it stable across JSON replacement and
    # folder deletion; every writer rechecks existence after acquiring the lock.
    return _report_path(report_id).parent / ".locks" / f"{report_id}.lock"


def _save_record(report_id: str, record: dict[str, Any]) -> None:
    """Replace an existing record while holding the per-report lock."""
    atomic_write_text(_report_path(report_id) / "report.json", json.dumps(record, default=str))


def _delete_report(report_id: str) -> None:
    import shutil

    with exclusive_file_lock(_report_lock_path(report_id)):
        shutil.rmtree(_report_path(report_id))


def _public(record: dict[str, Any]) -> dict[str, Any]:
    """Authenticated card metadata; never used for a public or signed-link projection."""
    data = record.get("report_data") or {}
    quality = data.get("metric_import_quality") or {}
    plan = (data.get("expected_impact") or {}).get("evidence_plan") or []
    return {
        **{k: v for k, v in record.items() if k != "report_data"},
        "review_facts": {
            "source_files": len((record.get("inputs") or {}).get("stored_names") or []),
            "has_spreadsheets": bool(quality),
            "rows_withheld": quality.get("excluded_count", 0),
            "evidence_plan_actions": len(plan),
        },
    }


def list_reports(limit: int = 50) -> list[dict[str, Any]]:
    rows = []
    for meta in reports_dir().glob("*/report.json"):
        try:
            rows.append(_public(json.loads(meta.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    rows.sort(key=lambda r: r.get("created_at", 0), reverse=True)
    return rows[:limit]


def create_report(source: Path | list[Path], *, name: str = "", sector: str = "", geography: str = "",
                  stage: str = "", label: str = "") -> dict[str, Any]:
    """Run the offline pipeline on *source* (one file or several) and store the report."""
    from impact_vision.impact.pipeline import assess_files, save_bundle, write_deliverables

    sources = list(source) if isinstance(source, (list, tuple)) else [source]
    source = sources[0]
    label = label or " + ".join(s.name for s in sources)
    bundle = assess_files(sources, name=name, sector=sector, geography=geography, stage=stage,
                          source_label=label)
    report_id = secrets.token_hex(8)
    folder = reports_dir() / report_id
    # Sign-off can regenerate stored artifacts; offline checksums would go stale.
    files = write_deliverables(bundle, folder, include_manifest=False)
    assessment_id = ""
    try:
        assessment_id = save_bundle(bundle, source_label=label or source.name)
    except Exception:  # noqa: BLE001 - the report is still useful without the DB row
        pass
    record = {
        "id": report_id,
        "created_at": time.time(),
        "company": bundle.company.name,
        "source": label or source.name,
        "assessment_id": assessment_id,
        # Kept so the report can be corrected and re-run on the same files.
        "inputs": {"stored_names": [s.name for s in sources], "name": name, "sector": sector,
                   "geography": geography, "stage": stage},
        "summary": bundle.summary(),
        "files": [p.name for p in files],
        "report_data": bundle.report_data,
    }
    atomic_write_text(folder / "report.json", json.dumps(record, default=str), mode=0o600)
    return _public(record)


def _refresh_signed_deliverables(folder: Path, data: dict[str, Any]) -> None:
    """Re-stamp on-disk deliverables in *folder* after reviewer sign-off."""
    from impact_vision.impact import exports
    from impact_vision.impact.ai_provenance import ai_provenance_for_report, html_marking, machine_marking
    from impact_vision.impact.report_templates.decision_report import render_decision_report
    from impact_vision.impact.report_templates.onepager import render_ic_onepager

    marking = machine_marking(ai_provenance_for_report(data))
    head_tags = html_marking(marking)
    for item in folder.iterdir():
        if not item.is_file() or item.name == "report.json":
            continue
        try:
            if item.name.endswith("_impact_report.html"):
                item.write_text(render_decision_report(data), encoding="utf-8")
            elif item.name.endswith("_technical_report.html"):
                from impact_vision.impact.report_templates.technical_report import render_technical_report

                item.write_text(render_technical_report(data), encoding="utf-8")
            elif item.name.endswith("_ic_onepager.html"):
                item.write_text(render_ic_onepager(data), encoding="utf-8")
            elif item.name.endswith(".html"):
                html = item.read_text(encoding="utf-8")
                cleaned = re.sub(
                    r'<meta name="generator"[^>]*>\s*<meta name="iptc:digitalsourcetype"[^>]*>\s*'
                    r'<meta name="ai-disclosure"[^>]*>\s*<meta name="ai-human-review"[^>]*>\s*'
                    r'<script type="application/ld\+json" id="ai-marking">.*?</script>\s*',
                    "",
                    html,
                    count=1,
                    flags=re.S,
                )
                if "</head>" in cleaned:
                    item.write_text(cleaned.replace("</head>", head_tags + "</head>", 1), encoding="utf-8")
            elif item.name.endswith("_data.xlsx"):
                exports.write_xlsx(data, item)
            elif item.name.endswith("_data.csv"):
                item.write_text(exports.to_csv(data), encoding=exports.CSV_ENCODING)
            elif item.name.endswith("_summary.json"):
                summary_obj = json.loads(item.read_text(encoding="utf-8"))
                if isinstance(summary_obj, dict):
                    summary_obj["ai_provenance"] = ai_provenance_for_report(data).model_dump(mode="json")
                    summary_obj["ai_marking"] = marking
                    item.write_text(json.dumps(summary_obj, indent=2, default=str), encoding="utf-8")
        except Exception:  # noqa: BLE001 - best-effort Deliverable refresh
            continue


def sign_off_report(report_id: str, reviewer: str, *, note: str = "") -> dict[str, Any]:
    """Record that a named person reviewed the report and takes editorial responsibility.

    EU AI Act Art 50: AI-generated text published on matters of public interest
    needs disclosure unless a person reviewed it and holds editorial
    responsibility. The sign-off goes into the report's AI marking (visible line
    and machine-readable metadata), the company record and the audit trail,
    with a hash of the report data that was signed.
    """
    import hashlib
    from datetime import datetime, timezone

    reviewer = reviewer.strip()[:120]
    if not reviewer:
        raise ValueError("A sign-off needs the reviewer's name")
    with exclusive_file_lock(_report_lock_path(report_id)):
        record = load_report(report_id)
        data = record["report_data"]
        digest = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
        when = datetime.now(timezone.utc).isoformat(timespec="seconds")
        usage = dict(data.get("ai_usage") or {})
        usage.update(human_reviewed=True, reviewer=reviewer, reviewed_at=when)
        data["ai_usage"] = usage
        record.setdefault("sign_offs", []).append({"reviewer": reviewer, "at": when, "note": note.strip()[:2000],
                                                  "report_sha256": digest})
        _save_record(report_id, record)
        _refresh_signed_deliverables(_report_path(report_id), data)
    try:
        from impact_vision.impact.audit_trail import AuditTrail
        from impact_vision.impact.company_record import add_event
        from impact_vision.impact.state_store import get_state_store

        AuditTrail(fund_id="reports", store=get_state_store()).record_event(
            event_type="report.signed_off", actor=reviewer,
            payload={"report_id": report_id, "company": record.get("company", ""), "report_sha256": digest,
                     "note": note.strip()[:500]})
        add_event(record.get("company", ""), "comment", author=reviewer, target="report sign-off",
                  text=f"Signed off report {report_id}" + (f": {note.strip()[:500]}" if note.strip() else ""),
                  assessment_id=str(record.get("assessment_id", "")))
    except Exception:  # noqa: BLE001 - the sign-off itself is saved on the report
        pass
    return {"report_id": report_id, "reviewer": reviewer, "at": when, "report_sha256": digest}


def render_report(record: dict[str, Any], *, audience: str = "full", lang: str = "en",
                  theme: str = "") -> str:
    from impact_vision.impact.report_templates.decision_report import render_decision_report

    data = dict(record["report_data"])
    if theme in {"light", "dark"}:
        data["theme"] = theme
    return render_decision_report(data, audience=audience, lang=lang)


def keyboard_scroll(html: str) -> str:
    """Let the keyboard reach tables that scroll sideways on a phone.

    Browsers skip a scroller that already contains a link, and Safari skips all of them.
    """
    return html.replace('<div class="table-wrap">', '<div class="table-wrap" tabindex="0" role="region" '
                        'aria-label="Table; scrolls sideways on a narrow screen">')


def render_portfolio_page(*, jurisdictions: str = "auto", fund_name: str = "Portfolio",
                          theme: str = "") -> str:
    """Portfolio home (W3.4) built from every saved report plus CRM pipeline rows."""
    from impact_vision.impact.portfolio_home import build_portfolio_home, render_portfolio_home

    records, seen = [], set()
    for meta in list_reports(limit=500):  # newest first: keep the latest report per company
        key = str(meta.get("company", "")).strip().lower()
        if key in seen:
            continue
        seen.add(key)
        try:
            rec = load_report(meta["id"])
            rec.setdefault("link", f"/api/v1/chat/reports/{meta['id']}/view")
            rec.setdefault("report_id", meta["id"])
            records.append(rec)
        except (OSError, ValueError, HTTPException):
            continue
    pipeline_rows: list[dict[str, Any]] = []
    try:
        from impact_vision.impact.storage import get_assessment_store

        pipeline_rows = get_assessment_store().list_pipeline()
    except Exception:  # noqa: BLE001 - the page works without the CRM table
        pass
    if jurisdictions.strip().lower() in {"", "auto"}:
        # The fund's domicile (IMPACT_VISION_FUND_DOMICILE, e.g. "HK") plus where
        # the portfolio companies operate — not a fixed EU/US/UK list.
        from impact_vision.impact.portfolio_home import jurisdictions_for

        codes = jurisdictions_for(records, os.environ.get("IMPACT_VISION_FUND_DOMICILE", ""))[:8]
    else:
        codes = [j.strip() for j in jurisdictions.split(",") if j.strip()][:8]
    try:
        from impact_vision.impact.evidence_workflow import list_review_queues

        queues = list_review_queues()
    except Exception:  # noqa: BLE001 - the page must render even if the state store is unavailable
        queues = {}
    view = build_portfolio_home(records, fund_name=fund_name[:120] or "Portfolio",
                                jurisdictions=codes, pipeline_rows=pipeline_rows, review_queues=queues)
    return keyboard_scroll(render_portfolio_home(view, theme=theme))


def _engagement_workspace():  # noqa: ANN202
    """The persisted workspace the engagement tools write to (W5.3)."""
    from impact_vision.tools.impact.engagement_workspace_tool import _workspace

    return _workspace()


class SignOffRequest(BaseModel):
    reviewer: str = Field("", description="Who reviewed the report (ignored when signed in: your name is used)")
    note: str = Field("", description="What you checked")


class MonitoringRequest(BaseModel):
    period: str = Field(..., description="Reporting year, e.g. 2026")
    due: str = Field("", description="ISO date; default 31 March of the next year")
    contact_email: str = Field("", description="Who gets reminders at the company")


_PORTAL_HEADERS = {
    "Cache-Control": "private, no-store",
    # Not no-referrer: browsers then send "Origin: null" on the form post and
    # the cross-origin guard refuses it. same-origin still keeps the token
    # out of any other site's logs.
    "Referrer-Policy": "same-origin",
    "X-Robots-Tag": "noindex, nofollow",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": ("default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; "
                                "form-action 'self'; frame-ancestors 'none'"),
}
_PORTAL_GONE = ("<!doctype html><meta charset=utf-8><title>Link unavailable</title>"
                "<p style='font:16px system-ui;margin:3rem'>This link is invalid or has been replaced. "
                "Ask your investor for a new one.</p>")


# ---------------------------------------------------------------- share tokens


def _share_key() -> bytes:
    raw = os.environ.get("IMPACT_VISION_SHARE_HMAC_KEY") or os.environ.get("IMPACT_VISION_HMAC_KEY")
    if raw:
        return raw.encode("utf-8")
    (_web_home() / "web-reports").mkdir(parents=True, exist_ok=True)
    key_file = _web_home() / "web-reports" / ".share.key"  # one key for every tenant
    if not key_file.exists():
        try:
            fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(secrets.token_hex(32))
    return key_file.read_text(encoding="utf-8").strip().encode("utf-8")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def make_share_token(report_id: str, *, audience: str = "lp", lang: str = "en",
                     days: int = 14, now: float | None = None, jti: str = "",
                     expires: int | None = None) -> tuple[str, int]:
    """Sign a link. Given the same claims (``expires`` and ``jti``) it returns the same token."""
    exp = int(expires) if expires else int((now or time.time()) + max(1, min(days, SHARE_MAX_DAYS)) * 86400)
    from impact_vision.impact.identity import current_tenant

    claims = {"r": report_id, "a": audience, "l": lang, "e": exp, "t": current_tenant()}
    if jti:
        claims["j"] = jti
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    sig = _b64(hmac.new(_share_key(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}", exp


def read_share_token(token: str, *, now: float | None = None) -> dict[str, Any]:
    """Return the token claims; raises ValueError if forged, malformed or expired."""
    try:
        body, sig = token.split(".", 1)
        expected = _b64(hmac.new(_share_key(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            raise ValueError("bad signature")
        claims = json.loads(_unb64(body))
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid share link") from exc
    if claims.get("e", 0) < (now or time.time()):
        raise ValueError("share link expired")
    if claims.get("a") not in _AUDIENCES or claims.get("l") not in _LANGS:
        raise ValueError("invalid share link")
    return claims


# ---------------------------------------------------------------- share registry (U4)


class ShareRevoked(ValueError):
    """The link was withdrawn by the sender."""


def _audit_share(event_type: str, payload: dict[str, Any], *, actor: str) -> None:
    """Hash-chained audit event in the current tenant's trail; never blocks the request."""
    try:
        from impact_vision.impact.audit_trail import AuditTrail
        from impact_vision.impact.identity import current_tenant
        from impact_vision.impact.state_store import get_state_store

        AuditTrail(tenant_id=current_tenant(), fund_id="reports", store=get_state_store()).record_event(
            event_type=event_type, actor=actor, payload=payload)
    except Exception:  # noqa: BLE001 - the view counter on the report is still kept
        pass


def create_share(report_id: str, *, audience: str = "lp", lang: str = "en", days: int = 14,
                 now: float | None = None, reuse: bool = False) -> dict[str, Any]:
    """Issue a share link and list it on the report so it can be seen and withdrawn.

    ``reuse=True`` (the web UI) hands back the live link already issued for the
    same edition, language and validity instead of minting a new one each time
    the share box opens; a revoked or expired link is never reused.
    """
    with exclusive_file_lock(_report_lock_path(report_id)):
        record = load_report(report_id)
        moment = now or time.time()
        if reuse:
            for entry in reversed(record.get("shares", [])):
                if (entry.get("audience") == audience and entry.get("lang") == lang and entry.get("days") == days
                        and not entry.get("revoked") and entry.get("expires", 0) > moment):
                    token, exp = make_share_token(report_id, audience=audience, lang=lang, jti=entry["jti"],
                                                  expires=entry["expires"])
                    return {"path": f"/shared/{token}", "expires_at": exp, "audience": audience, "lang": lang,
                            "jti": entry["jti"], "reused": True}
        jti = secrets.token_hex(8)
        token, exp = make_share_token(report_id, audience=audience, lang=lang, days=days, now=now, jti=jti)
        entry = {"jti": jti, "audience": audience, "lang": lang, "created": int(moment), "days": days,
                 "expires": exp, "revoked": False, "views": 0, "previews": 0}
        record.setdefault("shares", []).append(entry)
        _save_record(report_id, record)
        _audit_share("report.share_created", {"report_id": report_id, "jti": jti, "audience": audience,
                                              "lang": lang, "expires": exp}, actor=_actor())
    return {"path": f"/shared/{token}", "expires_at": exp, "audience": audience, "lang": lang, "jti": jti,
            "reused": False}


def list_shares(report_id: str, *, now: float | None = None) -> list[dict[str, Any]]:
    """Every link issued for the report, newest first, each with a ``status``."""
    moment = now or time.time()
    rows = []
    for entry in load_report(report_id).get("shares", []):
        status = "revoked" if entry.get("revoked") else "expired" if entry.get("expires", 0) < moment else "live"
        rows.append({**entry, "status": status})
    rows.sort(key=lambda r: r.get("created", 0), reverse=True)
    return rows


def revoke_share(report_id: str, jti: str) -> dict[str, Any]:
    """Withdraw one link. The report and its other links are untouched."""
    with exclusive_file_lock(_report_lock_path(report_id)):
        record = load_report(report_id)
        for entry in record.get("shares", []):
            if entry.get("jti") == jti:
                if not entry.get("revoked"):
                    entry["revoked"] = True
                    entry["revoked_at"] = int(time.time())
                    _save_record(report_id, record)
                    _audit_share("report.share_revoked", {"report_id": report_id, "jti": jti}, actor=_actor())
                return dict(entry)
    raise HTTPException(status_code=404, detail="Share link not found")


def _actor() -> str:
    try:
        from impact_vision.impact.identity import current_identity

        return str(getattr(current_identity(), "sub", "") or "system")
    except Exception:  # noqa: BLE001
        return "system"


_PREVIEW_AGENTS = ("bot", "crawler", "spider", "preview", "slack", "whatsapp", "telegram", "facebookexternalhit",
                   "discord", "skype", "linkedin", "twitter", "wechat", "micromessenger", "line/", "curl", "wget")
_BROWSERS = (("edg", "edge"), ("firefox", "firefox"), ("chrome", "chrome"), ("safari", "safari"))


def user_agent_family(user_agent: str) -> tuple[str, bool]:
    """A coarse family ("chrome", "preview", "other") and whether it is a link preview.

    The full user-agent string and the IP address are never stored.
    """
    ua = (user_agent or "").lower()
    if any(mark in ua for mark in _PREVIEW_AGENTS):
        return "preview", True
    for mark, family in _BROWSERS:
        if mark in ua:
            return family, False
    return "other", False


def record_share_view(claims: dict[str, Any], record: dict[str, Any], *, user_agent: str = "") -> None:
    """Update a caller's share registry without ever writing its stale snapshot."""
    current = _open_shared_report(claims, user_agent=user_agent)
    if "shares" in current:
        record["shares"] = current["shares"]


def _open_shared_report(claims: dict[str, Any], *, user_agent: str) -> dict[str, Any]:
    """Return the exact snapshot checked for this view, or refuse a revoked link.

    Tokens issued before U4 have no ``jti``: they open until they expire and are
    audited as ``legacy``.
    """
    jti = claims.get("j") or ""
    family, preview = user_agent_family(user_agent)
    report_id = claims["r"]
    with exclusive_file_lock(_report_lock_path(report_id)):
        record = load_report(report_id)
        if jti:
            entry = next((e for e in record.get("shares", []) if e.get("jti") == jti), None)
            if entry is None or entry.get("revoked"):
                raise ShareRevoked("share link revoked")
            counter = "previews" if preview else "views"
            entry[counter] = int(entry.get(counter, 0)) + 1
            entry["last_viewed"] = int(time.time())
            _save_record(report_id, record)
        _audit_share("report.share_viewed", {"report_id": report_id, "jti": jti or "legacy",
                                             "audience": claims.get("a"), "lang": claims.get("l"),
                                             "user_agent_family": family, "preview": preview}, actor="share-link")
        return record


def share_banner(claims: dict[str, Any]) -> str:
    from datetime import datetime, timezone
    from html import escape

    from impact_vision.impact.report_templates.design.strings import translator

    day = datetime.fromtimestamp(int(claims["e"]), tz=timezone.utc).strftime("%Y-%m-%d")
    text = translator(claims.get("l") or "en")("share_notice", date=day)
    return ('<div class="share-notice" role="note" style="font:14px system-ui;padding:.5rem 1rem;'
            'background:#f3f4f6;color:#111827;border-bottom:1px solid #d1d5db;text-align:center">'
            f"{escape(text)}</div>")


def _with_banner(html: str, banner: str) -> str:
    match = re.search(r"<body[^>]*>", html)
    return html[:match.end()] + banner + html[match.end():] if match else banner + html


def share_lang(token: str, accept_language: str = "") -> str:
    """Language for a share error page: the link's own (signature not needed to pick a
    language), else the browser's Accept-Language, else English."""
    try:
        lang = json.loads(_unb64(token.split(".", 1)[0])).get("l")
        if lang in _LANGS:
            return str(lang)
    except Exception:  # noqa: BLE001 - a garbled token still gets an error page
        pass
    for part in accept_language.lower().replace(" ", "").split(","):
        tag = part.split(";")[0]
        if tag in ("zh-hk", "zh-tw", "zh-mo") or tag.startswith("zh-hant"):
            return "zh-HK"
        if tag.startswith("zh"):
            return "zh-CN"
        if tag.startswith("en"):
            return "en"
    return "en"


def share_error_page(kind: str, lang: str = "en") -> str:
    """``kind`` is ``gone`` (withdrawn, 410) or ``invalid`` (bad or expired, 404)."""
    from html import escape

    from impact_vision.impact.report_templates.design.strings import translator

    t = translator(lang)
    return (f"<!doctype html><html lang='{escape(lang)}'><meta charset=utf-8>"
            f"<title>{escape(t(f'share_{kind}_title'))}</title>"
            f"<p style='font:16px system-ui;margin:3rem'>{escape(t(f'share_{kind}'))}</p></html>")


# ---------------------------------------------------------------- routes


class AssessRequest(BaseModel):
    stored_name: str = Field("", description="File name returned by POST /api/v1/chat/uploads")
    stored_names: list[str] = Field(default_factory=list,
                                    description="Several uploads about one company, assessed together")
    name: str = ""
    sector: str = ""
    geography: str = ""
    stage: str = ""


class StageRequest(BaseModel):
    stage: str
    actor: str = ""
    rationale: str = ""


class EventRequest(BaseModel):
    kind: str = Field("comment", description="comment | approval | decline | correction")
    author: str = ""
    text: str = ""
    target: str = ""
    assessment_id: str = ""


class ShareRequest(BaseModel):
    audience: str = Field("lp", description="full | ic | lp | regulator | public")
    lang: str = "en"
    days: int = Field(14, ge=1, le=SHARE_MAX_DAYS)
    reuse: bool = Field(False, description="Return the live link already issued for this edition, "
                                           "language and validity instead of a new one")


def _check_view(audience: str, lang: str) -> tuple[str, str]:
    from impact_vision.impact.report_templates.design.strings import normalize_lang

    if audience not in _AUDIENCES:
        raise HTTPException(status_code=422, detail=f"audience must be one of {', '.join(_AUDIENCES)}")
    lang = normalize_lang(lang)
    if lang not in _LANGS:
        raise HTTPException(status_code=422, detail=f"lang must be one of {', '.join(_LANGS)}")
    return audience, lang


def build_reports_router(*, auth_dependency: Any = None) -> Any:
    from impact_vision.web.chat_api import resolve_upload, upload_label

    if _FASTAPI_IMPORT_ERROR is not None:  # pragma: no cover
        raise ImportError("FastAPI is required: pip install 'impact-vision[web]'") from _FASTAPI_IMPORT_ERROR
    router = APIRouter(prefix="/api/v1/chat")
    deps = [Depends(auth_dependency)] if auth_dependency else []

    @router.post("/assess", dependencies=deps)
    async def assess(req: AssessRequest) -> dict[str, Any]:
        names = [n for n in ([req.stored_name] + list(req.stored_names)) if n]
        if not names:
            raise HTTPException(status_code=422, detail="Pass stored_name or stored_names")
        sources = [resolve_upload(stored) for stored in dict.fromkeys(names)]
        label = " + ".join(upload_label(source) for source in sources)
        try:
            return await asyncio.to_thread(create_report, sources, name=req.name, sector=req.sector,
                                           geography=req.geography, stage=req.stage, label=label)
        except ValueError as exc:  # unsupported type, empty text
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.get("/reports", dependencies=deps)
    async def reports() -> dict[str, Any]:
        return {"reports": list_reports()}

    @router.get("/reports/{report_id}", dependencies=deps)
    async def report(report_id: str) -> dict[str, Any]:
        return _public(load_report(report_id))

    @router.delete("/reports/{report_id}", dependencies=deps)
    async def delete_report(report_id: str) -> dict[str, Any]:
        await asyncio.to_thread(_delete_report, report_id)
        return {"deleted": report_id}

    @router.get("/reports/{report_id}/view", dependencies=deps, response_class=HTMLResponse)
    async def view(report_id: str, audience: str = "full", lang: str = "en", theme: str = "") -> HTMLResponse:
        audience, lang = _check_view(audience, lang)
        return HTMLResponse(render_report(load_report(report_id), audience=audience, lang=lang, theme=theme))

    @router.get("/reports/{report_id}/export", dependencies=deps)
    async def export_report(
        report_id: str,
        format: str = "html",
        audience: str = "full",
        lang: str = "en",
        theme: str = "",
    ) -> Any:
        """Public exports are aggregate-only HTML/PDF. One-pagers require the IC edition."""
        from fastapi.responses import Response
        from impact_vision.impact.pipeline import slugify

        audience, lang = _check_view(audience, lang)
        fmt = format.strip().lower()
        if fmt == "onepager" and audience != "ic":
            raise HTTPException(status_code=422, detail="The IC one-pager requires audience=ic")
        if audience == "public" and fmt not in {"html", "pdf"}:
            raise HTTPException(status_code=422, detail="Public exports support only HTML and PDF")
        record = load_report(report_id)
        stem = "impact_report" if audience == "public" else slugify(str(record.get("company") or "report"))
        if fmt == "html":
            html = render_report(record, audience=audience, lang=lang, theme=theme)
            fname = f"{stem}_{audience}_{lang}.html"
            return Response(
                content=html,
                media_type="text/html; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{fname}"'},
            )
        if fmt == "onepager":
            from impact_vision.impact.report_templates.onepager import render_ic_onepager

            data = dict(record["report_data"])
            if theme in {"light", "dark"}:
                data["theme"] = theme
            html = render_ic_onepager(data, lang=lang)
            fname = f"{stem}_ic_onepager_{lang}.html"
            return Response(
                content=html,
                media_type="text/html; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{fname}"'},
            )
        if fmt == "pdf":
            import tempfile
            from impact_vision.impact.report_templates.pdf import PdfUnavailable, html_to_pdf

            html = render_report(record, audience=audience, lang=lang, theme="light")
            with tempfile.TemporaryDirectory() as tmp:
                out_pdf = Path(tmp) / f"{stem}_{audience}_{lang}.pdf"
                try:
                    await asyncio.to_thread(html_to_pdf, html, out_pdf)
                except PdfUnavailable as exc:
                    raise HTTPException(status_code=503, detail=str(exc)) from exc
                pdf_bytes = out_pdf.read_bytes()
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{stem}_{audience}_{lang}.pdf"'},
            )
        raise HTTPException(status_code=422, detail="format must be one of html, onepager, pdf")

    @router.get("/reports/{report_id}/files/{name}", dependencies=deps)
    async def file(report_id: str, name: str, audience: str = "") -> Any:
        """Stored deliverables are internal files, not audience-filtered exports."""
        if audience and audience.strip().casefold() not in {"full", "ic"}:
            raise HTTPException(
                status_code=422, detail="Stored files are internal. Use /export with the selected audience for HTML or PDF."
            )
        record = load_report(report_id)
        if name not in record.get("files", []):
            raise HTTPException(status_code=404, detail="File not found")
        return FileResponse(_report_path(report_id) / name, filename=name)

    @router.get("/portfolio/view", dependencies=deps, response_class=HTMLResponse)
    async def portfolio_view(jurisdictions: str = "auto", fund_name: str = "Portfolio",
                             theme: str = "") -> HTMLResponse:
        return HTMLResponse(await asyncio.to_thread(
            render_portfolio_page, jurisdictions=jurisdictions, fund_name=fund_name, theme=theme))

    # -- company record (v8 W3): pipeline → invested → exited -----------
    @router.get("/companies", dependencies=deps)
    async def companies() -> dict[str, Any]:
        from impact_vision.impact.company_record import list_companies

        return {"companies": await asyncio.to_thread(list_companies)}

    @router.get("/companies/{name}", dependencies=deps)
    async def company(name: str) -> dict[str, Any]:
        from impact_vision.impact.company_record import company_timeline

        timeline = await asyncio.to_thread(company_timeline, name)
        if not timeline["stage"] and not timeline["assessments"]:
            raise HTTPException(status_code=404, detail="No such company on record")
        return timeline

    @router.post("/companies/{name}/stage", dependencies=deps)
    async def company_stage(name: str, req: StageRequest) -> dict[str, Any]:
        from impact_vision.impact.company_record import set_stage

        try:
            return await asyncio.to_thread(set_stage, name, req.stage, actor=req.actor[:120],
                                           rationale=req.rationale[:2000])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/companies/{name}/exit", dependencies=deps)
    async def company_exit(name: str) -> dict[str, Any]:
        from impact_vision.impact.company_record import exit_assessment

        try:
            return await asyncio.to_thread(exit_assessment, name)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/reports/{report_id}/sign-off", dependencies=deps)
    async def report_sign_off(report_id: str, req: SignOffRequest) -> dict[str, Any]:
        from impact_vision.impact.identity import current_identity

        who = current_identity()
        reviewer = (who.name or who.email) if who.auth == "oidc" else req.reviewer
        try:
            return await asyncio.to_thread(sign_off_report, report_id, reviewer, note=req.note)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/companies/{name}/monitoring", dependencies=deps)
    async def company_monitoring_request(name: str, req: MonitoringRequest, request: Request) -> dict[str, Any]:
        from impact_vision.impact.annual_monitoring import create_request
        from impact_vision.impact.identity import current_identity

        try:
            made = await asyncio.to_thread(create_request, name, req.period.strip(), due=req.due.strip(),
                                           contact_email=req.contact_email[:200],
                                           created_by=current_identity().email or current_identity().sub)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        url = str(request.base_url).rstrip("/") + "/portal/" + made["token"]
        return {"company": name, "period": made["period"], "due": made["due"], "portal_url": url,
                "note": "Send this link to the company. It is shown once; only its hash is stored."}

    @router.get("/companies/{name}/monitoring", dependencies=deps)
    async def company_monitoring(name: str) -> dict[str, Any]:
        from impact_vision.impact.annual_monitoring import list_requests, variance_explanations

        rows = await asyncio.to_thread(list_requests, name)
        keep = ("period", "due", "status", "contact_email", "created_at", "submitted_at", "reminders")
        return {"requests": [{k: r.get(k) for k in keep} for r in rows],
                "variance": await asyncio.to_thread(variance_explanations, name)}

    @router.get("/portfolio/lp-report", dependencies=deps, response_class=HTMLResponse)
    async def lp_report(fund_name: str = "Portfolio", theme: str = "", edition: str = "internal",
                        lang: str = "en", investor_share: bool = False) -> HTMLResponse:
        from impact_vision.impact.company_record import EDITIONS, lp_report_view, render_lp_report

        if edition not in EDITIONS:
            raise HTTPException(status_code=400, detail=f"edition must be one of {', '.join(EDITIONS)}")
        view = await asyncio.to_thread(lp_report_view, fund_name[:120] or "Portfolio", edition=edition, lang=lang,
                                       show_investor_share=investor_share)
        return HTMLResponse(keyboard_scroll(render_lp_report(view, theme=theme)))

    @router.post("/companies/{name}/events", dependencies=deps)
    async def company_event(name: str, req: EventRequest) -> dict[str, Any]:
        from impact_vision.impact.company_record import add_event

        try:
            return await asyncio.to_thread(add_event, name, req.kind, author=req.author[:120],
                                           text=req.text[:5000], target=req.target[:200],
                                           assessment_id=req.assessment_id[:40])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/engagements", dependencies=deps)
    async def engagements_list() -> dict[str, Any]:
        ws = _engagement_workspace()
        return {"engagements": [ws.summarize(e.engagement_id).model_dump(mode="json")
                                for e in ws.list_engagements()]}

    @router.get("/engagements/view", dependencies=deps, response_class=HTMLResponse)
    async def engagements_view(theme: str = "") -> HTMLResponse:
        from impact_vision.impact.engagement_home import build_engagement_home, render_engagement_home

        view = build_engagement_home(_engagement_workspace().list_engagements())
        return HTMLResponse(keyboard_scroll(render_engagement_home(view, theme=theme)))

    @router.post("/reports/{report_id}/share", dependencies=deps)
    async def share(report_id: str, req: ShareRequest) -> dict[str, Any]:
        audience, lang = _check_view(req.audience, req.lang)
        return await asyncio.to_thread(create_share, report_id, audience=audience, lang=lang, days=req.days,
                                       reuse=req.reuse)

    @router.get("/reports/{report_id}/shares", dependencies=deps)
    async def shares(report_id: str) -> dict[str, Any]:
        return {"shares": await asyncio.to_thread(list_shares, report_id)}

    @router.delete("/reports/{report_id}/shares/{jti}", dependencies=deps)
    async def share_revoke(report_id: str, jti: str) -> dict[str, Any]:
        return {"revoked": await asyncio.to_thread(revoke_share, report_id, jti)}

    return router


def build_shared_router() -> Any:
    router = APIRouter()

    @router.get("/portal/{token}", response_class=HTMLResponse, include_in_schema=False)
    async def portal_form(token: str) -> HTMLResponse:
        from impact_vision.impact.annual_monitoring import render_portal, resolve_token

        found = await asyncio.to_thread(resolve_token, token)
        if not found:
            return HTMLResponse(_PORTAL_GONE, status_code=404, headers=_PORTAL_HEADERS)
        return HTMLResponse(render_portal(found[1]), headers=_PORTAL_HEADERS)

    @router.post("/portal/{token}", response_class=HTMLResponse, include_in_schema=False)
    async def portal_submit(token: str, request: Request) -> HTMLResponse:
        from urllib.parse import parse_qs

        from impact_vision.impact.annual_monitoring import render_portal, resolve_token, submit_response

        found = await asyncio.to_thread(resolve_token, token)
        if not found:
            return HTMLResponse(_PORTAL_GONE, status_code=404, headers=_PORTAL_HEADERS)
        raw = (await request.body())[:64_000].decode("utf-8", "replace")
        if request.headers.get("content-type", "").startswith("application/json"):
            values = {k: str(v) for k, v in (json.loads(raw or "{}") or {}).items()}
        else:
            values = {k: v[0] for k, v in parse_qs(raw).items()}
        try:
            await asyncio.to_thread(submit_response, token, values)
        except (ValueError, PermissionError) as exc:
            return HTMLResponse(render_portal(found[1], values=values, error=str(exc)), status_code=400,
                                headers=_PORTAL_HEADERS)
        return HTMLResponse(render_portal(found[1], done=True), headers=_PORTAL_HEADERS)

    @router.get("/shared/{token}", response_class=HTMLResponse, include_in_schema=False)
    async def shared(token: str, request: Request) -> HTMLResponse:
        from impact_vision.impact.identity import DEFAULT_TENANT, Identity, acting_as

        try:
            claims = read_share_token(token)
            # The link carries its tenant; read the report as a viewer of that tenant only.
            viewer = Identity(sub="share-link", tenant_id=claims.get("t") or DEFAULT_TENANT,
                              roles=("viewer",), auth="share")
            with acting_as(viewer):
                record = await asyncio.to_thread(
                    _open_shared_report, claims, user_agent=request.headers.get("user-agent", "")
                )
        except ShareRevoked:
            lang = share_lang(token, request.headers.get("accept-language", ""))
            return HTMLResponse(share_error_page("gone", lang), status_code=410, headers=_SHARE_HEADERS)
        except (ValueError, HTTPException, PermissionError):
            lang = share_lang(token, request.headers.get("accept-language", ""))
            return HTMLResponse(share_error_page("invalid", lang), status_code=404, headers=_SHARE_HEADERS)
        with acting_as(viewer):
            html = render_report(record, audience=claims["a"], lang=claims["l"])
        return HTMLResponse(_with_banner(html, share_banner(claims)), headers=_SHARE_HEADERS)

    return router


__all__ = [
    "build_reports_router",
    "build_shared_router",
    "share_error_page",
    "share_lang",
    "create_report",
    "list_reports",
    "load_report",
    "create_share",
    "list_shares",
    "revoke_share",
    "record_share_view",
    "make_share_token",
    "read_share_token",
    "render_report",
    "sign_off_report",
    "reports_dir",
]
