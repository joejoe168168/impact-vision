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
survey_app = typer.Typer(name="survey", help="Customer survey results from a CSV, offline", no_args_is_help=True)

F = TypeVar("F", bound=Callable[..., Any])
_EDITION = typer.Option("internal", help="internal (fund team) or external (for limited partners)")
_SHARE = typer.Option(False, "--investor-share", help="Add the pro-rata investor share under each investee total")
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
    investor_share: bool = _SHARE,
) -> None:
    """Write the LP impact report: totals, variance and its explanations, negative impacts."""
    from impact_vision.impact.company_record import lp_report_view, render_lp_report

    view = lp_report_view(fund_name, edition=edition, lang=lang, show_investor_share=investor_share)
    _write(out, render_lp_report(view))
    if edition == "internal":
        print("Internal edition: contains names and unreviewed company text. "
              "Use --edition external for limited partners.", file=sys.stderr)


@portfolio_app.command("self-check")
@_user_errors
def portfolio_self_check(edition: str = _EDITION, lang: str = _LANG) -> None:
    """List what the LP report leaves out. A self-check, not verification."""
    from impact_vision.impact.company_record import lp_report_view
    from impact_vision.impact.lp_self_check import self_check
    from impact_vision.impact.report_templates.design.strings import translator

    t = translator(lang)
    gaps = self_check(lp_report_view(edition=edition, lang=lang))
    print(t("rpt_check"))
    for g in gaps:
        print(f"- {t('rpt_gap_' + g['code'])}: {', '.join(g['companies'])}")
    if not gaps:
        print(t("rpt_check_clean"))


@company_app.command("set-terms")
@_user_errors
def company_set_terms(
    company: str = typer.Argument(..., help="Company name as on the record"),
    ownership_pct: float | None = typer.Option(None, help="Ownership in %, e.g. 60 (0 removes the share)"),
    investment: float | None = typer.Option(None, help="Your investment, for loans and mixed instruments"),
    equity: float | None = typer.Option(None, help="The company's total equity, same currency"),
    debt: float | None = typer.Option(None, help="The company's total debt, same currency"),
    as_of: str = typer.Option("", help="Date of these terms (ISO)"),
    source: str = typer.Option("", help="Where they come from (internal)"),
) -> None:
    """Store the basis for the investor share: ownership, or investment / (equity + debt)."""
    from impact_vision.impact.portfolio_rollup import investor_factor, set_investment_terms

    basis = investor_factor(set_investment_terms(company, ownership_pct=ownership_pct, investment=investment,
                                                 equity=equity, debt=debt, as_of=as_of, source=source))
    print(f"Investor share for {company}: {basis['factor'] * 100:.4g}%" if basis else f"No investor share for {company}.")


@company_app.command("add-lesson")
@_user_errors
def company_add_lesson(
    company: str = typer.Argument(..., help="Company name as on the record"),
    text: str = typer.Argument(..., help="What you would do differently, and why"),
    author: str = typer.Option(..., help="Who is recording it"),
) -> None:
    """Record a lesson for the LP report. External editions show it after `company review-text`."""
    from impact_vision.impact.company_record import add_lesson

    add_lesson(company, text, author=author)
    print("Lesson recorded.")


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


@company_app.command("indicators")
@_user_errors
def company_indicators_cmd(
    company: str = typer.Argument(..., help="Company name as on the record"),
    out: Path = typer.Option(Path("indicators.html"), "--out", "-o", help="HTML file to write"),
    edition: str = _EDITION,
    lang: str = _LANG,
    investor_share: bool = _SHARE,
) -> None:
    """Write one page with every indicator: baseline, target, each period, gap, source, owner, evidence."""
    from impact_vision.impact.company_indicators import indicator_view, render_indicator_page

    view = indicator_view(company, edition=edition, lang=lang, show_investor_share=investor_share)
    _write(out, render_indicator_page(view))


@company_app.command("define-indicator")
@_user_errors
def company_define_indicator(
    company: str = typer.Argument(..., help="Company name as on the record"),
    metric: str = typer.Argument(..., help="Short ID, e.g. PI4060 or water_saved"),
    label: str = typer.Option("", help="Name shown on the page"),
    unit: str = typer.Option("", help="Unit, e.g. m3, USD, %; use 'count' for people or things"),
    population: str = typer.Option("", help="Who or what is counted, e.g. smallholders"),
    baseline: float | None = typer.Option(None, help="Value before the investment"),
    baseline_period: str = typer.Option("", help="e.g. 2023"),
    target: float | None = typer.Option(None, help="Value to reach"),
    target_period: str = typer.Option("", help="e.g. 2027"),
    owner: str = typer.Option("", help="Who is responsible for the figure"),
    reason: str = typer.Option("", help="Needed when a baseline or target changes"),
    author: str = typer.Option("", help="Who is changing it"),
) -> None:
    """Set an indicator's unit, population, baseline, target and owner. Omitted fields stay as they are."""
    from impact_vision.impact.company_indicators import define_indicator

    define_indicator(company, metric, label=label, unit=unit, population=population, baseline=baseline,
                     baseline_period=baseline_period, target=target, target_period=target_period, owner=owner,
                     reason=reason, author=author)
    print(f"Saved {metric} for {company}.")


