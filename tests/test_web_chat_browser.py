"""Offline chat UI regressions. Requires the pdf extra and a local Chromium installation."""

import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from impact_vision.web.chat_ui import render_chat_html


@pytest.fixture(scope="module")
def browser():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        executable = os.getenv("IMPACT_VISION_CHROMIUM") or pw.chromium.executable_path
        if not Path(executable).is_file():
            pytest.skip("Install Chromium or set IMPACT_VISION_CHROMIUM")
        instance = pw.chromium.launch(executable_path=executable)
        yield instance
        instance.close()


@pytest.fixture
def chat(browser):
    page = browser.new_page()
    page.set_default_timeout(3500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda route: route.abort())
    page.route("http://iv.test/", lambda r: r.fulfill(content_type="text/html", body=render_chat_html()))
    # Control the order of responses without a live service, token, or real share link.
    page.add_init_script("""
        window.WebSocket = class {
          constructor() {
            const data = JSON.stringify({type:'snapshot',session_id:'test',transcript:[]});
            queueMicrotask(() => this.onmessage({data}));
          }
          close() {}
        };
        window.pending = [];
        window.fetch = (url, opts = {}) => {
          if (url.endsWith('/bootstrap')) return Promise.resolve(Response.json({version:'test'}));
          if (url.endsWith('/reports')) return Promise.resolve(Response.json({reports:[
            {id:'a', company:'Company A'}, {id:'b', company:'Company B'}]}));
          return new Promise(resolve => pending.push({url, opts, resolve}));
        };
        window.respond = (n, data, status = 200) => {
          const body = typeof data === 'string' ? data : JSON.stringify(data);
          pending[n].resolve(new Response(body, {status}));
        };
    """)
    yield page
    page.close()
    assert not errors


@pytest.mark.parametrize("width", [390, 768, 900, 901, 1024, 1440])
def test_chat_grid_and_drawers(chat, width):
    chat.set_viewport_size({"width": width, "height": 900})
    chat.goto("http://iv.test/")
    main = chat.locator(".main")
    panel = chat.locator("#togglePanel")
    rail = chat.locator("#toggleRail")

    def check(expected_width):
        assert main.bounding_box()["width"] == expected_width
        assert chat.locator(".composer").bounding_box()["width"] > 200
        assert panel.bounding_box()["x"] + panel.bounding_box()["width"] <= width

    if width <= 900:
        check(width)
        rail.click()
        assert chat.locator("#closeRail").is_visible()
        chat.keyboard.press("Escape")
        assert chat.locator("#toggleRail:focus").count() == 1
        panel.click()
        check(width)
        chat.locator("#closePanel").click()
        assert chat.locator("#togglePanel:focus").count() == 1
        check(width)
    else:
        check(width - 264)
        rail.click()
        check(width)
        panel.click()
        check(width - 320)
        rail.click()
        check(width - 320 - 264)
        rail.click()
        check(width - 320)


def _open_first_report(chat):
    chat.goto("http://iv.test/")
    chat.locator("#togglePanel").click()
    chat.locator(".rep").first.click()


def _take(chat, path, method="GET"):
    """Reserve one matching mocked request, without resolving it until the test is ready."""
    return chat.wait_for_function("""([path, method]) => {
        const index = pending.findIndex(r => !r.taken && r.url.split('?')[0].endsWith(path)
            && (r.opts.method || 'GET') === method);
        if (index < 0) return false;
        const r = pending[index]; r.taken = true;
        return {index, url:r.url, body:typeof r.opts.body === 'string' ? r.opts.body : ''};
    }""", arg=[path, method]).json_value()


def _reply(chat, request, data, status=200):
    chat.evaluate("args => respond(...args)", [request["index"], data, status])


def _share_posts(chat):
    return chat.evaluate("pending.filter(r => r.url.endsWith('/share')).length")


def _preview(chat, company="a", edition="full", lang="en"):
    request = _take(chat, f"/reports/{company}/view")
    query = parse_qs(urlsplit(request["url"]).query)
    assert query["audience"] == [edition] and query["lang"] == [lang]
    _reply(chat, request, f"<p>{company} {edition} {lang}</p>")
    chat.wait_for_function("!document.querySelector('#vPrint').disabled")
    assert chat.frame_locator("#viewerFrame").locator("p").inner_text() == f"{company} {edition} {lang}"


def _viewer_control(chat, selector):
    control = chat.locator(selector)
    if not control.is_visible():
        chat.locator("#vMore > summary").click()
    return control


