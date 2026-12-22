"""Web UI: model state before the first message, portfolio entry, contrast and phone layouts."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from impact_vision.impact.frameworks.ifc_opim import OPIM_PRINCIPLES
from impact_vision.web.chat_ui import render_chat_html
from impact_vision.web.console import _CSS as CONSOLE_CSS

DECK = """# SunPath Energy Ltd
SunPath Energy sells pay-as-you-go solar home systems to off-grid rural households in Kenya.
- We have connected 42,000 households across 14 counties, reducing indoor air pollution.
- An independent evaluator with a matched comparison group found household energy spend fell 38%.
- Our systems avoided an estimated 32,000 tCO2e in 2024.
- Battery disposal is a main risk. We are a world-class green company transforming millions of lives.
"""


# ---------------------------------------------------------------- static


def _tokens(css: str, start: str) -> dict[str, str]:
    block = css[css.index(start):]
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-f]{6})", block[:block.index("}")]))


def _contrast(a: str, b: str) -> float:
    def lum(value: str) -> float:
        parts = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b_ = (x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in parts)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("start", [":root{", 'html[data-theme="dark"]{'])
def test_chat_text_meets_aa_on_every_surface(start):
    v = _tokens(render_chat_html(), start)
    for ink in ("text", "text-dim", "text-faint", "accent", "danger", "warn", "info"):
        for surface in ("bg", "bg-elev", "bg-sunken", "rail"):
            assert _contrast(v[ink], v[surface]) >= 4.5, (ink, surface)


def test_console_text_meets_aa():
    v = _tokens(CONSOLE_CSS, ":root {")
    for ink in ("text", "text-secondary", "text-muted", "primary", "warning", "danger"):
        for surface in ("bg", "surface"):
            assert _contrast(v[ink], v[surface]) >= 4.5, (ink, surface)


def test_exit_button_names_the_exit_principle():
    exit_principle = next(p for p in OPIM_PRINCIPLES.principles if "exit" in p.name.lower())
    html = render_chat_html()
    assert f"Exit assessment (OPIM Principle {exit_principle.id})" in html and "OPIM 8" not in html


# ---------------------------------------------------------------- browser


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
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_default_timeout(3500)
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda route: route.abort())
    page.route("http://iv.test/", lambda r: r.fulfill(content_type="text/html", body=render_chat_html()))
    page.add_init_script("""
        window.configured = false; window.sent = [];
        window.WebSocket = class {
          constructor() {
            window.sock = this; this.readyState = 1;
            queueMicrotask(() => { this.onopen(); this.emit({type:'snapshot', session_id:'test', transcript:[]}); });
          }
          emit(data) { this.onmessage({data: JSON.stringify(data)}); }
          send(data) { const m = JSON.parse(data); if (m.type === 'submit') sent.push(m.text); }
          close() {}
        };
        window.fetch = (url) => Promise.resolve(Response.json(
          url.endsWith('/bootstrap') ? {version:'test', provider:{model:'m', profiles:[{name:'p', active:true, configured}]}}
          : url.endsWith('/companies') ? {companies:[{company:'Acme', stage:'invested', portfolio:true}]}
          : url.endsWith('/companies/Acme') ? {company:'Acme', stage:'invested', stages:['invested']} : {}));
    """)
    yield page
    page.close()
    assert not errors


def test_model_state_is_shown_before_the_first_message(chat):
    chat.goto("http://iv.test/")
    notice = chat.locator("#modelNotice")
    notice.wait_for()
    assert "deck screening" in notice.inner_text() and "need a model" in notice.inner_text()
    assert chat.locator("#connLabel").inner_text() == "no model configured"
    tags = chat.locator(".card em").all_inner_texts()
    assert tags[:2] == ["Works without a model"] * 2 and set(tags[2:]) == {"Needs a model"}

    chat.fill("#input", "How do we score?")
    chat.click("#send")
    chat.locator("#noticeConnect:focus").wait_for()
    assert chat.input_value("#input") == "How do we score?" and chat.evaluate("sent") == []

    chat.evaluate("configured = true")  # connected elsewhere, for example in a terminal
    chat.click("#send")
    chat.wait_for_function("sent.length === 1")
    assert not notice.is_visible() and chat.locator("#connLabel").inner_text() == "connected"


def test_draft_returns_when_the_runtime_has_no_credentials(chat):
    chat.add_init_script("configured = true")
    chat.goto("http://iv.test/")
    chat.wait_for_function("S.modelReady === true")
    chat.fill("#input", "Keep this")
    chat.click("#send")
    chat.evaluate("sock.emit({type:'error', message:'No API credentials configured.'})")
    assert chat.input_value("#input") == "Keep this" and chat.locator("#modelNotice").is_visible()
    chat.evaluate("sock.emit({type:'ready', commands:[]})")
    assert not chat.locator("#modelNotice").is_visible()


@pytest.mark.parametrize("width", [390, 1440])
def test_portfolio_entry_point(chat, width):
    chat.set_viewport_size({"width": width, "height": 844})
    chat.goto("http://iv.test/")
    if width > 900:
        chat.click("#openPortfolio")
    else:
        chat.get_by_text("Open the portfolio").click()
    chat.get_by_role("button", name="Open LP report").wait_for()
    assert chat.get_by_role("button", name="Open portfolio home").is_visible()
    chat.locator("#panelBody .rep").click()
    chat.locator("#coExit").wait_for()
    assert chat.evaluate("document.querySelector('#coBody').scrollWidth <= document.querySelector('#coBody').clientWidth")


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    from impact_vision.impact.pipeline import assess_files

    deck = tmp_path_factory.mktemp("deck") / "sunpath.md"
    deck.write_text(DECK, encoding="utf-8")
    return assess_files([deck], name="SunPath", sector="energy", geography="Kenya", stage="",
                        source_label="deck").report_data


@pytest.mark.parametrize("lang", ["en", "zh-HK"])
def test_report_tables_fit_a_phone(browser, report, lang):
    from impact_vision.impact.report_templates.decision_report import render_decision_report

    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_content(render_decision_report(report, audience="full", lang=lang))
    page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
    assert page.locator("table.claims").count() and page.locator("table.neg").count()
    clipped = page.evaluate("""[...document.querySelectorAll('.table-wrap')]
        .filter(w => w.scrollWidth > w.clientWidth + 1).map(w => w.closest('section').id)""")
    assert clipped == [] and page.evaluate("document.documentElement.scrollWidth") == 390

    page.emulate_media(media="print")
    assert page.evaluate("getComputedStyle(document.querySelector('table.claims tr')).display") == "table-row"
    page.emulate_media(media="screen")
    page.set_viewport_size({"width": 1440, "height": 900})
    assert page.evaluate("getComputedStyle(document.querySelector('table.claims tr')).display") == "table-row"
    page.close()


def test_wide_portfolio_table_scrolls_from_the_keyboard(browser, report):
    from impact_vision.impact.portfolio_home import build_portfolio_home, render_portfolio_home
    from impact_vision.web.reports_api import keyboard_scroll

    view = build_portfolio_home([{"id": "a", "company": "SunPath", "summary": {}, "report_data": report}],
                                fund_name="Fund", jurisdictions=["HK"])
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.set_content(keyboard_scroll(render_portfolio_home(view)))
    wrap = page.locator(".table-wrap").first
    assert wrap.evaluate("w => w.scrollWidth > w.clientWidth")
    wrap.focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_function("document.querySelector('.table-wrap').scrollLeft > 0")
    page.close()


def test_lp_report_viewer_offers_edition_and_language(chat):
    chat.goto("http://iv.test/")
    chat.evaluate("openLpReport()")
    edition, lang = chat.locator("#vLpEdition"), chat.locator("#vLang")
    assert edition.is_visible() and lang.is_visible() and not chat.locator("#vAudience").is_visible()
    assert "edition=internal" in chat.evaluate("viewerUrl()")
    edition.select_option("external")
    lang.select_option("zh-HK")
    url = chat.evaluate("viewerUrl()")
    assert "/portfolio/lp-report?" in url and "edition=external" in url and "lang=zh-HK" in url
    chat.evaluate("closeViewer(); openPortfolio()")
    assert not edition.is_visible() and "edition" not in chat.evaluate("viewerUrl()")
