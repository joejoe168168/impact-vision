"""Offline chat UI regressions. Requires the pdf extra and a local Chromium installation."""

import os
from pathlib import Path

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
        window.WebSocket = class { close() {} };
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


def test_preview_ignores_stale_navigation_and_disables_actions(chat):
    _open_first_report(chat)
    chat.locator("#vLang").select_option("zh-HK")
    assert chat.locator("#vPrint").is_disabled()
    assert chat.locator("#vSign").is_disabled()
    assert "lang=zh-HK" in chat.evaluate("pending[1].url")
    chat.evaluate("respond(1, '<p>Current</p>')")
    chat.wait_for_function("!document.querySelector('#vPrint').disabled")
    chat.evaluate("respond(0, '<p>Stale</p>')")
    assert chat.frame_locator("#viewerFrame").locator("p").inner_text() == "Current"
    chat.locator("#vAudience").select_option("public")
    chat.evaluate("respond(2, 'unavailable', 503)")
    chat.wait_for_function("document.querySelector('#viewerFrame').srcdoc.includes('Could not load')")
    assert chat.locator("#vPrint").is_disabled()
    assert chat.locator("#vSign").is_disabled()


def test_share_isolation_across_reports_retries_and_revocation(chat):
    _open_first_report(chat)
    share = chat.locator("#vShare")
    url = chat.locator("#shareUrl")
    copy = chat.locator("#shareCopy")
    share.click()
    share.click()
    assert chat.evaluate("pending.filter(r => r.url.endsWith('/share')).length") == 1
    chat.evaluate("respond(1, {path:'/shared/A', jti:'A', expires_at:2000000000})")
    chat.wait_for_function("pending.length === 3")
    assert url.input_value().endswith("/shared/A")
    chat.locator("#vClose").click()
    chat.locator(".rep").last.click()
    share.click()
    assert url.input_value() == "" and copy.is_disabled()
    chat.evaluate("respond(4, {detail:'temporary failure'}, 503)")
    chat.wait_for_function("document.querySelector('#shareExp').textContent.includes('failed')")
    assert url.input_value() == "" and copy.is_disabled()
    share.click()
    chat.locator("#shareDays").select_option("7")
    chat.evaluate("respond(6, {path:'/shared/B', jti:'B', expires_at:2000000000})")
    chat.wait_for_function("pending.length === 8")
    chat.evaluate("respond(5, {path:'/shared/old', jti:'old', expires_at:2000000000})")
    chat.evaluate("""respond(7, {shares:[{jti:'B',status:'live',audience:'lp',lang:'en'}]})""")
    chat.locator('[data-revoke="B"]').wait_for()
    chat.evaluate("""respond(2, {shares:[{jti:'A',status:'live',audience:'lp',lang:'en'}]})""")
    assert url.input_value().endswith("/shared/B") and copy.is_enabled()
    chat.locator('[data-revoke="B"]').click()
    assert chat.evaluate("pending[8].opts.method") == "DELETE"
    assert url.input_value() == "" and copy.is_disabled()
    chat.evaluate("respond(8, {})")
    chat.wait_for_function("pending.length === 10")
    chat.evaluate("respond(9, {shares:[]})")
    assert url.input_value() == "" and copy.is_disabled()
