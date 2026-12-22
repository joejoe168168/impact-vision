"""Offline, snapshot-bound due diligence notes. No ledger or score side effects."""
from __future__ import annotations

import csv
import hashlib
import json
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact.bundle_manifest import BundleError, verify_bundle, write_bundle_manifest
from impact_vision.impact.evidence_review import review_evidence
from impact_vision.impact.pipeline import assess_document, write_deliverables


def _read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def _source(path: Path, name="Example"):
    bundle = assess_document("We trained 123 households.", name=name, audience="ic")
    bundle.report_data["metric_import_quality"] = {
        "warnings": [{"code": "value_conflict", "metric_id": "OI2496", "excluded": True}]}
    files = write_deliverables(bundle, path, include_docx=False)
    return next(p for p in files if p.name.endswith("_manifest.json"))


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    return _source(tmp_path_factory.mktemp("source"))


@pytest.fixture
def template(tmp_path, original):
    review_evidence(original, [], out=tmp_path / "first")
    return _read(tmp_path / "first/response_template.csv")


def _answer(rows, value, owner="Team A", source="Register p. 4"):
    kpi = next(r for r in rows if r["Request ID"] == "KPI-OI2496")
    kpi.update({"Response": value, "Owner": owner, "Source reference": source, "Due date": "2026-03-31"})


