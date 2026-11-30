"""`assess --pdf` must not silently skip PDFs; a stale Playwright build falls back to a cached Chromium."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from typer.testing import CliRunner

from impact_vision.impact.report_templates import pdf


def test_cli_pdf_failure_exits_non_zero_and_says_so(tmp_path, monkeypatch):
    from impact_vision import cli

    def unavailable(html, out_path):
        raise pdf.PdfUnavailable(pdf.INSTALL_HINT + " (chromium: Executable doesn't exist)")

    monkeypatch.setattr(pdf, "html_to_pdf", unavailable)
    deck = tmp_path / "deck.md"
    deck.write_text("# Solution\nWe sell solar lamps to 2,000 households in Kenya.\n", encoding="utf-8")
    out = tmp_path / "out"
    result = CliRunner().invoke(cli.app, ["assess", str(deck), "--pdf", "-o", str(out)])
    assert result.exit_code == cli.PDF_FAILED_EXIT
    assert "NO PDF was written" in result.output
    assert (out / "deck_impact_report.html").exists() or any(out.glob("*.html"))  # the rest is still written
    assert not list(out.glob("*.pdf"))


def _fake_binary(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def test_cached_builds_newest_first_headless_preferred(tmp_path, monkeypatch):
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "nohome")
    old = _fake_binary(tmp_path / "chromium_headless_shell-1100" / "chrome-linux" / "headless_shell")
    full = _fake_binary(tmp_path / "chromium-1228" / "chrome-linux" / "chrome")
    shell = _fake_binary(tmp_path / "chromium_headless_shell-1228" / "chrome-linux" / "headless_shell")
    assert pdf.cached_chromium_builds() == [shell, full, old]


def test_launch_falls_back_to_cached_build_only_when_executable_missing(tmp_path, monkeypatch):
    monkeypatch.delenv("IMPACT_VISION_CHROMIUM", raising=False)
    cached = tmp_path / "headless_shell"
    monkeypatch.setattr(pdf, "cached_chromium_builds", lambda: [cached])
    calls = []

    class Chromium:
        def launch(self, executable_path=None):
            calls.append(executable_path)
            if executable_path is None:
                raise RuntimeError("BrowserType.launch: Executable doesn't exist at /x/chromium-1300/chrome")
            return "browser"

    class PW:
        chromium = Chromium()

    assert pdf._launch(PW()) == "browser"
    assert calls == [None, str(cached)]

    monkeypatch.setenv("IMPACT_VISION_CHROMIUM", os.fspath(tmp_path / "explicit"))
    calls.clear()

    class Broken(Chromium):
        def launch(self, executable_path=None):
            calls.append(executable_path)
            raise RuntimeError("Executable doesn't exist")

    PW.chromium = Broken()
    try:
        pdf._launch(PW())
    except RuntimeError:
        pass
    assert calls == [os.fspath(tmp_path / "explicit")]  # an explicit binary is never second-guessed
