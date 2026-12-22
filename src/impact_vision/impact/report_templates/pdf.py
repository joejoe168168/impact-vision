"""HTML → PDF for every deliverable (v7 W2.4).

Prefers headless Chromium via Playwright (the ``[pdf]`` extra): it renders the
report exactly as a browser prints it, including the print stylesheet, page
breaks and colours. Falls back to WeasyPrint when that is what's installed.

``IMPACT_VISION_CHROMIUM`` may point at an existing Chromium / headless-shell
binary (useful on servers where ``playwright install`` can't download). When it
is unset and Playwright's own build is missing (a Playwright upgrade expects a
newer build than the one in the cache), any Chromium already in the Playwright
cache is tried before giving up.
"""

from __future__ import annotations

import os
from pathlib import Path

INSTALL_HINT = (
    "PDF export needs Chromium: pip install 'impact-vision[pdf]' && playwright install chromium "
    "(or set IMPACT_VISION_CHROMIUM to an existing Chromium binary). "
    "Alternatively open the HTML report and use Print → Save as PDF."
)


class PdfUnavailable(RuntimeError):
    """No PDF engine is installed."""


def cached_chromium_builds() -> list[Path]:
    """Chromium / headless-shell binaries already in the Playwright cache, newest build first."""
    roots = []
    env = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if env and env != "0":
        roots.append(Path(env))
    home = Path.home()
    roots += [home / ".cache" / "ms-playwright", home / "Library" / "Caches" / "ms-playwright"]
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright")
    names = ("headless_shell", "chrome", "headless_shell.exe", "chrome.exe", "Chromium")
    found: list[tuple[int, int, Path]] = []
    for root in roots:
        if not root.is_dir():
            continue
        for build in root.glob("chromium*-*"):
            try:
                number = int(build.name.rsplit("-", 1)[-1])
            except ValueError:
                continue
            for binary in build.rglob("*"):
                if binary.name in names and binary.is_file() and os.access(binary, os.X_OK):
                    # Prefer the headless shell (what Playwright itself prints with).
                    found.append((number, 1 if "headless" in build.name else 0, binary))
                    break
    return [p for _, _, p in sorted(found, key=lambda t: (t[0], t[1]), reverse=True)]


def _launch(pw):  # type: ignore[no-untyped-def]
    executable = os.environ.get("IMPACT_VISION_CHROMIUM") or None
    try:
        return pw.chromium.launch(executable_path=executable)
    except Exception as exc:  # noqa: BLE001 - only a missing executable is retried
        if executable or "executable doesn't exist" not in str(exc).lower():
            raise
        for candidate in cached_chromium_builds():
            try:
                return pw.chromium.launch(executable_path=str(candidate))
            except Exception:  # noqa: BLE001 - try the next cached build
                continue
        raise RuntimeError(
            f"{str(exc).splitlines()[0]} — no usable Chromium in the Playwright cache either; set "
            "IMPACT_VISION_CHROMIUM to a Chromium / headless-shell binary") from exc


def _chromium(html: str, out: Path) -> None:
    import re

    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    full_bleed = bool(re.search(r"@page\s*\{[^}]*margin\s*:\s*0(?:\b|mm|px|pt)", html))
    with sync_playwright() as pw:
        browser = _launch(pw)
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            page.emulate_media(media="print", color_scheme="light")  # paper is white, whatever the theme
            # Expand the glossary like the report's beforeprint hook does.
            page.evaluate("document.querySelectorAll('details.glossary').forEach(d => d.open = true)")
            pdf_kwargs: dict[str, object] = {
                "path": str(out),
                "format": "A4",
                "print_background": True,
                "prefer_css_page_size": True,
                "display_header_footer": not full_bleed,
            }
            if full_bleed:
                pdf_kwargs["margin"] = {"top": "0", "bottom": "0", "left": "0", "right": "0"}
            else:
                pdf_kwargs["header_template"] = "<span></span>"
                pdf_kwargs["footer_template"] = (
                    '<div style="font-size:7pt;color:#6e6c66;width:100%;padding:0 14mm;'
                    'display:flex;justify-content:space-between;font-family:system-ui,sans-serif">'
                    '<span class="title"></span><span><span class="pageNumber"></span> / '
                    '<span class="totalPages"></span></span></div>'
                )
                pdf_kwargs["margin"] = {"top": "16mm", "bottom": "18mm", "left": "14mm", "right": "14mm"}
            page.pdf(**pdf_kwargs)  # type: ignore[arg-type]
        finally:
            browser.close()


def _weasyprint(html: str, out: Path) -> None:
    import weasyprint  # type: ignore[import-untyped]

    document = weasyprint.HTML(string=html)
    try:
        document.write_pdf(str(out), pdf_variant="pdf/ua-1")
    except TypeError:
        document.write_pdf(str(out))


def html_to_pdf(html: str, out_path: str | Path) -> tuple[Path, str]:
    """Write *html* as a PDF; return ``(path, engine)``.

    Raises :class:`PdfUnavailable` (with an install hint) when no engine works.
    """
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for engine, render in (("chromium", _chromium), ("weasyprint", _weasyprint)):
        try:
            render(html, out)
            from impact_vision.impact.ai_provenance import mark_pdf, marking_from_html

            marking = marking_from_html(html)
            if marking:
                mark_pdf(out, marking)  # document info + XMP DigitalSourceType
            return out, engine
        except ImportError:
            continue
        except Exception as exc:  # noqa: BLE001 - try the next engine, report all
            errors.append(f"{engine}: {exc}")
    detail = f" ({'; '.join(errors)})" if errors else ""
    raise PdfUnavailable(INSTALL_HINT + detail)


__all__ = ["INSTALL_HINT", "PdfUnavailable", "cached_chromium_builds", "html_to_pdf"]
