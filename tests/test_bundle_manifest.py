"""Synthetic offline contracts for unsigned internal bundles."""
from __future__ import annotations

import hashlib
import json

import pytest
from typer.testing import CliRunner

from impact_vision.cli import app
from impact_vision.impact.bundle_manifest import BundleError, verify_bundle, write_bundle_manifest
from impact_vision.impact.pipeline import assess_document, write_deliverables

runner = CliRunner()


@pytest.fixture
def sample(tmp_path):
    report = tmp_path / "report.html"
    report.write_bytes(b"sample")
    index = tmp_path / "example_manifest.json"
    write_bundle_manifest(index, [report], audience="ic")
    return index, report


def test_assess_and_verify_with_cli(tmp_path):
    source = tmp_path / "private-input.md"
    source.write_text("We reached 123 households.", encoding="utf-8")
    folder = tmp_path / "nested" / "output"
    folder.mkdir(parents=True)
    (folder / "unrelated.csv").write_bytes(b"unrelated")
    result = runner.invoke(app, [
        "assess", str(source), "--name", "綠源農業", "--json", "--audience", "ic", "-o", str(folder),
    ])
    assert result.exit_code == 0, result.output
    files = json.loads(result.output)["files"]
    manifest = folder / "綠源農業_manifest.json"
    assert files[-1] == manifest.name
    raw = manifest.read_text(encoding="utf-8")
    assert str(tmp_path) not in raw and source.name not in raw and "123 households" not in raw
    data = json.loads(raw)
    assert data["audience"] == "ic" and data["schema_version"] == 1
    assert data["impact_vision_version"]
    assert [row["name"] for row in data["files"]] == sorted(files[:-1])
    for row in data["files"]:
        content = (folder / row["name"]).read_bytes()
        assert row["size_bytes"] == len(content)
        assert row["sha256"] == hashlib.sha256(content).hexdigest()
    assert not any(row["name"] == "unrelated.csv" for row in data["files"])
    check = runner.invoke(app, ["verify-bundle", str(manifest), "--json"])
    assert check.exit_code == 0, check.output
    result_json = json.loads(check.output)
    assert result_json["ok"] and result_json["checked_files"] == len(files) - 1
    assert "does not authenticate" in result_json["notice"]


def test_deterministic_manifest_and_mutations(sample):
    index, report = sample
    other = index.parent / "extra.csv"
    other.write_bytes(b"example")
    write_bundle_manifest(index, [other, report], audience="full")
    original = index.read_bytes()
    write_bundle_manifest(index, [report, other], audience="full")
    assert original == index.read_bytes()
    ok = runner.invoke(app, ["verify-bundle", str(index)])
    assert ok.exit_code == 0 and "does not authenticate" in ok.output
    report.write_bytes(b"edited")  # same size
    changed = runner.invoke(app, ["verify-bundle", str(index)])
    assert changed.exit_code == 1 and "Modified file: report.html" in changed.output
    report.unlink()
    missing = runner.invoke(app, ["verify-bundle", str(index), "--json"])
    assert missing.exit_code == 1
    result = json.loads(missing.output)
    assert not result["ok"] and "Missing file: report.html" in result["error"]


@pytest.mark.parametrize("name", [
    "../outside.html", "sub/report.html", r"sub\report.html", "/report.html", r"C:\report.html",
    "C:report.html", "foo:bar", "NUL.txt", ".", "..", "", "report.html.", "\x00", "report\n.html",
    "EXAMPLE_MANIFEST.JSON", None,
])
def test_rejects_unsafe_artifact_before_lookup(sample, name):
    index, _ = sample
    data = json.loads(index.read_bytes())
    data["files"][0]["name"] = name
    index.write_text(json.dumps(data), encoding="utf-8")
    result = runner.invoke(app, ["verify-bundle", str(index), "--json"])
    assert result.exit_code == 1
    assert not json.loads(result.output)["ok"]
    assert "Missing file" not in result.output


def test_manifest_rejects_repeated_names_and_invalid_data(sample):
    index, report = sample
    data = json.loads(index.read_bytes())
    row = data["files"][0]
    for invalid in (
        [], [row, row], [row, dict(row, name="REPORT.html")], [dict(row, sha256="")],
        [dict(row, size_bytes=True)], [dict(row, size_bytes=-1)], [None],
    ):
        index.write_text(json.dumps(dict(data, files=invalid)), encoding="utf-8")
        with pytest.raises(BundleError):
            verify_bundle(index)
    for raw in (b"bad", b"[]", b'{"files":[],"files":[]}', b" " * (1024 * 1024 + 1)):
        index.write_bytes(raw)
        with pytest.raises(BundleError):
            verify_bundle(index)
    with pytest.raises(BundleError, match="Duplicate"):
        write_bundle_manifest(index, [report, report], audience="full")
    with pytest.raises(BundleError, match="internal"):
        write_bundle_manifest(index, [report], audience="lp")
    with pytest.raises(BundleError, match="same folder"):
        write_bundle_manifest(index, [index.parent.parent / "outside.html"], audience="full")


def test_no_symlinks_for_checks_or_output_destinations(sample):
    index, report = sample
    other = report.with_name("other.html")
    report.rename(other)
    try:
        report.symlink_to(other)
    except OSError:
        pytest.skip("Symlinks not available")
    with pytest.raises(BundleError, match="regular file"):
        verify_bundle(index)
    alt = index.with_name("copy.json")
    alt.symlink_to(index)
    with pytest.raises(BundleError, match="regular file"):
        verify_bundle(alt)
    bundle = assess_document("Sample company.", name="Solar")
    (index.parent / "solar_summary.json").symlink_to(other)
    with pytest.raises(BundleError, match="Unsafe output"):
        write_deliverables(bundle, index.parent)
    assert other.read_bytes() == b"sample" and not bundle.files
    assert not (index.parent / "solar_impact_report.html").exists()
    # The unrelated internal destinations don't affect the selected external edition.
    bundle.report_data["audience"] = "lp"
    assert len(write_deliverables(bundle, index.parent)) == 1


def test_invalid_custom_basename_does_not_start_writing(tmp_path):
    bundle = assess_document("Sample company.", name="Solar")
    for bad in ("..", "../test", r"sub\folder", str(tmp_path / "absolute")):
        with pytest.raises(BundleError):
            write_deliverables(bundle, tmp_path, basename=bad)
    assert not list(tmp_path.iterdir())
