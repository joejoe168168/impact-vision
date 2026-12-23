"""Session, download and engine-snapshot ids stay inside the caller's tenant."""
from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from impact_vision.api_gateway.oidc import sign
from impact_vision.impact.identity import Identity, acting_as
from impact_vision.web import chat_session
from impact_vision.web.chat_session import ChatSession, ChatSessionManager, session_file, valid_session_id

ANA = Identity(sub="ana", tenant_id="fund-a", roles=("analyst",), auth="oidc")
BO = Identity(sub="bo", tenant_id="fund-b", roles=("analyst",), auth="oidc")
BO_ADMIN = Identity(sub="boss", tenant_id="fund-b", roles=("tenant_admin",), auth="oidc")
SECRET = "fund-a bids 12m"


@pytest.fixture
def home(monkeypatch, tmp_path):
    for name in ("IMPACT_VISION_API_KEY", "IMPACT_VISION_UPLOAD_DIR", "IMPACT_VISION_DOWNLOAD_ROOTS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("IMPACT_VISION_WEB_HOME", str(tmp_path / "web"))
    monkeypatch.setenv("OPENHARNESS_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("OPENHARNESS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("IMPACT_VISION_OIDC_ISSUER", "https://idp.example.org")
    monkeypatch.setenv("IMPACT_VISION_SESSION_SECRET", "test-secret")
    (tmp_path / "ws").mkdir()
    monkeypatch.chdir(tmp_path / "ws")

    async def no_runtime(self):
        return None

    monkeypatch.setattr(ChatSession, "ensure_started", no_runtime)
    chat_session.reset_session_manager()
    yield tmp_path / "web"
    chat_session.reset_session_manager()


def _client(who: Identity) -> TestClient:
    from impact_vision.web.app import app

    cookie = sign({"sub": who.sub, "t": who.tenant_id, "r": list(who.roles), "e": "", "n": who.sub,
                   "exp": int(time.time()) + 600})
    return TestClient(app, base_url="http://127.0.0.1:8788", headers={"cookie": f"iv_session={cookie}"})


def _stored(who: Identity, **changes) -> str:
    """Write a transcript for *who* and forget the in-memory copy."""
    with acting_as(who):
        session = ChatSession(title="Deal A")
        session.transcript.append({"role": "user", "text": SECRET, "ts": 1})
        session.persist()
        path = session_file(session.session_id)
        record = json.loads(path.read_text(encoding="utf-8"))
        for key, value in changes.items():
            record.pop(key) if value is None else record.__setitem__(key, value)
        path.write_text(json.dumps(record), encoding="utf-8")
    return session.session_id


def _resume(client: TestClient, raw_query: str) -> dict:
    with client.websocket_connect(f"/ws/chat?session={raw_query}") as ws:
        return ws.receive_json()


@pytest.mark.parametrize("who", [BO, BO_ADMIN])
def test_socket_does_not_open_a_path_as_a_session(home, who):
    sid = _stored(ANA)
    target = f"../../fund-a/web-chat/{sid}"
    absolute = str(home / "tenants" / "fund-a" / "web-chat" / sid)
    for query in (target, quote(target, safe=""), quote(quote(target, safe=""), safe=""),
                  quote(target.replace("/", "\\"), safe=""), quote(absolute, safe=""), quote(f"{sid}\x00", safe=""), sid):
        snap = _resume(_client(who), query)
        assert SECRET not in json.dumps(snap) and snap["session_id"] != sid
        assert snap["transcript"] == []


def test_rest_routes_refuse_paths_as_ids(home):
    sid = _stored(ANA)
    client = _client(BO_ADMIN)
    original = session_file(sid, "fund-a").read_text(encoding="utf-8")
    encoded = quote(f"../../fund-a/web-chat/{sid}", safe="")
    for ident in (encoded, sid):
        assert client.get(f"/api/v1/chat/sessions/{ident}").status_code in (404, 405)
        assert client.delete(f"/api/v1/chat/sessions/{ident}").status_code in (404, 405)
        assert client.patch(f"/api/v1/chat/sessions/{ident}", json={"title": "x"}).status_code in (404, 405)
        assert client.get(f"/api/v1/chat/artifacts?session_id={ident}").status_code == 404
    assert session_file(sid, "fund-a").read_text(encoding="utf-8") == original


async def test_manager_layers_refuse_paths(home):
    sid = _stored(ANA)
    manager = ChatSessionManager()
    with acting_as(BO):
        ident = f"../../fund-a/web-chat/{sid}"
        assert manager.get(ident) is None and manager._load_from_disk(ident) is None
        assert not await manager.delete(ident) and not manager.rename(ident, "x")
        with pytest.raises(ValueError):
            ChatSession(session_id=ident)
        session = ChatSession()
        session.session_id = ident  # even if set later, nothing is written or removed
        with pytest.raises(ValueError):
            session.persist()
        with pytest.raises(ValueError):
            session.delete_stored()
    assert session_file(sid, "fund-a").exists()


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b", "a\\b", "C:x", "a.json", "a\n", "%2e%2e", "-a", "a" * 65, None, 7])
def test_session_id_shape(bad):
    assert not valid_session_id(bad)


def test_record_of_another_tenant_is_refused_even_in_the_right_folder(home):
    sid = _stored(BO, tenant_id="fund-a")
    assert _resume(_client(BO), sid)["session_id"] != sid
    assert all(s["session_id"] != sid for s in _client(BO).get("/api/v1/chat/sessions").json()["sessions"])
    with acting_as(BO), pytest.raises(PermissionError):
        ChatSession.from_stored({"session_id": "abc", "tenant_id": "fund-a"})


def test_linked_file_outside_the_folder_is_refused(home):
    sid = _stored(ANA)
    with acting_as(BO):
        link = chat_session.web_chat_dir() / f"{sid}.json"
        try:
            link.symlink_to(session_file(sid, "fund-a"))
        except OSError:
            pytest.skip("symlinks unavailable")
        with pytest.raises(PermissionError):
            session_file(sid)
        assert ChatSessionManager().get(sid) is None


def test_record_id_must_match_its_file(home):
    sid = _stored(BO, session_id="../../../elsewhere")
    assert _resume(_client(BO), sid)["session_id"] != sid


def test_legacy_record_belongs_to_its_folder(home):
    sid = _stored(BO, tenant_id=None)
    snap = _resume(_client(BO), sid)
    assert snap["session_id"] == sid and snap["transcript"][0]["text"] == SECRET
    with acting_as(BO):
        assert chat_session.get_session_manager().get(sid).tenant_id == "fund-b"
    assert _resume(_client(ANA), sid)["transcript"] == []


def test_owner_can_resume_after_a_restart(home):
    sid = _stored(ANA)
    snap = _resume(_client(ANA), sid)
    assert snap["session_id"] == sid and snap["title"] == "Deal A" and snap["transcript"][0]["text"] == SECRET
    assert _client(ANA).delete(f"/api/v1/chat/sessions/{sid}").status_code == 200
    assert not session_file(sid, "fund-a").exists()


def test_downloads_exclude_other_tenants_storage(home, monkeypatch, tmp_path):
    from impact_vision.web.chat_api import uploads_dir

    monkeypatch.chdir(tmp_path)  # the web storage folder sits inside the workspace
    with acting_as(ANA):
        deck = uploads_dir() / "deck.md"
        deck.write_text(SECRET, encoding="utf-8")
    transcript = session_file(_stored(ANA), "fund-a")
    default = Identity(sub="cy", roles=("analyst",), auth="oidc")

    def status(who: Identity, path: Path) -> int:
        return _client(who).get("/api/v1/chat/artifacts/download", params={"path": str(path)}).status_code

    assert status(ANA, deck) == 200
    for who in (BO, BO_ADMIN, default):
        assert status(who, deck) == 403 and status(who, transcript) == 403
    report = tmp_path / "report.md"
    report.write_text("ok", encoding="utf-8")
    assert status(BO, report) == 200


def test_engine_snapshots_are_per_person(home):
    from impact_vision.services.session_backend import DEFAULT_SESSION_BACKEND
    from impact_vision.web.chat_session import _session_backend

    cwd = Path.cwd()
    ana = _session_backend("fund-a", "ana")
    folder = ana.get_session_dir(cwd)
    record = json.dumps({"session_id": "s1", "messages": [], "summary": SECRET})
    (folder / "session-s1.json").write_text(record, encoding="utf-8")
    assert ana.load_by_id(cwd, "s1") and ana.list_snapshots(cwd)
    for tenant, owner in (("fund-b", "ana"), ("fund-a", "cy"), ("default", "ana")):
        other = _session_backend(tenant, owner)
        assert other.load_by_id(cwd, "s1") is None and not other.list_snapshots(cwd)
    assert ana.load_by_id(cwd, "x/../session-s1") is None
    assert _session_backend("default", "local") is DEFAULT_SESSION_BACKEND


def test_lp_report_route_passes_the_edition(home):
    client = _client(ANA)
    assert "External edition" in client.get("/api/v1/chat/portfolio/lp-report?edition=external").text
    assert "Internal edition" in client.get("/api/v1/chat/portfolio/lp-report").text
    assert client.get("/api/v1/chat/portfolio/lp-report?edition=draft").status_code == 400
