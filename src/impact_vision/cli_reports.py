"""Reporting commands: ``portfolio``, ``company`` and ``survey`` (0.31 reports).

Kept apart from ``cli.py`` so the reporting surface reads as one piece. Every
command works offline on the current user's own records; imports stay inside the
functions so ``impact-vision --help`` stays quick.
"""
from __future__ import annotations

import functools
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import typer

portfolio_app = typer.Typer(name="portfolio", help="LP impact report and its self-check", no_args_is_help=True)
company_app = typer.Typer(name="company", help="One company's indicators, corrections and text review", no_args_is_help=True)

F = TypeVar("F", bound=Callable[..., Any])
_EDITION = typer.Option("internal", help="internal (fund team) or external (for limited partners)")
_LANG = typer.Option("en", "--lang", help="en, zh-HK or zh-CN")


def _user_errors(func: F) -> F:
    """Bad input is a one-line message and exit code 1, not a traceback."""
    @functools.wraps(func)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        try:
            return func(*args, **kwargs)
        except (OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            raise typer.Exit(1) from None
    return wrapped  # type: ignore[return-value]


def _write(path: Path, html: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    print(path)


@portfolio_app.command("lp-report")
@_user_errors
def portfolio_lp_report(
    out: Path = typer.Option(Path("lp-report.html"), "--out", "-o", help="HTML file to write"),
    fund_name: str = typer.Option("Portfolio", help="Fund name for the title"),
    edition: str = _EDITION,
    lang: str = _LANG,
) -> None:
    """Write the LP impact report: totals, variance and its explanations, negative impacts."""
    from impact_vision.impact.company_record import lp_report_view, render_lp_report

    view = lp_report_view(fund_name, edition=edition, lang=lang)
    _write(out, render_lp_report(view))
    if edition == "internal":
        print("Internal edition: contains names and unreviewed company text. "
              "Use --edition external for limited partners.", file=sys.stderr)


@company_app.command("texts")
@_user_errors
def company_texts_cmd(company: str = typer.Argument(..., help="Company name as on the record")) -> None:
    """List company-supplied texts and whether they are cleared for external use."""
    from impact_vision.impact.company_record import company_texts

    rows = company_texts(company)
    if not rows:
        print("No company-supplied text on record.")
    for r in rows:
        who = f" by {r['reviewer']}" if r["reviewer"] else ""
        print(f"[{r['field']}] {r['status'].replace('_', ' ')}{who}\n    {r['text']}")


@company_app.command("review-text")
@_user_errors
def company_review_text(
    company: str = typer.Argument(..., help="Company name as on the record"),
    field: str = typer.Argument(..., help="Label shown by `company texts`, e.g. 'variance 2026'"),
    reviewer: str = typer.Option(..., help="Your name; stored with the review"),
    withdraw: bool = typer.Option(False, "--withdraw", help="Take the clearance back"),
) -> None:
    """Clear one company text for external editions. A later edit needs a new review."""
    from impact_vision.impact.company_record import review_company_text

    text = review_company_text(company, field, reviewer, withdraw=withdraw)
    print(f"{'Withdrawn' if withdraw else 'Cleared for external use'}: {text}")


__all__ = ["company_app", "portfolio_app"]
