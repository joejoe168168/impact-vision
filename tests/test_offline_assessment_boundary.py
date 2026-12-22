"""Deck screening never opts into remote extraction on the caller's behalf."""

import json
from io import BytesIO
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from impact_vision.impact.pipeline import assess_document, assess_files
from impact_vision.impact.sdk import ImpactVision

CLAIM = "We have connected 42,000 households."
DECK = f"SunPath Energy Ltd sells solar home systems in Kenya. {CLAIM}"


@pytest.fixture
def transport(monkeypatch):
    # Undo the global test guard: exercise the actual SDK auto-selection path.
    monkeypatch.delenv("IMPACT_VISION_EXTRACTOR", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-test-key")
    content = json.dumps({"claims": [{"text": CLAIM, "category": "output"}]})
    response = json.dumps({"choices": [{"message": {"content": content}}]}).encode()
    mock = Mock(side_effect=lambda *args, **kwargs: BytesIO(response))
    monkeypatch.setattr("urllib.request.urlopen", mock)
    return mock


def test_cli_assess_stays_local_with_ambient_key(tmp_path, transport):
    from impact_vision.cli import app

    deck = tmp_path / "deck.md"
    deck.write_text(DECK, encoding="utf-8")
    result = CliRunner().invoke(app, ["assess", str(deck), "-o", str(tmp_path), "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["claims"] > 0
    transport.assert_not_called()


def test_web_assess_stays_local_with_llm_env(tmp_path, monkeypatch, transport):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.web.app import app

    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("IMPACT_VISION_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("IMPACT_VISION_EXTRACTOR", "llm")
    client = TestClient(app, base_url="http://127.0.0.1:8787")
    upload = client.post("/api/v1/chat/uploads", files={"files": ("deck.md", DECK, "text/markdown")})
    assert upload.status_code == 200, upload.text
    stored = upload.json()["files"][0]["stored_name"]
    result = client.post("/api/v1/chat/assess", json={"stored_name": stored})
    assert result.status_code == 200, result.text
    assert result.json()["summary"]["claims"] > 0
    transport.assert_not_called()


def test_multifile_pipeline_requires_per_call_opt_in(tmp_path, monkeypatch, transport):
    files = [tmp_path / "deck.md", tmp_path / "memo.txt"]
    files[0].write_text(DECK, encoding="utf-8")
    files[1].write_text("We avoided 20,000 tCO2e in 2024.", encoding="utf-8")
    monkeypatch.setenv("IMPACT_VISION_EXTRACTOR", "llm")
    local = assess_files(files)
    assert {c.extracted_by for c in local.assessment.impact_claims} == {"regex"}
    with pytest.raises(ValueError, match="extractor_id"):
        assess_document(DECK, extractor_id="auto")
    transport.assert_not_called()

    remote = assess_files(files, extractor_id="llm")
    transport.assert_called_once()
    request = transport.call_args.args[0]
    assert request.full_url == "https://api.openai.com/v1/chat/completions"
    assert CLAIM in json.loads(request.data)["messages"][1]["content"]
    assert {c.extracted_by for c in remote.assessment.impact_claims} == {"llm"}


def test_explicit_llm_without_key_falls_back_locally(monkeypatch, transport):
    monkeypatch.delenv("OPENAI_API_KEY")
    bundle = assess_document(DECK, extractor_id="llm")
    claims = bundle.assessment.impact_claims
    assert claims and all(c.extracted_by.startswith("llm-fallback") for c in claims)
    transport.assert_not_called()


def test_lower_level_sdk_keeps_auto_selection(transport):
    assert ImpactVision().extract_claims(DECK)[0].raw_extractor_id == "llm"
    transport.assert_called_once()