@company_app.command("file-figure")
@_user_errors
def company_file_figure(
    company: str = typer.Argument(..., help="Company name as on the record"),
    metric: str = typer.Argument(..., help="Indicator ID"),
    value: float = typer.Argument(..., help="Reported value (put -- before a negative number)"),
    period: str = typer.Option(..., help="2026, FY2026, 2026-Q1, 2026-H1 or an ISO date"),
    unit: str = typer.Option("", help="Default: the indicator's unit"),
    population: str = typer.Option("", help="Default: the indicator's population"),
    source: str = typer.Option("", help="Where the figure comes from"),
    owner: str = typer.Option("", help="Who is responsible for it"),
    evidence: str = typer.Option("", help="estimate, records, before_after, comparison or third_party"),
    reason: str = typer.Option("", help="Needed when the figure replaces an earlier one or looks unusual"),
    author: str = typer.Option("", help="Who is filing it"),
    confirm: bool = typer.Option(False, "--confirm", help="The figure is right although it looks unusual (add --reason)"),
) -> None:
    """File one reported figure. An earlier figure for the period is kept in the correction log."""
    from impact_vision.impact.company_indicators import file_figure

    done = file_figure(company, metric, value, period, unit=unit, population=population, source=source, owner=owner,
                       evidence=evidence, reason=reason, author=author, confirm=confirm)
    print(f"Filed {metric} {done['period']}: {done['value']:,g} {done['unit']}")


@company_app.command("corrections")
@_user_errors
def company_corrections(company: str = typer.Argument(..., help="Company name as on the record")) -> None:
    """List every changed figure, target and baseline: old value, new value, reason, author."""
    from impact_vision.impact.company_indicators import corrections
    from impact_vision.impact.company_record import require_company

    require_company(company)
    rows = corrections(company)
    if not rows:
        print("No filed figure has changed.")
    for c in rows:
        new = "withdrawn" if c["new"] is None else f"{c['new']:,g} {c['new_unit']}"
        what = c["metric"] if c["what"] == "figure" else f"{c['metric']} ({c['what']})"
        print(f"{c['at'][:10]} {what} {c['period']}: {c['old']:,g} {c['old_unit']} -> {new}"
              f" · {c['reason'] or 'no reason recorded'} · {c['author'] or 'author unknown'}")


@company_app.command("explain-correction")
@_user_errors
def company_explain_correction(
    company: str = typer.Argument(..., help="Company name as on the record"),
    metric: str = typer.Argument(..., help="Indicator ID shown by `company corrections`"),
    period: str = typer.Argument(..., help="Period of the restated figure"),
    reason: str = typer.Option(..., help="Why the figure changed"),
    author: str = typer.Option(..., help="Who is explaining it"),
) -> None:
    """Add the reason to a restated figure that has none (older filings, re-filed assessments)."""
    from impact_vision.impact.company_indicators import explain_correction

    explain_correction(company, metric, period, reason=reason, author=author)
    print("Reason recorded.")


@survey_app.command("report")
@_user_errors
def survey_report(
    csv_file: Path = typer.Argument(..., help="CSV export, one row per respondent"),
    out: Path = typer.Option(Path("survey.html"), "--out", "-o", help="HTML file to write"),
    company: str = typer.Option("", help="Company name for the title (needed with --save)"),
    title: str = typer.Option("Customer survey", help="Survey name"),
    segment: list[str] = typer.Option([], "--segment", help="Column to break results down by; repeatable"),
    column: list[str] = typer.Option([], "--column", help="Map a field to a header, e.g. nps='Q5 score'. Fields: nps, "
                                     "first_access, had_access_before, qol, challenge, resolved, respondent, consent"),
    invited: int | None = typer.Option(None, min=1, help="People invited, for the response rate"),
    min_n: int = typer.Option(10, help="Hide groups smaller than this (at least 5)"),
    sampling: str = typer.Option("unknown", help="random, census, convenience or unknown"),
    method: str = typer.Option("", help="How it was done: phone, language, who was called"),
    fieldwork: str = typer.Option("", help="When, e.g. 'March 2026'"),
    benchmark: list[str] = typer.Option([], "--benchmark", help="Your own benchmark, e.g. nps=42; repeatable"),
    benchmark_source: str = typer.Option("", help="Publisher, title and year (required with --benchmark)"),
    save: bool = typer.Option(False, "--save", help="Keep the aggregate on the company record for the LP report"),
    lang: str = _LANG,
) -> None:
    """Write NPS, first access, quality of life and challenges with n, margin of error and method."""
    from impact_vision.impact.survey_results import (
        analyse_survey_file,
        parse_benchmarks,
        render_survey_report,
        save_survey,
    )

    if save and not company:
        raise ValueError("--save needs --company")
    mapping = {}
    for item in column:
        field, sep, header = item.partition("=")
        if not sep:
            raise ValueError(f"--column {item!r} should look like nps='Q5 score'")
        mapping[field.strip()] = header.strip()
    result = analyse_survey_file(
        csv_file, title=title, segments=segment, columns=mapping, invited=invited, min_n=min_n, sampling=sampling,
        method=method, fieldwork=fieldwork, benchmark=parse_benchmarks(benchmark, benchmark_source))
    if save:
        save_survey(company, result)
    _write(out, render_survey_report(result, company=company, lang=lang))


__all__ = ["company_app", "portfolio_app", "survey_app"]