def _card(chat, *, has_files=True):
    chat.goto("http://iv.test/")
    with chat.expect_file_chooser() as picker:
        chat.locator(".card.primary").click()
    picker.value.set_files({"name": "test.md", "mimeType": "text/markdown", "buffer": b"# Example"})
    _reply(chat, _take(chat, "/uploads", "POST"), {"files": [{"stored_name": "test.md"}]})
    files = ["example_impact_report.html"]
    if has_files:
        files += ["example_technical_report.html", "example_evidence_requests.csv", "example_data.xlsx"]
    _reply(chat, _take(chat, "/assess", "POST"), {
        "id": "a", "company": "Example", "source": "test.md + register.xlsx",
        "summary": {"company": "Example", "gate": "EVIDENCE PLAN REQUIRED"},
        "review_facts": {"source_files": 2, "has_spreadsheets": has_files,
                         "rows_withheld": 2, "evidence_plan_actions": 3},
        "files": files,
    })
    card = chat.locator(".rcard")
    card.get_by_role("button", name="View report").wait_for()
    return card


@pytest.mark.parametrize(("width", "height"), [(360, 800), (390, 844), (768, 1024), (1440, 900)])
def test_evidence_card_groups_files_and_opens_internal_checks(chat, width, height):
    chat.set_viewport_size({"width": width, "height": height})
    card = _card(chat)
    review = card.get_by_role("button", name="Review evidence")
    register = card.get_by_role("button", name="Download evidence requests")
    assert "2 spreadsheet rows withheld" in card.inner_text()
    assert card.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    if width <= 390:
        assert all(b.bounding_box()["height"] >= 44 for b in (review, register))
    groups = card.locator("details.rdeliverables")
    assert groups.count() == 2 and card.locator(".dl:visible").count() == 0
    for group in groups.all():
        head = group.locator("summary")
        assert "internal" in head.inner_text().lower()
        head.click()
        assert group.locator(".dl:visible").count() == 2
        assert group.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
        head.click()

    review.click()
    tech = _take(chat, "/reports/a/files/example_technical_report.html")
    # The actual standalone technical report does not permit an inline jump script.
    _reply(chat, tech, """<!doctype html>
        <meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
        <div style="height:2000px"></div>
        <section id="spreadsheet-checks" style="height:1200px">Withheld rows</section>""")
    chat.wait_for_function("!document.querySelector('#vPrint').disabled")
    checks = chat.frame_locator("#viewerFrame").locator("#spreadsheet-checks")
    assert checks.evaluate("el => el.getBoundingClientRect().top") < 2
    assert checks.evaluate("el => el.getBoundingClientRect().bottom") > 0
    assert chat.locator("#vShare").is_hidden() and chat.locator("#vAudience").is_hidden()
    assert chat.locator("#app").evaluate("el => el.inert")
    chat.locator("#vClose").click()
    assert review.evaluate("el => document.activeElement === el")
    with chat.expect_download() as download:
        register.click()
        _reply(chat, _take(chat, "/reports/a/files/example_evidence_requests.csv"), "Request ID\nKPI-OI2496")
    assert download.value.suggested_filename == "example_evidence_requests.csv"
    assert "KPI-OI2496" in download.value.path().read_text()
    card.get_by_role("button", name="View report").click()
    _preview(chat)
    chat.locator("#vMore > summary").click()
    menu = chat.locator("#vMore .vmore-items").bounding_box()
    assert 0 <= menu["x"] and menu["x"] + menu["width"] <= width + 1
    assert 0 <= menu["y"] and menu["y"] + menu["height"] <= height + 1
    assert not _share_posts(chat)


def test_card_does_not_offer_missing_files(chat):
    card = _card(chat, has_files=False)
    assert card.locator("[data-act=evidence]").is_hidden()
    assert card.locator("[data-act=requests]").is_hidden()
    assert card.locator(".rdeliverables").count() == 1
    assert "rows withheld" not in card.inner_text()


def test_preview_ignores_stale_navigation_and_disables_actions(chat):
    _open_first_report(chat)
    stale = _take(chat, "/reports/a/view")
    _viewer_control(chat, "#vLang").select_option("zh-HK")
    assert chat.locator("#vPrint").is_disabled()
    assert chat.locator("#vSign").is_disabled()
    _preview(chat, lang="zh-HK")
    _reply(chat, stale, "<p>Stale</p>")
    assert chat.frame_locator("#viewerFrame").locator("p").inner_text() == "a full zh-HK"
    chat.locator("#vAudience").select_option("public")
    _reply(chat, _take(chat, "/reports/a/view"), "unavailable", 503)
    chat.wait_for_function("document.querySelector('#viewerFrame').srcdoc.includes('Could not load')")
    for action in ("#vPrint", "#vSign", "#vDownload", "#shareCreate"):
        assert chat.locator(action).is_disabled()
    assert not _share_posts(chat)


def _assert_no_link(chat):
    assert chat.locator("#shareUrl").input_value() == ""
    assert chat.locator("#shareCopy").is_disabled()


def _live(key):
    return {"jti": key, "status": "live", "audience": "public", "lang": "en"}


def _link(key):
    return {"path": f"/shared/{key}", "jti": key, "expires_at": 2000000000}


