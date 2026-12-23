"""The investee form has to work as a file opened from disk: fill in, check, save."""

import json
import os
from pathlib import Path

import pytest

from impact_vision.impact.investee_portal import build_investee_portal


def test_script_follows_the_form():
    page = build_investee_portal(company_name="Example Co")
    assert page.index('id="portal-export"') < page.index("<script>") < page.index("</body>")


def test_form_saves_answers(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    form = tmp_path / "form.html"
    form.write_text(build_investee_portal(fund_name="Example Fund", company_name="Example Co"), encoding="utf-8")
    with playwright.sync_playwright() as pw:
        executable = os.getenv("IMPACT_VISION_CHROMIUM") or pw.chromium.executable_path
        if not Path(executable).is_file():
            pytest.skip("Install Chromium or set IMPACT_VISION_CHROMIUM")
        browser = pw.chromium.launch(executable_path=executable)
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.goto(form.as_uri())
        assert page.inner_text("#portal-status").startswith("0 of ")

        page.click("#portal-export")
        assert page.locator(".portal-q.invalid").count() == 3
        for field in ("company_name", "sector", "impact_thesis"):
            page.fill(f"#{field}", "Example")
        with page.expect_download() as download:
            page.click("#portal-export")
        saved = json.loads(Path(download.value.path()).read_text(encoding="utf-8"))
        assert saved == {"company_name": "Example", "sector": "Example", "impact_thesis": "Example"}
        browser.close()