def test_cli_round_trip_compares_submissions_and_preserves_original(original, template, tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail("Unexpected network call")

    monkeypatch.setattr(socket, "create_connection", no_network)
    before = {p.name: p.read_bytes() for p in original.parent.iterdir()}
    assert all(any(r["Request ID"].startswith(prefix) for r in template) for prefix in ("PLAN-", "DD-", "KPI-"))
    assert template[0]["Snapshot SHA256"] == hashlib.sha256(before[original.name]).hexdigest()
    _answer(template, "940 MWh <private-note>", owner="Team A", source="https://example.invalid/register")
    a = _write(tmp_path / "a.csv", template)
    _answer(template, "980 MWh", owner="Team B")
    b = _write(tmp_path / "b.csv", list(reversed(template)))
    out = tmp_path / "next"
    runner = CliRunner()
    result = runner.invoke(app, ["evidence-review", str(original), str(a), str(b), "-o", str(out), "--json"])
    assert result.exit_code == 0, result.output
    counts = json.loads(result.output)
    assert counts["conflicts"] == counts["needs_review"] == 1
    assert counts["total"] == counts["outstanding"] == len(template)
    assert "MWh" not in result.output and "Team A" not in result.output
    rows = _read(out / "review.csv")
    kpi = next(r for r in rows if r["Request ID"] == "KPI-OI2496")
    assert kpi["Status"] == "needs-review" and kpi["Conflict"] == "yes"
    html = (out / "evidence_review.html").read_text(encoding="utf-8")
    assert "940 MWh &lt;private-note&gt;" in html and "980 MWh" in html
    assert "href=" not in html and "default-src 'none'" in html
    kpi.update({"Status": "accepted-note", "Reviewer": "Reviewer 1", "Review rationale": "Use as note only"})
    choice = _write(tmp_path / "decision.csv", rows)
    with pytest.raises(BundleError, match="select one"):
        review_evidence(original, [a, b], decisions=choice, out=tmp_path / "blocked")
    kpi["Selected reply"] = "R2"
    choice = _write(choice, rows)
    last = tmp_path / "last"
    result = runner.invoke(app, ["evidence-review", str(original), str(b), str(a), "--decisions", str(choice),
                                 "--lang", "zh-HK", "--json", "--out", str(last)])
    assert result.exit_code == 0, result.output
    counts = json.loads(result.output)
    assert counts["accepted_note"] == counts["conflicts"] == 1
    assert counts["outstanding"] == len(template) - 1
    assert not any(r["Request ID"] == "KPI-OI2496" for r in _read(last / "outstanding.csv"))
    html = (last / "evidence_review.html").read_text(encoding="utf-8")
    assert "R2 · 已選備註" in html and "Reviewer 1" in html
    assert before == {p.name: p.read_bytes() for p in original.parent.iterdir()}
    assert verify_bundle(original) == len(before) - 1
    # Same case and ID but different evidence set cannot inherit a review.
    with pytest.raises(BundleError, match="stale"):
        review_evidence(original, [a], decisions=choice, out=tmp_path / "stale")


@pytest.mark.parametrize(("field", "value"), [
    ("Request ID", "KPI-PI9999"), ("Request", "unrelated"), ("Topic", "changed"), ("Company", "different"),
    ("Status", "accepted-note"), ("Due date", "2025-02-30"), ("Review schema", "IV-EVIDENCE/2"),
    ("Register SHA256", "a" * 64), ("Snapshot SHA256", "b" * 64),
])
def test_bad_copies_fail_before_writes(original, template, tmp_path, field, value):
    template[0][field] = value
    bad = _write(tmp_path / "wrong.csv", template)
    out = tmp_path / "unused"
    with pytest.raises(BundleError):
        review_evidence(original, [bad], out=out)
    assert not out.exists()


def test_reject_partial_duplicate_malformed_or_unbound_input(original, template, tmp_path):
    for rows in (template[:-1], template + [template[0]]):
        with pytest.raises(BundleError):
            review_evidence(original, [_write(tmp_path / "copy.csv", rows)], out=tmp_path / "unused")
    source_csv = next(original.parent.glob("*_evidence_requests.csv"))
    with pytest.raises(BundleError, match="header"):
        review_evidence(original, [source_csv], out=tmp_path / "unused")
    path = _write(tmp_path / "copy.csv", template)
    with pytest.raises(BundleError, match="Duplicate"):
        review_evidence(original, [path, path], out=tmp_path / "unused")
    path.write_bytes(b"\xff\xff")
    result = CliRunner().invoke(app, ["evidence-review", str(original), str(path), "-o", str(tmp_path / "new"), "--json"])
    assert result.exit_code == 1 and not json.loads(result.output)["ok"]
    assert not (tmp_path / "new").exists()


def test_same_company_new_snapshot_or_cross_case_and_modified_bundle_are_refused(original, template, tmp_path):
    answer = _write(tmp_path / "copy.csv", template)
    other = _source(tmp_path / "other", "Other case")
    with pytest.raises(BundleError, match="stale"):
        review_evidence(other, [answer], out=tmp_path / "unused")
    index = _source(tmp_path / "same")
    note = index.parent / "extra.txt"
    note.write_text("Updated version", encoding="utf-8")
    write_bundle_manifest(index, [p for p in index.parent.iterdir() if p != index], audience="ic")
    with pytest.raises(BundleError, match="stale"):
        review_evidence(index, [answer], out=tmp_path / "unused")
    note.write_text("Changed after snapshot", encoding="utf-8")
    with pytest.raises(BundleError, match="Modified"):
        review_evidence(index, [], out=tmp_path / "unused")
    with pytest.raises(BundleError, match="new directory"):
        review_evidence(original, [], out=original.parent)


def test_missing_source_can_be_rejected_but_never_accepted_and_csv_is_inert(original, template, tmp_path):
    _answer(template, "=SUM(1,2)", owner="  +Team", source="")
    response = _write(tmp_path / "answer.csv", template)
    review_evidence(original, [response], out=tmp_path / "second", lang="zh-CN")
    rows = _read(tmp_path / "second/review.csv")
    kpi = next(r for r in rows if r["Request ID"] == "KPI-OI2496")
    for changes in ({"Status": "rejected"}, {"Status": "accepted-note", "Reviewer": "Reviewer", "Review rationale": "Test"},
                    {"Status": "approved"}):
        kpi.update(changes)
        with pytest.raises(BundleError):
            review_evidence(original, [response], out=tmp_path / "unused", decisions=_write(tmp_path / "d.csv", rows))
    kpi.update({"Status": "rejected", "Reviewer": "@Reviewer", "Review rationale": "=SUM(1,2)"})
    stats = review_evidence(original, [response], out=tmp_path / "result", decisions=_write(tmp_path / "d.csv", rows))
    assert stats["rejected"] == 1 and stats["outstanding"] == len(rows)
    decision = next(r for r in _read(tmp_path / "result/review.csv") if r["Request ID"] == "KPI-OI2496")
    assert decision["Reviewer"] == "'@Reviewer" and decision["Review rationale"] == "'=SUM(1,2)"
    action = next(r for r in _read(tmp_path / "result/outstanding.csv") if r["Request ID"] == "KPI-OI2496")
    assert action["Owner"] == "'+Team" and "revision" in action["Next action"]


@pytest.mark.parametrize("audience", ["lp", "regulator", "public"])
def test_external_editions_cannot_generate_or_consume_reviews(original, tmp_path, audience):
    index = json.loads(original.read_text(encoding="utf-8"))
    path = tmp_path / original.name
    path.write_text(json.dumps({**index, "audience": audience}), encoding="utf-8")
    with pytest.raises(BundleError):
        review_evidence(path, [], out=tmp_path / "unused")
    bundle = assess_document("An offline example.", name="Example", audience=audience)
    files = write_deliverables(bundle, tmp_path / "external", include_docx=False)
    assert len(files) == 1 and files[0].name.endswith("_impact_report.html")