@pytest.mark.parametrize("edition", ["public", "lp", "regulator"])
def test_create_link_requires_matching_loaded_edition_and_language(chat, edition):
    """The user's click, not the preview, is the side effect. No real link is created."""
    _card(chat).locator("[data-act=share]").click()
    create = chat.locator("#shareCreate")
    assert chat.locator("#shareAudience").count() == 0
    assert chat.locator("#vAudience").input_value() == "public"
    assert create.is_visible() and create.is_disabled()
    assert chat.locator("#app").evaluate("e => e.inert")
    assert not chat.locator("#viewer [data-act=evidence]").count()
    assert not chat.locator("#viewer [data-act=requests]").count()
    stale = _take(chat, "/reports/a/view")
    assert "audience=public" in stale["url"]
    chat.locator("#vLang").select_option("zh-HK")
    if edition != "public":
        _take(chat, "/reports/a/view")  # intermediate translated Public preview
        chat.locator("#vAudience").select_option(edition)
    chat.locator("#shareDays").select_option("7")
    _reply(chat, stale, "<p>Stale preview</p>")
    assert create.is_disabled()
    _preview(chat, edition=edition, lang="zh-HK")
    assert create.is_enabled() and not _share_posts(chat)
    create.click()
    assert create.is_disabled() and _share_posts(chat) == 1
    post = _take(chat, "/reports/a/share", "POST")
    assert json.loads(post["body"]) == {
        "audience": edition, "lang": "zh-HK", "days": 7, "reuse": True,
    }
    _reply(chat, post, _link("ready"))
    chat.wait_for_function("!document.querySelector('#shareCopy').disabled")
    assert chat.locator("#shareUrl").input_value().endswith("/shared/ready")
    # Each kind of change must invalidate an already prepared URL.
    if edition == "public":
        chat.locator("#shareDays").select_option("30")
    elif edition == "lp":
        chat.locator("#vLang").select_option("zh-CN")
    else:
        chat.locator("#vAudience").select_option("public")
    _assert_no_link(chat)
    assert _share_posts(chat) == 1


def test_share_does_not_use_an_internal_or_failed_preview(chat):
    _open_first_report(chat)
    _preview(chat)
    chat.locator("#vShare").click()
    assert chat.locator("#vAudience").input_value() == "public"
    _reply(chat, _take(chat, "/reports/a/view"), "unavailable", 503)
    chat.wait_for_function("document.querySelector('#viewerFrame').srcdoc.includes('Could not load')")
    assert chat.locator("#shareCreate").is_disabled()
    _assert_no_link(chat)
    for edition in ("ic", "full"):
        chat.locator("#vAudience").select_option(edition)
        _preview(chat, edition=edition)
        assert chat.locator("#shareCreate").is_disabled()
        assert chat.locator("#shareBox").is_hidden()
        _assert_no_link(chat)
    assert not _share_posts(chat)


def test_share_isolation_across_reports_retries_and_revocation(chat):
    _open_first_report(chat)
    _preview(chat)
    share = chat.locator("#vShare")
    create = chat.locator("#shareCreate")
    url = chat.locator("#shareUrl")
    share.click()
    _preview(chat, edition="public")
    stale_list = _take(chat, "/reports/a/shares")
    create.click()
    stale_link = _take(chat, "/reports/a/share", "POST")
    chat.locator("#vClose").click()
    chat.locator(".rep").last.click()
    _preview(chat, company="b")
    share.click()
    _preview(chat, company="b", edition="public")
    _reply(chat, _take(chat, "/reports/b/shares"), {"shares": []})
    _assert_no_link(chat)
    create.click()
    _reply(chat, _take(chat, "/reports/b/share", "POST"), {"detail": "temporary failure"}, 503)
    chat.wait_for_function("document.querySelector('#shareExp').textContent.includes('failed')")
    _assert_no_link(chat)
    create.click()
    old_expiry = _take(chat, "/reports/b/share", "POST")
    chat.locator("#shareDays").select_option("7")
    _reply(chat, _take(chat, "/reports/b/shares"), {"shares": []})
    assert _share_posts(chat) == 3  # two reports plus the retry, no automatic creation
    create.click()
    current = _take(chat, "/reports/b/share", "POST")
    assert json.loads(current["body"])["days"] == 7
    _reply(chat, current, _link("B"))
    _reply(chat, _take(chat, "/reports/b/shares"), {"shares": [_live("B")]})
    revoke = chat.locator('[data-revoke="B"]')
    revoke.wait_for()
    _reply(chat, old_expiry, _link("old"))
    _reply(chat, stale_link, _link("A"))
    _reply(chat, stale_list, {"shares": [_live("A")]})
    assert url.input_value().endswith("/shared/B") and chat.locator("#shareCopy").is_enabled()
    assert chat.locator('[data-revoke="A"]').count() == 0
    revoke.click()
    deletion = _take(chat, "/reports/b/shares/B", "DELETE")
    _assert_no_link(chat)
    _reply(chat, deletion, {})
    _reply(chat, _take(chat, "/reports/b/shares"), {"shares": []})
    revoke.wait_for(state="hidden")
    _assert_no_link(chat)
    assert _share_posts(chat) == 4
