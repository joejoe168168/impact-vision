"""Engagement view (W3.2 deferral, unblocked by W5.3 persistence)."""

from __future__ import annotations

import re
from datetime import date

import pytest

TODAY = date(2026, 10, 6)


def _workspace(store=None):
    from impact_vision.impact.engagements.workspace import EngagementWorkspace

    ws = EngagementWorkspace(store=store)
    eng = ws.create_engagement(name="Fund I DD", client_name="Acme Capital", bundle_id="dd_light",
                               autopopulate=False)
    ws.transition_engagement(eng.engagement_id, "active", actor="cl")
    ws.add_deliverable(eng.engagement_id, name="IC memo", owner="cl", due_date="2026-10-01")
    ws.add_deliverable(eng.engagement_id, name="LP report", owner="cl", due_date="2026-10-15")
    ws.create_engagement(name="Old project", client_name="Beta", autopopulate=False)
    return ws, eng


def test_view_counts_overdue_and_soon_items() -> None:
    from impact_vision.impact.engagement_home import build_engagement_home, render_engagement_home

    ws, eng = _workspace()
    view = build_engagement_home(ws.list_engagements(), today=TODAY)
    kpis = {k["label"]: k["value"] for k in view["kpis"]}
    assert kpis["Active engagements"] == "2" and kpis["Overdue"] == "1" and kpis["Due in 14 days"] == "1"
    card = next(c for c in view["engagements"] if c["id"] == eng.engagement_id)
    assert [i["title"] for i in card["upcoming"]] == ["IC memo", "LP report"]
    assert card["upcoming"][0]["status"] == "overdue"
    html = render_engagement_home(view)
    assert "Fund I DD" in html and "5d late" in html and "in 9d" in html
    for head in re.findall(r"<thead>(.*?)</thead>", html, re.S):
        assert all('scope="col"' in th for th in re.findall(r"<th[^>]*>", head))
    assert "No engagements yet" in render_engagement_home(build_engagement_home([], today=TODAY))


def test_web_engagement_routes_read_the_persisted_workspace(monkeypatch) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.impact.state_store import MemoryStateStore
    from impact_vision.web.app import app

    store = MemoryStateStore()
    ws, _ = _workspace(store)
    monkeypatch.setattr("impact_vision.impact.state_store._STORE", store)
    client = TestClient(app)
    listed = client.get("/api/v1/chat/engagements").json()["engagements"]
    assert {e["name"] for e in listed} == {"Fund I DD", "Old project"}  # restored from the store
    page = client.get("/api/v1/chat/engagements/view")
    assert page.status_code == 200 and "Acme Capital" in page.text


def test_engagement_web_views_follow_the_active_tenant(monkeypatch) -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from impact_vision.impact.engagements import EngagementWorkspace
    from impact_vision.impact.identity import Identity, acting_as
    from impact_vision.impact.state_store import MemoryStateStore
    from impact_vision.web.app import app

    store = MemoryStateStore()
    monkeypatch.setattr("impact_vision.impact.state_store._STORE", store)
    clients = {"fund-a": "Alpha Capital", "fund-b": "Beta Ventures"}
    for tenant, name in clients.items():
        ws = EngagementWorkspace(tenant_id=tenant, store=store)
        ws.create_engagement(name="DD", client_name=name)

    client = TestClient(app)
    for tenant in ("fund-a", "fund-b", "fund-a"):
        with acting_as(Identity(sub="analyst", tenant_id=tenant)):
            listed = client.get("/api/v1/chat/engagements").json()["engagements"]
            assert [item["client_name"] for item in listed] == [clients[tenant]]
            page = client.get("/api/v1/chat/engagements/view")
            assert page.status_code == 200
            for key, name in clients.items():
                assert (name in page.text) == (key == tenant)


async def test_engagement_tool_isolates_changes_and_reopens_sqlite(monkeypatch, tmp_path) -> None:
    from contextlib import closing

    from impact_vision.impact.identity import Identity, acting_as
    from impact_vision.impact.state_store import MemoryStateStore, SQLiteStateStore
    from impact_vision.tools.base import ToolExecutionContext
    from impact_vision.tools.impact.engagement_workspace_tool import EngagementWorkspaceTool

    tool = EngagementWorkspaceTool()
    ctx = ToolExecutionContext(cwd=tmp_path)

    async def run(action, **fields):
        return await tool.execute(tool.input_model(action=action, **fields), ctx)

    db = tmp_path / "state.db"
    a = Identity(sub="analyst", tenant_id="fund-a")
    b = Identity(sub="analyst", tenant_id="fund-b")
    with closing(SQLiteStateStore(db)) as store:
        monkeypatch.setattr("impact_vision.impact.state_store._STORE", store)
        with acting_as(a):
            created = await run("create_engagement", name="A", client_name="Alpha")
            engagement_id = created.metadata["engagement"]["engagement_id"]
        with acting_as(b):
            assert not (await run("list_engagements")).metadata["engagements"]
            assert (await run("get_engagement", engagement_id=engagement_id)).is_error
            assert (await run("add_note", engagement_id=engagement_id, text="Wrong fund")).is_error
            other = await run("create_engagement", name="B", client_name="Beta")
            assert other.metadata["engagement"]["tenant_id"] == b.tenant_id
        with acting_as(a):
            saved = await run("add_note", engagement_id=engagement_id, text="Reviewed")
            assert not saved.is_error
        assert not (await run("list_engagements")).metadata["engagements"]  # local workspace

    with closing(SQLiteStateStore(db)) as reopened:
        monkeypatch.setattr("impact_vision.impact.state_store._STORE", reopened)
        with acting_as(a):
            state = (await run("export_state")).metadata
            assert state["tenant_id"] == a.tenant_id
            (engagement,) = state["engagements"]
            assert engagement["tenant_id"] == a.tenant_id
            assert [note["text"] for note in engagement["notes"]] == ["Reviewed"]
        with acting_as(b):
            rows = (await run("list_engagements")).metadata["engagements"]
            assert [item["name"] for item in rows] == ["B"]

    monkeypatch.setattr("impact_vision.impact.state_store._STORE", MemoryStateStore())
    with acting_as(a):
        assert not (await run("list_engagements")).metadata["engagements"]
