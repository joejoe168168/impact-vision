"""CLI entry point using typer."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

import typer


def _resolve_version() -> str:
    """Read the canonical version from package metadata.

    Hardcoding ``__version__`` here is a perpetual source of doc-drift: the
    last few releases shipped with a stale literal because the bump on
    ``pyproject.toml`` was not mirrored in the CLI. ``importlib.metadata``
    keeps a single source of truth.
    """
    try:
        from importlib.metadata import PackageNotFoundError, version

        return version("impact-vision")
    except (PackageNotFoundError, Exception):  # noqa: BLE001 - defensive
        return "0.0.0+unknown"


__version__ = _resolve_version()


def _resolve_tool_count() -> int:
    """Count of impact agent tools currently registered.

    Single source of truth for ``serve-mcp`` / banner messaging.
    """
    try:
        from impact_vision.tools.impact import __all__ as _impact_all

        return len(_impact_all)
    except Exception:  # noqa: BLE001 - defensive
        return 0


def _version_callback(value: bool) -> None:
    if value:
        print(f"impact-vision {__version__}")
        raise typer.Exit()


app = typer.Typer(
    name="impact-vision",
    help=(
        "Impact Vision: AI-powered impact measurement and SDG alignment agent.\n\n"
        "Built on OpenHarness for VC/impact investment funds.\n"
        "Starts an interactive session by default, use -p/--print for non-interactive output."
    ),
    add_completion=False,
    rich_markup_mode="rich",
    invoke_without_command=True,
)


# ---------------------------------------------------------------------------
# Subcommands
# ---------------------------------------------------------------------------

mcp_app = typer.Typer(name="mcp", help="Manage MCP servers")
plugin_app = typer.Typer(name="plugin", help="Manage plugins")
auth_app = typer.Typer(name="auth", help="Manage authentication")
provider_app = typer.Typer(name="provider", help="Manage provider profiles")
config_app = typer.Typer(name="config", help="Show or update settings")
cron_app = typer.Typer(name="cron", help="Manage cron scheduler and jobs")
catalog_app = typer.Typer(name="catalog", help="Manage the IRIS+ metric catalog")
framework_app = typer.Typer(name="framework", help="ESG/sustainability framework tools")
dd_app = typer.Typer(name="dd", help="Impact due diligence checklist tools")
eval_app = typer.Typer(name="eval", help="Evaluations: agent trajectories across providers")
calibrate_app = typer.Typer(name="calibrate", help="Expert calibration study: rating packets and analysis")
connect_app = typer.Typer(name="connect", help="Read-only connectors: data room, Drive, SharePoint, Affinity, DealCloud")
monitoring_app = typer.Typer(name="monitoring", help="Annual results requests and reminders (portfolio companies)")

app.add_typer(mcp_app)
app.add_typer(plugin_app)
app.add_typer(auth_app)
app.add_typer(provider_app)
app.add_typer(config_app)
app.add_typer(cron_app)
app.add_typer(catalog_app)
app.add_typer(framework_app)
app.add_typer(dd_app)
app.add_typer(monitoring_app)
app.add_typer(connect_app)
app.add_typer(calibrate_app)
app.add_typer(eval_app)

from impact_vision.cli_reports import company_app, portfolio_app, survey_app  # noqa: E402

app.add_typer(portfolio_app)
app.add_typer(company_app)
app.add_typer(survey_app)


# ---- dashboard: Streamlit portfolio dashboard ----


@app.command("dashboard")
def dashboard_cmd(
    port: int = typer.Option(8501, "--port", help="Port for the Streamlit server"),
) -> None:
    """Launch the Streamlit portfolio dashboard (needs the [dashboard] extra)."""
    import importlib.util
    import subprocess

    if importlib.util.find_spec("streamlit") is None:
        print(
            "The dashboard needs Streamlit. Install it with: "
            "pip install 'impact-vision[dashboard]'",
            file=sys.stderr,
        )
        raise typer.Exit(1)
    app_path = Path(__file__).resolve().parent / "dashboard" / "app.py"
    raise typer.Exit(
        subprocess.call(
            [sys.executable, "-m", "streamlit", "run", str(app_path), "--server.port", str(port)]
        )
    )


# ---- assess / demo: one document in, deliverables out (no API key) ----


PDF_FAILED_EXIT = 3  # `assess --pdf`: other deliverables written, PDFs not


@app.command("assess")
def assess_cmd(
    files: list[Path] = typer.Argument(..., help="Pitch deck / memo / KPI sheet (.pdf, .docx, .pptx, .xlsx, .csv, .txt, .md)"),
    name: str = typer.Option("", "--name", help="Company name (inferred if omitted)"),
    sector: str = typer.Option("", "--sector", "-s", help="Sector, e.g. agriculture, 'Financial Services'"),
    geography: str = typer.Option("", "--geography", "-g", help="Country or region"),
    stage: str = typer.Option(
        "", "--stage", help="With --save: pipeline stage (e.g. ic_review, invested). "
        "Otherwise: company funding stage (e.g. seed, series-a)."
    ),
    period: str = typer.Option("", "--period", help="Reporting period when saving (e.g. 2026)"),
    save: bool = typer.Option(False, "--save", help="File the assessment; a forecast is never a reported actual."),
    audience: str = typer.Option(
        "full", "--audience", "-a", help="full or ic: internal bundle. lp, regulator or public: report only."
    ),
    out_dir: Path = typer.Option(
        Path("impact-vision-output"), "--out-dir", "-o", help="Use a fresh folder for sharing; old files remain."
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the private operator summary as JSON"),
    open_report: bool = typer.Option(False, "--open", help="Open the impact report in a browser"),
    pdf: bool = typer.Option(False, "--pdf", help="Also print each generated HTML report to PDF (\\[pdf] extra)"),
    lang: str = typer.Option("en", "--lang", help="Report language: en, zh-HK (Traditional), zh-CN (Simplified)"),
    thesis: Optional[Path] = typer.Option(
        None, "--thesis", help="Your fund thesis YAML (see data/fund_thesis.example.yaml); default: data/fund_thesis.yaml"),
    animals: bool = typer.Option(
        False, "--animals", help="Add the separate animal track (unweighted animal counts; never in the people "
        "number or the gate)"),
) -> None:
    """Assess one or more pitch decks / memos / KPI files and write the deliverables.

    Runs fully offline — no API key needed. Console output is for the operator,
    even for a public report.
    """
    from typing import get_args

    from impact_vision.impact.models import PIPELINE_STAGES, Company
    from impact_vision.impact.pipeline import (
        AUDIENCES,
        assess_file,
        assess_files,
        format_summary,
        save_bundle,
        write_deliverables,
    )

    if audience not in AUDIENCES:
        print(f"--audience must be one of: {', '.join(AUDIENCES)}", file=sys.stderr)
        raise typer.Exit(2)
    if stage:
        stages = PIPELINE_STAGES if save else tuple(filter(None, get_args(Company.model_fields["stage"].annotation)))
        stage = stage.strip().lower().replace(" ", "_" if save else "-")
        if stage not in stages:
            print(f"--stage must be one of: {', '.join(stages)}", file=sys.stderr)
            raise typer.Exit(2)
    company_stage = "" if save else stage
    try:
        if len(files) == 1:
            bundle = assess_file(files[0], name=name, sector=sector, geography=geography, stage=company_stage,
                                 audience=audience, thesis_path=thesis, animal_track=True if animals else None)
        else:
            bundle = assess_files(files, name=name, sector=sector, geography=geography, stage=company_stage,
                                  audience=audience, thesis_path=thesis, animal_track=True if animals else None)
        assessment_id = save_bundle(bundle, period=period, stage=stage) if save else ""
    except (FileNotFoundError, ValueError, ImportError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from exc
    from impact_vision.impact.report_templates.pdf import PdfUnavailable

    pdf_error = ""
    try:
        written = write_deliverables(bundle, out_dir, pdf=pdf, lang=lang)
    except PdfUnavailable as exc:
        # The HTML / DOCX deliverables are still written; the missing PDFs are an
        # error the caller must see (it used to be a stderr note with exit code 0).
        written = write_deliverables(bundle, out_dir, lang=lang)
        pdf_error = str(exc)
    summary_payload = bundle.summary()
    if assessment_id:
        summary_payload["assessment_id"] = assessment_id
    if pdf_error:
        summary_payload["pdf_error"] = pdf_error
    if as_json:
        print(json.dumps(summary_payload, indent=2, default=str))
    else:
        print(format_summary(bundle))
        if assessment_id:
            print(f"Saved assessment_id: {assessment_id}")
        print("\nWrote:")
        for f in written:
            print(f"  {f}")
        if pdf_error:
            print(f"\nWARNING: --pdf was requested but NO PDF was written. {pdf_error}")
    if open_report:
        import webbrowser

        webbrowser.open(written[0].resolve().as_uri())
    if pdf_error:
        print(f"Error: PDF export failed: {pdf_error}", file=sys.stderr)
        raise typer.Exit(PDF_FAILED_EXIT)


@app.command("verify-bundle")
def verify_bundle_cmd(
    manifest: Path = typer.Argument(..., help="Path to the internal *_manifest.json file"),
    as_json: bool = typer.Option(False, "--json", help="Print the verification result as JSON"),
) -> None:
    """Check listed files offline against an unsigned manifest. Does not authenticate the author."""
    from impact_vision.impact.bundle_manifest import BundleError, verify_bundle

    notice = "Unsigned checksums only. This does not authenticate the author or certify the report."
    try:
        count = verify_bundle(manifest)
    except (BundleError, OSError) as exc:
        error = str(exc) if isinstance(exc, BundleError) else "Could not read the bundle."
        if as_json:
            print(json.dumps({"ok": False, "error": error, "notice": notice}))
        else:
            print(f"Verification failed: {error}\n{notice}", file=sys.stderr)
        raise typer.Exit(1) from exc
    if as_json:
        print(json.dumps({"ok": True, "checked_files": count, "notice": notice}))
    else:
        print(f"All {count} listed files match their sizes and SHA-256 checksums.\n{notice}")


@app.command("evidence-review")
def evidence_review_cmd(
    manifest: Path = typer.Argument(..., help="Original internal *_manifest.json"),
    replies: Optional[list[Path]] = typer.Argument(None, help="Completed copies of response_template.csv"),
    out: Path = typer.Option(..., "--out", "-o", help="New private directory; never the original assessment"),
    decisions: Optional[Path] = typer.Option(None, "--decisions", help="Human-edited review.csv for these replies"),
    lang: str = typer.Option("en", "--lang", help="Internal annex labels: en, zh-HK or zh-CN"),
    as_json: bool = typer.Option(False, "--json", help="Output counts and fingerprints only"),
) -> None:
    """Prepare a response template or review replies offline. No scoring, approval or source changes."""
    from impact_vision.impact.bundle_manifest import BundleError
    from impact_vision.impact.evidence_review import review_evidence

    try:
        counts = review_evidence(manifest, replies or [], out=out, decisions=decisions, lang=lang)
    except (BundleError, OSError) as exc:
        error = str(exc) if isinstance(exc, BundleError) else "Could not read inputs or write a new private directory."
        if as_json:
            print(json.dumps({"ok": False, "error": error}))
        else:
            print(f"Evidence review failed: {error}", file=sys.stderr)
        raise typer.Exit(1) from exc
    if as_json:
        print(json.dumps({"ok": True, **counts}))
    else:
        print(f"{counts['total']} requests; {counts['outstanding']} outstanding; {counts['conflicts']} "
              f"with differing responses. Internal notes only; no scores or decisions changed.\n"
              f"Open {out / 'evidence_review.html'} for next steps.")


@app.command("compare")
def compare_cmd(
    files: list[Path] = typer.Argument(..., help="Two or more pitch decks / memos to put side by side"),
    out_dir: Path = typer.Option(Path("impact-vision-output"), "--out-dir", "-o", help="Output folder"),
    as_json: bool = typer.Option(False, "--json", help="Print the comparison as JSON"),
    open_report: bool = typer.Option(False, "--open", help="Open comparison.html in a browser"),
    lang: str = typer.Option("en", "--lang", help="Report language: en, zh-HK, zh-CN"),
    thesis: Optional[Path] = typer.Option(None, "--thesis", help="Your fund thesis YAML"),
) -> None:
    """Compare two or more deals side by side. No composite score and no winner.

    Runs fully offline — no API key needed.
    """
    from impact_vision.impact.compare import compare_bundles, format_comparison, render_comparison_html
    from impact_vision.impact.pipeline import assess_file

    if len(files) < 2:
        print("Error: compare needs at least two files", file=sys.stderr)
        raise typer.Exit(2)
    try:
        bundles = [assess_file(f, thesis_path=thesis) for f in files]
    except (FileNotFoundError, ValueError, ImportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from exc
    comparison = compare_bundles(bundles)
    out_dir.mkdir(parents=True, exist_ok=True)
    html_out = render_comparison_html(comparison)
    if lang and not lang.lower().startswith("en"):
        from impact_vision.impact.report_templates.localize_html import localize_html

        html_out = localize_html(html_out, lang)
    html_path = out_dir / "comparison.html"
    html_path.write_text(html_out, encoding="utf-8")
    json_path = out_dir / "comparison.json"
    json_path.write_text(json.dumps(comparison, indent=2, default=str), encoding="utf-8")
    if as_json:
        print(json.dumps(comparison, indent=2, default=str))
    else:
        print(format_comparison(comparison))
        print(f"\nWrote:\n  {html_path}\n  {json_path}")
    if open_report:
        import webbrowser

        webbrowser.open(html_path.resolve().as_uri())


@app.command("diff")
def diff_cmd(
    older: str = typer.Argument(..., help="Older saved assessment ID or document path"),
    newer: str = typer.Argument(..., help="Newer saved assessment ID or document path"),
    as_json: bool = typer.Option(False, "--json", help="Print the diff as JSON"),
) -> None:
    """Compare two assessments longitudinally (P50 delta, evidence quality, claims, blockers)."""
    from impact_vision.impact.company_record import diff_assessments, diff_assessments_by_id
    from impact_vision.impact.pipeline import assess_file

    p_old, p_new = Path(older), Path(newer)
    if p_old.is_file() and p_new.is_file():
        b_old = assess_file(p_old)
        b_new = assess_file(p_new)
        diff = diff_assessments(
            {"summary": b_old.summary(), **b_old.report_data},
            {"summary": b_new.summary(), **b_new.report_data},
        )
    else:
        diff = diff_assessments_by_id(older, newer)
        if diff is None:
            print(f"Error: assessment not found ({older!r} or {newer!r})", file=sys.stderr)
            raise typer.Exit(1)

    if as_json:
        print(json.dumps(diff, indent=2, default=str))
        return

    p50 = diff["expected_impact_p50"]
    evq = diff["evidence_quality"]
    old_level = f"{p50['from']} {p50['from_unit'] or '(unit unknown)'}" if p50["from"] is not None else "n/a"
    new_level = f"{p50['to']} {p50['to_unit'] or '(unit unknown)'}" if p50["to"] is not None else "n/a"
    p50_delta_str = f"{p50['delta']:+.2f}" if isinstance(p50.get("delta"), (int, float)) else "n/a"
    evq_delta_str = f"{evq['delta']:+.2f}" if isinstance(evq.get("delta"), (int, float)) else "n/a"
    print(f"Assessment Longitudinal Diff ({older} -> {newer})")
    print("=" * 60)
    print(f"  Gate Verdict:         {diff['gate']['from']} -> {diff['gate']['to']}")
    print(f"  Expected Impact P50:  {old_level} -> {new_level} (delta {p50_delta_str})")
    print(f"  Evidence Quality:     {evq['from']} -> {evq['to']} (delta {evq_delta_str})")
    print(f"  Claims (added/lost):  +{len(diff['claims_added'])} / -{len(diff['claims_removed'])}")
    print(f"  Metrics changed:      {len(diff['metrics_changed'])}")


@app.command("demo")
def demo_cmd(
    deck: str = typer.Option(
        "all", "--deck", "-d", help="Sample deck: pig-farm, solar, microfinance, or all"
    ),
    out_dir: Path = typer.Option(Path("impact-vision-demo"), "--out-dir", "-o", help="Output folder"),
    no_open: bool = typer.Option(False, "--no-open", help="Don't open the results in a browser"),
) -> None:
    """Run Impact Vision on bundled sample pitch decks — no API key, no setup.

    The sample companies are fictional.
    """
    from impact_vision.impact.pipeline import (
        SAMPLE_DECKS,
        assess_file,
        format_summary,
        sample_deck_path,
        write_deliverables,
        write_gallery,
    )

    keys = list(SAMPLE_DECKS) if deck == "all" else [deck]
    unknown = [k for k in keys if k not in SAMPLE_DECKS]
    if unknown:
        print(f"Unknown deck {unknown[0]!r}. Choose from: {', '.join(SAMPLE_DECKS)}, all", file=sys.stderr)
        raise typer.Exit(2)
    bundles = []
    for key in keys:
        path = sample_deck_path(key)
        print(f"Assessing {path.name} …")
        bundle = assess_file(path)
        write_deliverables(bundle, out_dir)
        print(format_summary(bundle) + "\n")
        bundles.append(bundle)
    index = write_gallery(bundles, out_dir)
    print(f"Results: {index.resolve()}")
    print("Next: run your own deck with  impact-vision assess path/to/deck.pdf")
    if not no_open:
        import webbrowser

        webbrowser.open(index.resolve().as_uri())


# ---- serve-mcp command (Impact Vision MCP server) ----


@app.command("serve-mcp")
def serve_mcp(
    transport: str = typer.Option("stdio", help="Transport: stdio, http (authenticated, stateless) or sse"),
    host: str = typer.Option(
        "127.0.0.1",
        help=(
            "Host for HTTP/SSE transport. Defaults to 127.0.0.1 to avoid binding "
            "to all interfaces; pass '0.0.0.0' explicitly to expose."
        ),
    ),
    port: int = typer.Option(8765, help="Port for HTTP/SSE transport"),
    allow_host: list[str] = typer.Option([], "--allow-host",
                                         help="Extra Host header allowed over HTTP, e.g. mcp.example.org:443"),
) -> None:
    """Start the Impact Vision MCP server.

    ``--transport http`` serves stateless Streamable HTTP at ``/mcp`` with
    bearer tokens, per-tool scopes and an audit log (create a token with
    ``impact-vision mcp token create``). The exact tool count is sourced at
    runtime from ``len(impact_vision.tools.impact.__all__)``.
    """
    print(
        f"impact-vision serve-mcp: exposing {_resolve_tool_count()} impact tools over {transport}",
        file=sys.stderr,
    )
    if transport in ("http", "streamable-http"):
        import uvicorn

        from impact_vision.impact.mcp_auth import TokenStore, build_app

        store = TokenStore()
        if not store.list():
            print("No MCP tokens yet: create one with `impact-vision mcp token create <label> --scope assess`.",
                  file=sys.stderr)
        print(f"Endpoint: http://{host}:{port}/mcp · discovery: /.well-known/mcp.json · tokens: {store.path}",
              file=sys.stderr)
        uvicorn.run(build_app(store, allowed_hosts=allow_host), host=host, port=port, log_level="warning")
        return
    from impact_vision.impact.mcp_server import mcp as mcp_server  # noqa: F811

    if transport == "sse":
        print("Warning: SSE has no authentication; prefer --transport http.", file=sys.stderr)
        mcp_server.settings.host = host
        mcp_server.settings.port = port
    mcp_server.run(transport=transport)


# ---- serve-web command (Web console + REST gateway) ----


@app.command("serve-web")
def serve_web(
    host: str = typer.Option("127.0.0.1", help="Host to bind"),
    port: int = typer.Option(8787, help="Port to bind"),
    reload: bool = typer.Option(False, "--reload", help="Auto-reload on code changes (dev)"),
    open_browser: bool = typer.Option(
        False, "--open", help="Open the chat UI in your default browser once the server is up"
    ),
    workspace: str = typer.Option(
        None,
        "--workspace",
        "-w",
        help="Directory the agent works in (defaults to the current directory)",
    ),
) -> None:
    """Start the Impact Vision web app — chat UI, tool console and REST API.

    Mounts four surfaces on one port:

    \b
      /            conversational chat UI (streaming, tools, file upload)
      /console     power-user tool console (typed forms for every endpoint)
      /docs        OpenAPI explorer
      /api/v1/*    REST gateway

    Set ``IMPACT_VISION_API_KEY`` before launching to require a bearer token
    on every request, including the chat WebSocket handshake.
    """
    import importlib.util

    if any(importlib.util.find_spec(mod) is None for mod in ("fastapi", "uvicorn", "multipart")):
        print(
            "The browser chat needs the web extra. Install it with: "
            "pip install 'impact-vision[web]'",
            file=sys.stderr,
        )
        raise typer.Exit(1)
    import uvicorn  # type: ignore

    if workspace:
        target = Path(workspace).expanduser().resolve()
        if not target.is_dir():
            print(f"Workspace directory does not exist: {target}", file=sys.stderr)
            raise typer.Exit(1)
        os.chdir(target)

    from impact_vision.api_gateway.security import ensure_launch_token

    browser_host = "127.0.0.1" if host in {"0.0.0.0", ""} else ("[::1]" if host == "::" else host)
    url = f"http://{browser_host}:{port}"
    launch_token = ensure_launch_token(host)
    open_url = f"{url}/?token={launch_token}" if launch_token else url
    secured = bool(os.environ.get("IMPACT_VISION_API_KEY"))
    print(f"Impact Vision → {url}")
    if launch_token:
        print("  · Bound beyond this machine, so a one-time token was generated.")
        print(f"    Open: {open_url}")
    print(f"  · Chat UI:      {url}/")
    print(f"  · Tool console: {url}/console")
    print(f"  · OpenAPI:      {url}/docs")
    print(f"  · REST API:     {url}/api/v1/*")
    print(f"  · Workspace:    {Path.cwd()}")
    print(f"  · Auth:         {'bearer token required' if secured else 'local only (other sites and hosts are refused)'}")

    if open_browser:
        import threading
        import webbrowser

        threading.Timer(1.5, lambda: webbrowser.open(open_url)).start()

    uvicorn.run(
        "impact_vision.web.app:app",
        host=host,
        port=port,
        reload=reload,
    )


# ---- mcp subcommands ----


@eval_app.command("agents")
def eval_agents(
    model: list[str] = typer.Option([], "--model", help="profile:model, repeatable (default: the recommended set)"),
    scenario: list[str] = typer.Option([], "--scenario", help="Only these scenario IDs"),
    save_results: bool = typer.Option(True, "--save/--no-save", help="Write evals/agent/results/<date>.json/.md"),
) -> None:
    """Run the agent evals on every provider with a key set (others are skipped)."""
    import asyncio

    from impact_vision.impact.agent_evals import DEFAULT_MODELS, load_scenarios, run_matrix, save, to_markdown

    scenarios = [s for s in load_scenarios() if not scenario or s["id"] in scenario]
    result = asyncio.run(run_matrix(list(model) or list(DEFAULT_MODELS), scenarios))
    print(to_markdown(result))
    if save_results and result["models"]:
        print(f"Saved {save(result)}", file=sys.stderr)


@calibrate_app.command("packet")
def calibrate_packet(
    decks: list[str] = typer.Argument(None, help="Deck files (default: the study corpus, data/calibration)"),
    out: str = typer.Option("calibration-packet", help="Output folder"),
    raters: str = typer.Option("A,B,C", help="Rater IDs, comma-separated"),
) -> None:
    """Build a blind rating packet; engine_scores.csv stays with the coordinator."""
    from impact_vision.impact.calibration import build_packet, corpus_paths

    info = build_packet(decks or corpus_paths(), out, raters=[r.strip() for r in raters.split(",") if r.strip()])
    print(f"{info['decks']} decks → {info['folder']}\n"
          f"Send each rater the folder {info['rater_kit']} (they open rate.html).\n"
          f"Keep {info['folder']}/coordinator to yourself; put the returned CSVs in {info['folder']}/returned, then run "
          f"impact-vision calibrate analyze {info['folder']}")


@calibrate_app.command("analyze")
def calibrate_analyze(packet: str = typer.Argument("calibration-packet", help="Packet folder with filled sheets")) -> None:
    """Agreement (Krippendorff's α), engine vs consensus, and fitted evidence weights."""
    from impact_vision.impact.calibration import analyse, to_markdown

    print(to_markdown(analyse(packet)))


@connect_app.command("docs")
def connect_docs(
    connector: str = typer.Argument(..., help="folder, gdrive or sharepoint (settings: docs/connectors.md)"),
    assess: bool = typer.Option(False, "--assess", help="Assess new decks and file them on the company record"),
    path: str = typer.Option("", help="For 'folder': the data-room export folder"),
) -> None:
    """Copy new or changed documents into the uploads folder (and optionally assess them)."""
    from impact_vision.impact.connectors import get_connector
    from impact_vision.impact.connectors.sync import sync_documents

    try:
        source = get_connector(connector, **({"root": path} if connector == "folder" and path else {}))
        out = sync_documents(source, assess=assess)
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    print(f"{len(out['copied'])} new or changed, {out['unchanged']} unchanged → {out['folder']}")
    for a in out["assessed"]:
        print(f"  assessed {a['document']} → {a['company']} (#{a['assessment_id']})")
    for e in out["errors"]:
        print(f"  ! {e['document']}: {e['error']}", file=sys.stderr)


@connect_app.command("deals")
def connect_deals(connector: str = typer.Argument(..., help="affinity or dealcloud")) -> None:
    """Add CRM deals to the pipeline and follow their stage (never writes to the CRM)."""
    from impact_vision.impact.connectors import get_connector
    from impact_vision.impact.connectors.sync import sync_deals

    try:
        out = sync_deals(get_connector(connector))
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    print(f"{len(out['added'])} added, {len(out['moved'])} moved, {out['unchanged']} unchanged")
    for m in out["moved"]:
        print(f"  {m['company']}: {m['from']} → {m['to']}")
    if out["stage_not_mapped"]:
        print(f"  stage not recognised for {len(out['stage_not_mapped'])} deal(s); "
              "set IMPACT_VISION_CRM_STAGE_MAP", file=sys.stderr)


@monitoring_app.command("request")
def monitoring_request(
    company: str = typer.Argument(..., help="Company name as on the record"),
    period: str = typer.Option(..., help="Reporting year, e.g. 2026"),
    email: str = typer.Option("", help="Contact at the company (gets reminders)"),
    due: str = typer.Option("", help="Due date (ISO); default 31 March of the next year"),
    base_url: str = typer.Option("http://127.0.0.1:8787", help="Where serve-web is reachable"),
) -> None:
    """Create the yearly results request and print the private portal link."""
    from impact_vision.impact.annual_monitoring import create_request

    try:
        made = create_request(company, period, due=due, contact_email=email, created_by="cli")
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    print(f"{base_url.rstrip('/')}/portal/{made['token']}")
    print(f"Due {made['due']}. Send the link to the company; it is shown once.", file=sys.stderr)


@monitoring_app.command("list")
def monitoring_list(
    company: str = typer.Option("", "--company", "-c", help="Filter by company name"),
    as_json: bool = typer.Option(False, "--json", help="Print requests as JSON"),
) -> None:
    """List open and submitted annual monitoring requests."""
    from impact_vision.impact.annual_monitoring import list_requests

    rows = list_requests(company)
    if as_json:
        print(json.dumps(rows, indent=2, default=str))
        return
    if not rows:
        print("No monitoring requests found.")
        return
    for r in rows:
        print(f"{r['company']} · {r['period']} · status={r['status']} · due={r['due']}"
              + (f" · {r['contact_email']}" if r.get("contact_email") else ""))


@monitoring_app.command("remind")
def monitoring_remind(
    dry_run: bool = typer.Option(False, "--dry-run", help="List who would be reminded; send nothing"),
    base_url: str = typer.Option("", help="Portal base URL to mention in the email"),
) -> None:
    """Send due reminders by email (IMPACT_VISION_SMTP_*) and webhook. Run daily from cron."""
    import asyncio

    from impact_vision.impact.annual_monitoring import send_reminders

    def webhook(event: str, payload: dict) -> None:
        from impact_vision.api_gateway.router import _fire_webhooks

        asyncio.run(_fire_webhooks(event, payload))

    done = send_reminders(base_url=base_url, dry_run=dry_run, webhook=None if dry_run else webhook)
    if not done:
        print("No reminders due.")
    for r in done:
        print(f"{r['company']} {r['period']}: {r['days_left']} days left · email {r['email']}"
              + (f" · webhook {r['webhook']}" if r["webhook"] else ""))


mcp_token_app = typer.Typer(name="token", help="Bearer tokens for `serve-mcp --transport http`")
mcp_app.add_typer(mcp_token_app)


@mcp_token_app.command("create")
def mcp_token_create(
    label: str = typer.Argument(..., help="Who or what the token is for (shown in the audit log)"),
    scope: list[str] = typer.Option(["assess"], "--scope", help="read, assess, write, files or admin; repeatable"),
    days: int = typer.Option(0, help="Expire after this many days (0 = no expiry)"),
    tenant: str = typer.Option("default", help="Tenant whose data the token can reach"),
) -> None:
    """Create a token. It is printed once and only its hash is stored."""
    from impact_vision.impact.mcp_auth import TokenStore

    try:
        token = TokenStore().create(label, scope, days=days or None, tenant=tenant)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    print(token)
    print(f"Scopes: {', '.join(sorted(set(scope)))}. Store it now; it can't be shown again.", file=sys.stderr)


@mcp_token_app.command("list")
def mcp_token_list() -> None:
    """List token labels and scopes (never the tokens)."""
    from impact_vision.impact.mcp_auth import TokenStore

    rows = TokenStore().list()
    if not rows:
        print("No MCP tokens.")
    for r in rows:
        expiry = time.strftime("%Y-%m-%d", time.gmtime(r["expires"])) if r.get("expires") else "never"
        print(f"{r['label']}: {', '.join(r['scopes'])} · tenant {r['tenant']} (expires {expiry})")


@mcp_token_app.command("revoke")
def mcp_token_revoke(label: str = typer.Argument(...)) -> None:
    """Revoke a token by label."""
    from impact_vision.impact.mcp_auth import TokenStore

    if not TokenStore().revoke(label):
        print(f"No token labelled {label!r}.", file=sys.stderr)
        raise typer.Exit(1)
    print(f"Revoked {label}.")


@mcp_app.command("list")
def mcp_list() -> None:
    """List configured MCP servers."""
    from impact_vision.config import load_settings
    from impact_vision.mcp.config import load_mcp_server_configs
    from impact_vision.plugins import load_plugins

    settings = load_settings()
    plugins = load_plugins(settings, str(Path.cwd()))
    configs = load_mcp_server_configs(settings, plugins)
    if not configs:
        print("No MCP servers configured.")
        return
    for name, cfg in configs.items():
        transport = cfg.get("transport", cfg.get("command", "unknown"))
        print(f"  {name}: {transport}")


@mcp_app.command("add")
def mcp_add(
    name: str = typer.Argument(..., help="Server name"),
    config_json: str = typer.Argument(..., help="Server config as JSON string"),
) -> None:
    """Add an MCP server configuration."""
    from impact_vision.config import load_settings, save_settings

    settings = load_settings()
    try:
        cfg = json.loads(config_json)
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON: {exc}", file=sys.stderr)
        raise typer.Exit(1)
    if not isinstance(settings.mcp_servers, dict):
        settings.mcp_servers = {}
    settings.mcp_servers[name] = cfg
    save_settings(settings)
    print(f"Added MCP server: {name}")


@mcp_app.command("remove")
def mcp_remove(
    name: str = typer.Argument(..., help="Server name to remove"),
) -> None:
    """Remove an MCP server configuration."""
    from impact_vision.config import load_settings, save_settings

    settings = load_settings()
    if not isinstance(settings.mcp_servers, dict) or name not in settings.mcp_servers:
        print(f"MCP server not found: {name}", file=sys.stderr)
        raise typer.Exit(1)
    del settings.mcp_servers[name]
    save_settings(settings)
    print(f"Removed MCP server: {name}")


# ---- plugin subcommands ----


@plugin_app.command("list")
def plugin_list() -> None:
    """List installed plugins."""
    from impact_vision.config import load_settings
    from impact_vision.plugins import load_plugins

    settings = load_settings()
    plugins = load_plugins(settings, str(Path.cwd()))
    if not plugins:
        print("No plugins installed.")
        return
    for plugin in plugins:
        status = "enabled" if plugin.enabled else "disabled"
        print(f"  {plugin.name} [{status}] - {plugin.description or ''}")


@plugin_app.command("install")
def plugin_install(
    source: str = typer.Argument(..., help="Plugin source (path or URL)"),
) -> None:
    """Install a plugin from a source path."""
    from impact_vision.plugins.installer import install_plugin_from_path

    result = install_plugin_from_path(source)
    print(f"Installed plugin: {result}")


@plugin_app.command("uninstall")
def plugin_uninstall(
    name: str = typer.Argument(..., help="Plugin name to uninstall"),
) -> None:
    """Uninstall a plugin."""
    from impact_vision.plugins.installer import uninstall_plugin

    uninstall_plugin(name)
    print(f"Uninstalled plugin: {name}")


# ---- cron subcommands ----


@cron_app.command("start")
def cron_start() -> None:
    """Start the cron scheduler daemon."""
    from impact_vision.services.cron_scheduler import is_scheduler_running, start_daemon

    if is_scheduler_running():
        print("Cron scheduler is already running.")
        return
    pid = start_daemon()
    print(f"Cron scheduler started (pid={pid})")


@cron_app.command("stop")
def cron_stop() -> None:
    """Stop the cron scheduler daemon."""
    from impact_vision.services.cron_scheduler import stop_scheduler

    if stop_scheduler():
        print("Cron scheduler stopped.")
    else:
        print("Cron scheduler is not running.")


@cron_app.command("status")
def cron_status_cmd() -> None:
    """Show cron scheduler status and job summary."""
    from impact_vision.services.cron_scheduler import scheduler_status

    status = scheduler_status()
    state = "running" if status["running"] else "stopped"
    print(f"Scheduler: {state}" + (f" (pid={status['pid']})" if status["pid"] else ""))
    print(f"Jobs:      {status['enabled_jobs']} enabled / {status['total_jobs']} total")
    print(f"Log:       {status['log_file']}")


@cron_app.command("list")
def cron_list_cmd() -> None:
    """List all registered cron jobs with schedule and status."""
    from impact_vision.services.cron import load_cron_jobs

    jobs = load_cron_jobs()
    if not jobs:
        print("No cron jobs configured.")
        return
    for job in jobs:
        enabled = "on " if job.get("enabled", True) else "off"
        last = job.get("last_run", "never")
        if last != "never":
            last = last[:19]  # trim to readable datetime
        last_status = job.get("last_status", "")
        status_indicator = f" [{last_status}]" if last_status else ""
        print(f"  [{enabled}] {job['name']}  {job.get('schedule', '?')}")
        print(f"        cmd: {job['command']}")
        print(f"        last: {last}{status_indicator}  next: {job.get('next_run', 'n/a')[:19]}")


@cron_app.command("toggle")
def cron_toggle_cmd(
    name: str = typer.Argument(..., help="Cron job name"),
    enabled: bool = typer.Argument(..., help="true to enable, false to disable"),
) -> None:
    """Enable or disable a cron job."""
    from impact_vision.services.cron import set_job_enabled

    if not set_job_enabled(name, enabled):
        print(f"Cron job not found: {name}")
        raise typer.Exit(1)
    state = "enabled" if enabled else "disabled"
    print(f"Cron job '{name}' is now {state}")


@cron_app.command("history")
def cron_history_cmd(
    name: str | None = typer.Argument(None, help="Filter by job name"),
    limit: int = typer.Option(20, "--limit", "-n", help="Number of entries"),
) -> None:
    """Show cron execution history."""
    from impact_vision.services.cron_scheduler import load_history

    entries = load_history(limit=limit, job_name=name)
    if not entries:
        print("No execution history.")
        return
    for entry in entries:
        ts = entry.get("started_at", "?")[:19]
        status = entry.get("status", "?")
        rc = entry.get("returncode", "?")
        print(f"  {ts}  {entry.get('name', '?')}  {status} (rc={rc})")
        stderr = entry.get("stderr", "").strip()
        if stderr and status != "success":
            for line in stderr.splitlines()[:3]:
                print(f"    stderr: {line}")


@cron_app.command("logs")
def cron_logs_cmd(
    lines: int = typer.Option(30, "--lines", "-n", help="Number of lines to show"),
) -> None:
    """Show recent cron scheduler log output."""
    from impact_vision.config.paths import get_logs_dir

    log_path = get_logs_dir() / "cron_scheduler.log"
    if not log_path.exists():
        print("No scheduler log found. Start the scheduler with: oh cron start")
        return
    content = log_path.read_text(encoding="utf-8", errors="replace")
    tail = content.splitlines()[-lines:]
    for line in tail:
        print(line)


# ---- catalog subcommands ----


@catalog_app.command("load")
def catalog_load(
    excel_path: str | None = typer.Argument(None, help="Path to IRIS+ 5.3c Excel file"),
    force: bool = typer.Option(
        False, "--force", "-f", help="Force reload from Excel even if JSON cache exists"
    ),
) -> None:
    """Load the IRIS+ 5.3c catalog from Excel into the processed JSON cache."""
    from impact_vision.impact.catalog import (
        get_default_excel_path,
        get_default_json_path,
        load_catalog_from_excel,
        save_catalog_json,
    )

    path = Path(excel_path) if excel_path else get_default_excel_path()
    if not path.exists():
        print(f"IRIS+ catalog Excel not found: {path}", file=sys.stderr)
        print(f"Place the file at: {get_default_excel_path()}", file=sys.stderr)
        raise typer.Exit(1)

    json_path = get_default_json_path()
    if json_path.exists() and not force:
        print(f"JSON cache already exists: {json_path}")
        print("Use --force to reload from Excel.")
        return

    print(f"Loading IRIS+ catalog from: {path}")
    metrics = load_catalog_from_excel(path)
    save_catalog_json(metrics, json_path)
    print(f"Loaded {len(metrics)} metrics -> {json_path}")


@catalog_app.command("stats")
def catalog_stats() -> None:
    """Show summary statistics for the loaded IRIS+ catalog."""
    from impact_vision.impact.database import get_metric_store

    try:
        store = get_metric_store()
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        raise typer.Exit(1)

    if store.count == 0:
        print("No catalog loaded. Run: impact-vision catalog load")
        raise typer.Exit(1)

    stats = store.stats()
    print("IRIS+ 5.3c Catalog Statistics")
    print(f"{'=' * 50}")
    print(f"Total metrics:             {stats['total_metrics']}")
    print(f"With SDG mapping:          {stats['metrics_with_sdg_mapping']}")
    print(f"With dimension tags:       {stats['metrics_with_dimension_tags']}")
    print()
    print("SDG Coverage (metrics per goal):")
    for goal, count in stats["sdg_coverage"].items():
        print(f"  SDG {goal:>2}: {count} metrics")
    print()
    print("Top Impact Themes:")
    for theme, count in list(stats["top_themes"].items())[:10]:
        print(f"  {theme}: {count}")
    print()
    print("Categories:")
    for cat, count in stats["categories"].items():
        print(f"  {cat}: {count}")


@catalog_app.command("search")
def catalog_search(
    query: str = typer.Argument(..., help="Search query for metrics"),
    limit: int = typer.Option(10, "--limit", "-n", help="Max results"),
) -> None:
    """Search the IRIS+ catalog by keyword."""
    from impact_vision.impact.database import get_metric_store

    store = get_metric_store()
    if store.count == 0:
        print("No catalog loaded. Run: impact-vision catalog load")
        raise typer.Exit(1)

    results = store.search(query, limit=limit)
    if not results:
        print(f"No metrics found for: {query}")
        return

    print(f"Found {len(results)} metrics for '{query}':\n")
    for m in results:
        sdgs = ", ".join(f"SDG {g}" for g in m.sdg_goals[:3]) if m.sdg_goals else "No SDG"
        print(f"  {m.id}: {m.name}")
        print(f"    {m.primary_impact_category} | {sdgs}")
        if m.definition:
            print(f"    {m.definition[:100]}...")
        print()


# ---- framework subcommands ----


@framework_app.command("list")
def framework_list_cmd() -> None:
    """List all supported ESG/sustainability frameworks."""
    from impact_vision.tools.impact.framework_tool import FRAMEWORK_CATALOG

    print("Supported ESG / Sustainability Frameworks:")
    print(f"{'=' * 60}")
    for key, name, detail in FRAMEWORK_CATALOG:
        print(f"  {key:<16} {name}")
        print(f"  {'':16} {detail}")
    print("\nReport gap checks: `framework hkex-esg <report>` and `framework hkfrs-s1 <report>`.")


def _read_text_or_path(value: str) -> str:
    """Return file contents when *value* is an existing path, else *value* itself.

    Supports PDF, DOCX, PPTX, TXT, and MD via ``pipeline.read_document``.
    Long pasted text must not be probed as a path (OSError: File name too long).
    """
    if len(value) < 1024 and "\n" not in value:
        try:
            path = Path(value)
            if path.is_file():
                from impact_vision.impact.pipeline import read_document

                return read_document(path)
        except (OSError, ValueError, ImportError):
            pass
    return value


# Below this many words, keyword-coverage scans can't tell "not disclosed"
# from "not provided" — say so instead of printing a bare 0%.
_MIN_SCAN_WORDS = 80


@framework_app.command("scan")
def framework_scan_cmd(
    description: str = typer.Argument(..., help="Company description for assessment"),
    sector: str = typer.Option("", "--sector", "-s", help="Company sector"),
) -> None:
    """Quick scan a company against all ESG frameworks."""
    from impact_vision.impact.frameworks.edci import assess_edci_coverage
    from impact_vision.impact.frameworks.sasb import match_sasb_industry
    from impact_vision.impact.frameworks.sfdr_pai import assess_sfdr_compliance
    from impact_vision.impact.frameworks.tcfd import assess_tcfd_alignment
    from impact_vision.impact.frameworks.theory_of_change import assess_toc_alignment
    from impact_vision.impact.frameworks.unpri import assess_unpri_alignment

    description = _read_text_or_path(description)
    print("MULTI-FRAMEWORK ESG SCAN")
    print(f"{'=' * 50}")
    words = len(description.split())
    if words < _MIN_SCAN_WORDS:
        print(
            f"Note: only {words} words of input. Coverage below reflects missing text, not "
            "missing practice — scan a full disclosure, memo or pitch deck for a real result.\n"
        )

    sasb = match_sasb_industry(sector, description)
    if sasb:
        top = sasb[0]
        print(
            f"SASB: Best match = {top[0].industry} ({top[0].sector}), {len(top[0].topics)} topics"
        )
    else:
        print("SASB: No industry match")

    tcfd = assess_tcfd_alignment(description)
    print(
        f"TCFD: {tcfd['overall_coverage']}% coverage ({tcfd['addressed_disclosures']}/{tcfd['total_disclosures']})"
    )

    sfdr = assess_sfdr_compliance(company_description=description)
    print(f"SFDR PAI: {sfdr['coverage_pct']}% coverage ({sfdr['addressed']}/{sfdr['total']})")

    edci = assess_edci_coverage(company_description=description)
    print(f"EDCI: {edci['coverage_pct']}% coverage ({edci['addressed']}/{edci['total']})")

    unpri = assess_unpri_alignment(description)
    print(
        f"UNPRI: {unpri['overall_coverage']}% alignment ({unpri['addressed_actions']}/{unpri['total_actions']})"
    )

    toc = assess_toc_alignment(description)
    print(f"ToC: {toc['coverage_pct']}% alignment ({toc['addressed']}/{toc['total_principles']})")

    from impact_vision.impact.assurance import assess_issa5000_readiness
    from impact_vision.impact.frameworks.asean_taxonomy import assess_asean_taxonomy
    from impact_vision.impact.frameworks.b_corp_v2 import assess_b_corp_v2
    from impact_vision.impact.frameworks.icma_impact import assess_icma_impact
    from impact_vision.impact.frameworks.impact_frontiers_norms import assess_iprn_alignment
    from impact_vision.impact.frameworks.iso_53001 import assess_iso_53001_readiness
    from impact_vision.impact.frameworks.tnfd import assess_nature_disclosures

    iso = assess_iso_53001_readiness(document_text=description)
    print(f"ISO/UNDP 53001:2026: {iso['overall_readiness_pct']}% readiness ({iso['readiness_tier']})")
    bcorp = assess_b_corp_v2(document_text=description)
    print(f"B Lab Standards V2: {bcorp['topics_passed']}/{bcorp['topics_total']} mandatory topics ({bcorp['readiness_pct']}%)")
    iprn = assess_iprn_alignment(document_text=description)
    print(f"Impact Frontiers IPRN: {iprn['coverage_pct']}% ({iprn['addressed_requirements']}/{iprn['total_requirements']} norms)")
    issa = assess_issa5000_readiness(document_text=description)
    print(f"ISSA 5000 Assurance: {issa['readiness_pct']}% ({issa['domains_met']}/{issa['domains_required']} domains)")
    nature = assess_nature_disclosures(document_text=description, sector=sector)
    print(f"ISSB Nature / TNFD LEAP: {nature['coverage_pct']}% ({nature['disclosure_count_addressed']}/{nature['disclosure_count_total']} disclosures)")
    asean = assess_asean_taxonomy(document_text=description, sector=sector)
    print(f"ASEAN Taxonomy v3 / MAS SAT: {asean['traffic_light']} ({asean['essential_criteria_met']}/{asean['essential_criteria_total']} essential criteria)")
    icma = assess_icma_impact(document_text=description)
    print(f"ICMA Harmonised Impact / SLBP: {icma['overall_readiness_pct']}% ({icma['instrument_mode']})")


@framework_app.command("assess")
def framework_assess_cmd(
    framework: str = typer.Argument(..., help="Framework key (see `impact-vision framework list`)"),
    target: str = typer.Argument("", help="Report / deck path or inline text (optional for `list` mode)"),
    action: str = typer.Option("assess", "--action", "-a", help="Action: assess, list, match, classify, migrate"),
    sector: str = typer.Option("", "--sector", "-s", help="Company sector"),
    category: str = typer.Option("", "--category", "-c", help="Optional category / size tier / assurance level"),
    as_json: bool = typer.Option(False, "--json", help="Print structured metadata JSON"),
) -> None:
    """Assess or browse any framework in FRAMEWORK_CATALOG from a document or text."""
    import asyncio

    from pydantic import ValidationError as PydanticValidationError

    from impact_vision.tools.base import ToolExecutionContext
    from impact_vision.tools.impact.framework_tool import FrameworkInput, FrameworkTool

    doc_text = _read_text_or_path(target) if target else ""
    fw_key = {"sfdr": "sfdr_pai", "eu_tax": "eu_taxonomy"}.get(framework.strip().lower(), framework.strip().lower())
    try:
        args = FrameworkInput(
            framework=fw_key,  # type: ignore[arg-type]
            action=action,  # type: ignore[arg-type]
            sector=sector,
            category=category,
            description=doc_text[:600] if doc_text else "",
            document_text=doc_text,
        )
    except PydanticValidationError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(2) from None

    res = asyncio.run(FrameworkTool().execute(args, ToolExecutionContext(cwd=Path.cwd())))
    if res.is_error:
        print(f"Error: {res.output}", file=sys.stderr)
        raise typer.Exit(1)
    if as_json and res.metadata:
        print(json.dumps(res.metadata, ensure_ascii=False, indent=2, default=str))
    else:
        print(res.output)


@framework_app.command("hkfrs-s1")
def framework_hkfrs_s1(
    path: str = typer.Argument(..., help="Sustainability / annual report (PDF, DOCX, MD, TXT)"),
    lang: str = typer.Option("en", help="en or zh-HK (labels)"),
) -> None:
    """HKFRS S1 gap check for a report (English or Traditional Chinese)."""
    from impact_vision.impact.frameworks.hkfrs_s1 import hkfrs_s1_gap, to_text
    from impact_vision.impact.pipeline import read_document

    try:
        text = read_document(path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    print(to_text(hkfrs_s1_gap(text, lang=lang)))


@framework_app.command("hkfrs-s2")
def framework_hkfrs_s2(
    path: str = typer.Argument(..., help="Climate / sustainability / annual report (PDF, DOCX, MD, TXT)"),
    lang: str = typer.Option("en", help="en or zh-HK (labels)"),
    as_json: bool = typer.Option(False, "--json", help="Print the full result as JSON"),
) -> None:
    """HKFRS S2 (= IFRS S2) climate disclosure gap check (English or Traditional Chinese)."""
    from impact_vision.impact.frameworks.hkfrs_s2 import hkfrs_s2_gap, to_text
    from impact_vision.impact.pipeline import read_document

    try:
        text = read_document(path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    result = hkfrs_s2_gap(text, lang=lang)
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(to_text(result))


@framework_app.command("hk-pack")
def framework_hk_pack(
    path: str = typer.Argument(..., help="ESG / annual report (PDF, DOCX, MD, TXT)"),
    issuer: str = typer.Option(
        "main_board", help="largecap (Part D mandatory from FY2026), main_board (comply or explain) or gem"
    ),
    lang: str = typer.Option("en", help="en or zh-HK (labels)"),
    company: str = typer.Option("Issuer", "--company", "-c", help="Issuer or company name"),
    as_json: bool = typer.Option(False, "--json", help="Print the full result as JSON"),
) -> None:
    """Unified Hong Kong sustainability assessment (HKEX C2 + HKFRS S1 + HKFRS S2 + HK Taxonomy)."""
    from impact_vision.impact.frameworks.hk_pack import assess_hk_pack, to_text
    from impact_vision.impact.frameworks.hkex_esg import ISSUERS
    from impact_vision.impact.pipeline import read_document

    if issuer not in ISSUERS:
        print(f"Error: --issuer must be one of {', '.join(ISSUERS)}", file=sys.stderr)
        raise typer.Exit(2)
    try:
        text = read_document(path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    result = assess_hk_pack(text, company_name=company, issuer=issuer, lang=lang)
    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(to_text(result))


@framework_app.command("hkex-esg")
def framework_hkex_esg(
    path: str = typer.Argument(..., help="ESG / annual report (PDF, DOCX, MD, TXT)"),
    issuer: str = typer.Option(
        "main_board", help="largecap (Part D mandatory from FY2026), main_board (comply or explain) or gem"),
    lang: str = typer.Option("en", help="en or zh-HK (labels)"),
    as_json: bool = typer.Option(False, "--json", help="Print the full result as JSON"),
) -> None:
    """HKEX ESG Reporting Code (Appendix C2) gap check: Part B, Part C KPIs and Part D climate."""
    from impact_vision.impact.frameworks.hkex_esg import ISSUERS, hkex_esg_gap, to_text
    from impact_vision.impact.pipeline import read_document

    if issuer not in ISSUERS:
        print(f"Error: --issuer must be one of {', '.join(ISSUERS)}", file=sys.stderr)
        raise typer.Exit(2)
    try:
        text = read_document(path)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1) from None
    result = hkex_esg_gap(text, lang=lang, issuer=issuer)
    if as_json:
        import json

        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(to_text(result))


@framework_app.command("xref")
def framework_xref_cmd(
    metric_id: str = typer.Argument(..., help="Metric ID to look up cross-references for"),
) -> None:
    """Look up cross-references for a metric across all frameworks."""
    from impact_vision.impact.frameworks.cross_reference import (
        format_cross_reference,
        lookup_by_edci,
        lookup_by_gri,
        lookup_by_iris,
        lookup_by_sfdr,
        search_cross_references,
    )

    results = []
    results.extend(lookup_by_iris(metric_id))
    results.extend(lookup_by_gri(metric_id))
    results.extend(lookup_by_edci(metric_id))
    try:
        results.extend(lookup_by_sfdr(int(metric_id)))
    except ValueError:
        pass
    if not results:
        results = search_cross_references(metric_id)

    seen = set()
    for r in results:
        if r.concept not in seen:
            seen.add(r.concept)
            print(format_cross_reference(r))
            print()

    if not seen:
        print(f"No cross-references found for: {metric_id}")


# ---- dd subcommands ----


@dd_app.command("list")
def dd_list_cmd(
    category: str | None = typer.Option(None, "--category", "-c", help="Filter by category"),
    priority: str | None = typer.Option(
        None, "--priority", "-p", help="Filter by priority (high/medium/low)"
    ),
) -> None:
    """List DD checklist questions."""
    from impact_vision.impact.dd_checklist import load_checklist

    questions = load_checklist()
    if category:
        questions = [q for q in questions if q.category == category]
    if priority:
        questions = [q for q in questions if q.priority == priority]

    print(f"DD Checklist ({len(questions)} questions):")
    for q in questions:
        icon = {"high": "!!!", "medium": "..", "low": "."}.get(q.priority, "")
        dim = f" [{q.dimension}]" if q.dimension else ""
        print(f"  {q.id} {icon} {q.question}{dim}")
        print(f"    Category: {q.category} | Phase: {q.phase}")


@dd_app.command("categories")
def dd_categories_cmd() -> None:
    """List all DD checklist categories with question counts."""
    from impact_vision.impact.dd_checklist import load_checklist

    questions = load_checklist()
    cats: dict[str, int] = {}
    for q in questions:
        cats[q.category] = cats.get(q.category, 0) + 1
    print(f"DD Checklist Categories ({len(cats)} categories, {len(questions)} questions):")
    for cat, count in sorted(cats.items()):
        print(f"  {cat}: {count} questions")


@dd_app.command("analyze")
def dd_analyze_cmd(
    text: str = typer.Argument(..., help="Document text to analyze (or file path)"),
    sector: str = typer.Option(
        "auto",
        "--sector",
        "-s",
        help="Company sector (e.g. agriculture, 'Financial Services'); 'auto' infers it, 'all' keeps every sector's questions",
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the full result as JSON"),
) -> None:
    """Analyze document text against the DD checklist."""
    from impact_vision.impact.dd_checklist import analyze_document_coverage

    doc_text = _read_text_or_path(text)
    result = analyze_document_coverage(doc_text, sector=None if sector == "all" else sector)
    if as_json:
        print(result.model_dump_json(indent=2))
        return
    words = len(doc_text.split())
    if words < _MIN_SCAN_WORDS:
        print(
            f"Insufficient text: only {words} words. Paste the pitch deck / memo text or pass a "
            "file path for a meaningful DD coverage result."
        )
    print(f"DD Checklist Coverage: {result.coverage_pct}%")
    print(f"Addressed: {len(result.addressed)}/{result.total_questions}")
    print(f"High-Priority Gaps: {len(result.high_priority_gaps)}")
    print(f"Average Evidence Level: {result.avg_evidence_level:.1f}/5")
    if result.high_priority_gaps:
        print("\nHigh-Priority Gaps:")
        for q in result.high_priority_gaps:
            print(f"  {q.id}: {q.question}")


# ---- local LLM / ollama setup ----


@app.command("ollama-setup")
def ollama_setup_cmd(
    base_url: str = typer.Option(
        "http://localhost:11434/v1", "--base-url", help="Ollama API base URL"
    ),
    model: str = typer.Option("llama3.2", "--model", "-m", help="Model name available in Ollama"),
) -> None:
    """Configure Impact Vision to use Ollama (or any local OpenAI-compatible LLM).

    Prerequisites:
      1. Install Ollama: https://ollama.com
      2. Pull a model: ollama pull llama3.2
      3. Start the server: ollama serve

    This command configures the 'ollama' provider profile with the given base URL and model.
    """
    from impact_vision.auth.manager import AuthManager
    from impact_vision.config.settings import ProviderProfile

    manager = AuthManager()
    profile = ProviderProfile(
        label=f"Ollama ({model})",
        provider="openai",
        api_format="openai",
        auth_source="openai_api_key",
        default_model=model,
        last_model=model,
        base_url=base_url,
        credential_slot="ollama",
        allowed_models=[model],
    )
    manager.upsert_profile("ollama", profile)
    manager.store_profile_credential("ollama", "api_key", "ollama")
    manager.use_profile("ollama")

    print("Ollama configured:")
    print(f"  Base URL: {base_url}")
    print(f"  Model:    {model}")
    print("  Profile:  ollama (now active)")
    print()
    print("Make sure Ollama is running: ollama serve")
    print("To switch back: impact-vision provider use <other-profile>")


# ---- auth subcommands ----

# Mapping from provider name to human-readable label for interactive prompts.
_PROVIDER_LABELS: dict[str, str] = {
    "anthropic": "Anthropic (Claude API)",
    "anthropic_claude": "Claude subscription (Claude CLI)",
    "openai": "OpenAI / compatible",
    "openai_codex": "OpenAI Codex subscription (Codex CLI)",
    "copilot": "GitHub Copilot",
    "dashscope": "Alibaba DashScope",
    "bedrock": "AWS Bedrock",
    "vertex": "Google Vertex AI",
    "moonshot": "Moonshot (Kimi)",
    "gemini": "Google Gemini",
    "naxtclaude": "NaxtClaude",
}

_AUTH_SOURCE_LABELS: dict[str, str] = {
    "anthropic_api_key": "Anthropic API key",
    "openai_api_key": "OpenAI API key",
    "codex_subscription": "Codex subscription",
    "claude_subscription": "Claude subscription",
    "copilot_oauth": "GitHub Copilot OAuth",
    "dashscope_api_key": "DashScope API key",
    "bedrock_api_key": "Bedrock credentials",
    "vertex_api_key": "Vertex credentials",
    "moonshot_api_key": "Moonshot API key",
    "gemini_api_key": "Gemini API key",
    "naxtclaude_api_key": "NaxtClaude API key",
    "openrouter_api_key": "OpenRouter API key",
    "deepseek_api_key": "DeepSeek API key",
    "mistral_api_key": "Mistral API key",
    "xai_api_key": "xAI API key",
    "groq_api_key": "Groq API key",
    "together_api_key": "Together AI API key",
    "ollama_api_key": "Ollama (no key needed)",
    "custom_api_key": "Custom endpoint API key",
}


def _can_use_questionary() -> bool:
    """Return True when a real interactive terminal is available."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    if sys.stdin is not sys.__stdin__ or sys.stdout is not sys.__stdout__:
        return False
    try:
        import questionary  # noqa: F401
    except ImportError:
        return False
    return True


def _select_with_questionary(
    title: str,
    options: list[tuple[str, str]],
    *,
    default_value: str | None = None,
) -> str:
    import questionary

    choices = [
        questionary.Choice(
            title=label,
            value=value,
            checked=(value == default_value),
        )
        for value, label in options
    ]
    result = questionary.select(title, choices=choices, default=default_value).ask()
    if result is None:
        raise typer.Abort()
    return str(result)


def _text_prompt(message: str, *, default: str = "") -> str:
    """Prompt for text input, preferring questionary in a real TTY."""
    if _can_use_questionary():
        import questionary

        result = questionary.text(message, default=default).ask()
        if result is None:
            raise typer.Abort()
        return str(result)
    return typer.prompt(message, default=default)


def _secret_prompt(message: str) -> str:
    """Prompt for secret text, preferring questionary in a real TTY."""
    if _can_use_questionary():
        import questionary

        result = questionary.password(message).ask()
        if result is None:
            raise typer.Abort()
        return str(result)
    return typer.prompt(message, hide_input=True)


def _select_from_menu(
    title: str,
    options: list[tuple[str, str]],
    *,
    default_value: str | None = None,
) -> str:
    """Render a simple numbered picker and return the selected value."""
    if _can_use_questionary():
        return _select_with_questionary(title, options, default_value=default_value)
    print(title, flush=True)
    default_index = 1
    for index, (value, label) in enumerate(options, 1):
        marker = " (default)" if value == default_value else ""
        if value == default_value:
            default_index = index
        print(f"  {index}. {label}{marker}", flush=True)
    raw = typer.prompt("Choose", default=str(default_index))
    try:
        selected = options[int(raw) - 1]
    except (ValueError, IndexError):
        raise typer.BadParameter(f"Invalid selection: {raw}") from None
    return selected[0]


def _prompt_model_for_profile(profile) -> str:
    from impact_vision.config.settings import (
        CLAUDE_MODEL_ALIAS_OPTIONS,
        display_model_setting,
        is_claude_family_provider,
    )

    current = display_model_setting(profile)
    if profile.allowed_models:
        if len(profile.allowed_models) == 1:
            return profile.allowed_models[0]
        options = [(value, value) for value in profile.allowed_models]
        return _select_from_menu(
            "Choose a model setting:",
            options,
            default_value=current
            if current in profile.allowed_models
            else profile.allowed_models[0],
        )
    if is_claude_family_provider(profile.provider):
        options = [
            (value, f"{label} - {description}")
            for value, label, description in CLAUDE_MODEL_ALIAS_OPTIONS
        ]
        options.append(("__custom__", "Custom model ID"))
        selection = _select_from_menu(
            "Choose a model setting:",
            options,
            default_value=current
            if any(value == current for value, _, _ in CLAUDE_MODEL_ALIAS_OPTIONS)
            else "__custom__",
        )
        if selection != "__custom__":
            return selection
    return _text_prompt("Model", default=current).strip() or current


def _format_profile_choice_label(info: dict[str, object]) -> str:
    """Render a user-facing workflow label without leaking internal provider ids."""
    label = str(info["label"])
    state = "" if bool(info["configured"]) else f" ({info['auth_state']})"
    return f"{label}{state}"


def _styled_missing_suffix(info: dict[str, object]) -> tuple[str, str] | None:
    """Return a soft red missing-auth suffix for questionary titles."""
    if bool(info["configured"]):
        return None
    return (f" ({info['auth_state']})", "fg:#d3869b")


def _select_setup_workflow(
    statuses: dict[str, dict[str, object]],
    *,
    default_value: str | None = None,
) -> str:
    """Render the top-level `oh setup` workflow picker with richer hints."""
    hints = {
        "claude-api": ("Claude / Kimi / GLM / MiniMax", "fg:#7aa2f7"),
        "openai-compatible": ("OpenAI / OpenRouter", "fg:#9ece6a"),
    }

    if _can_use_questionary():
        import questionary

        choices = []
        for name, info in statuses.items():
            label = str(info["label"])
            hint = hints.get(name)
            missing = _styled_missing_suffix(info)
            if hint is None:
                if missing is None:
                    title = label
                else:
                    suffix, suffix_style = missing
                    title = [("", label), (suffix_style, suffix)]
            else:
                hint_text, hint_style = hint
                if missing is None:
                    title = [
                        ("", f"{label}  "),
                        (hint_style, hint_text),
                    ]
                else:
                    suffix, suffix_style = missing
                    title = [
                        ("", f"{label}  "),
                        (hint_style, hint_text),
                        ("", "  "),
                        (suffix_style, suffix.strip()),
                    ]
            choices.append(
                questionary.Choice(title=title, value=name, checked=(name == default_value))
            )

        result = questionary.select(
            "Choose a provider workflow:", choices=choices, default=default_value
        ).ask()
        if result is None:
            raise typer.Abort()
        return str(result)

    options: list[tuple[str, str]] = []
    for name, info in statuses.items():
        label = _format_profile_choice_label(info)
        hint = hints.get(name)
        if hint is not None:
            label = f"{label} ({hint[0]})"
        options.append((name, label))
    return _select_from_menu("Choose a provider workflow:", options, default_value=default_value)


def _default_credential_slot_for_profile(name: str, auth_source: str) -> str | None:
    from impact_vision.config.settings import auth_source_uses_api_key, builtin_provider_profile_names

    if name in builtin_provider_profile_names():
        return None
    if not auth_source_uses_api_key(auth_source):
        return None
    return name


def _prompt_api_key_for_profile(label: str) -> str:
    key = _secret_prompt(f"Enter API key for {label}").strip()
    if not key:
        raise typer.BadParameter("API key cannot be empty.")
    return key


def _configure_custom_profile_via_setup(manager) -> str:
    from impact_vision.config.settings import ProviderProfile, default_auth_source_for_provider

    family = _select_from_menu(
        "Choose a compatible API family:",
        [
            ("anthropic", "Anthropic-compatible"),
            ("openai", "OpenAI-compatible"),
        ],
        default_value="anthropic",
    )
    default_name = f"custom-{family}"
    name = _text_prompt("Profile name", default=default_name).strip()
    if not name:
        raise typer.BadParameter("Profile name cannot be empty.")
    label = _text_prompt("Display label", default=name).strip() or name
    base_url = _text_prompt("Base URL", default="").strip()
    if not base_url:
        raise typer.BadParameter("Base URL cannot be empty.")

    auth_source = default_auth_source_for_provider(family, family)
    model = _text_prompt("Default model", default="").strip()
    if not model:
        raise typer.BadParameter("Default model cannot be empty.")

    profile = ProviderProfile(
        label=label,
        provider=family,
        api_format=family,
        auth_source=auth_source,
        default_model=model,
        last_model=model,
        base_url=base_url,
        credential_slot=_default_credential_slot_for_profile(name, auth_source),
        allowed_models=[model],
    )
    manager.upsert_profile(name, profile)
    manager.store_profile_credential(name, "api_key", _prompt_api_key_for_profile(label))
    return name


def _ensure_preset_profile(
    manager,
    *,
    name: str,
    label: str,
    provider: str,
    api_format: str,
    auth_source: str,
    base_url: str | None,
    model: str,
    lock_model: bool,
) -> str:
    from impact_vision.config.settings import ProviderProfile

    existing = manager.list_profiles().get(name)
    profile = ProviderProfile(
        label=label,
        provider=provider,
        api_format=api_format,
        auth_source=auth_source,
        default_model=model,
        last_model=model,
        base_url=base_url,
        credential_slot=_default_credential_slot_for_profile(name, auth_source),
        allowed_models=[model] if lock_model else (existing.allowed_models if existing else []),
    )
    manager.upsert_profile(name, profile)
    return name


def _specialize_setup_target(manager, target: str) -> str:
    """Expand a top-level family choice into a concrete workflow profile."""
    from impact_vision.config.settings import builtin_provider_profile_names, default_auth_source_for_provider

    if target == "claude-api":
        choice = _select_from_menu(
            "Choose an Anthropic-compatible provider:",
            [
                ("claude-api", "Claude official"),
                ("kimi-anthropic", "Moonshot Kimi"),
                ("glm-anthropic", "Zhipu GLM"),
                ("minimax-anthropic", "MiniMax"),
            ],
            default_value="claude-api",
        )
        if choice == "claude-api":
            return choice
        defaults = {
            "kimi-anthropic": (
                "Kimi (Anthropic-compatible)",
                "https://api.moonshot.cn/anthropic",
                "kimi-k2.5",
            ),
            "glm-anthropic": ("GLM (Anthropic-compatible)", "", "glm-4.5"),
            "minimax-anthropic": ("MiniMax (Anthropic-compatible)", "", "minimax-m1"),
        }
        label, suggested_base_url, suggested_model = defaults[choice]
        base_url = _text_prompt("Base URL", default=suggested_base_url).strip()
        if not base_url:
            raise typer.BadParameter("Base URL cannot be empty.")
        model = _text_prompt("Model", default=suggested_model).strip()
        if not model:
            raise typer.BadParameter("Model cannot be empty.")
        return _ensure_preset_profile(
            manager,
            name=choice,
            label=label,
            provider="anthropic",
            api_format="anthropic",
            auth_source=default_auth_source_for_provider("anthropic", "anthropic"),
            base_url=base_url,
            model=model,
            lock_model=True,
        )

    if target == "openai-compatible":
        choice = _select_from_menu(
            "Choose an OpenAI-compatible provider:",
            [
                ("openai", "OpenAI"),
                ("openrouter", "OpenRouter (any model, one key)"),
                ("deepseek", "DeepSeek"),
                ("dashscope", "Alibaba Qwen (DashScope)"),
                ("mistral", "Mistral"),
                ("xai", "xAI (Grok)"),
                ("groq", "Groq"),
                ("together", "Together AI"),
                ("ollama", "Ollama (local, no key)"),
                ("naxtclaude", "NaxtClaude"),
                ("custom-openai", "Custom endpoint (any OpenAI-compatible API)"),
            ],
            default_value="openai",
        )
        if choice in builtin_provider_profile_names():
            return choice  # pre-filled: base URL and default model already set
        if choice == "naxtclaude":
            default_url = "https://api.naxtclaude.com/v1"
            profile_name = "naxtclaude"
            profile_label = "NaxtClaude"
        else:
            default_url = ""
            profile_label = (
                _text_prompt("Display name", default="Custom OpenAI").strip() or "Custom OpenAI"
            )
            profile_name = profile_label.lower().replace(" ", "-")
        base_url = _text_prompt("Base URL", default=default_url).strip()
        if not base_url:
            raise typer.BadParameter("Base URL cannot be empty.")
        model = _text_prompt("Default model", default="").strip()
        if not model:
            raise typer.BadParameter("Default model cannot be empty.")
        return _ensure_preset_profile(
            manager,
            name=profile_name,
            label=profile_label,
            provider="naxtclaude" if choice == "naxtclaude" else "openai",
            api_format="openai",
            auth_source=default_auth_source_for_provider(
                "naxtclaude" if choice == "naxtclaude" else "openai",
                "openai",
            ),
            base_url=base_url,
            model=model,
            lock_model=False,
        )

    return target


def _ensure_profile_auth(manager, profile_name: str) -> None:
    from impact_vision.auth.flows import ApiKeyFlow
    from impact_vision.config.settings import (
        auth_source_provider_name,
        auth_source_uses_api_key,
        is_local_base_url,
    )

    profile = manager.list_profiles()[profile_name]
    if not auth_source_uses_api_key(profile.auth_source):
        _login_provider(auth_source_provider_name(profile.auth_source))
        return

    if is_local_base_url(profile.base_url):
        return  # local servers (Ollama, LM Studio, vLLM) need no key

    flow = ApiKeyFlow(
        provider=profile.provider,
        prompt_text=f"Enter API key for {profile.label}",
    )
    try:
        key = flow.run()
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1)
    manager.store_profile_credential(profile_name, "api_key", key)
    print(f"{profile.label} API key saved.", flush=True)


def _maybe_update_default_model_for_provider(provider: str) -> None:
    """Keep the active model in-family after switching auth providers."""
    from impact_vision.auth.manager import AuthManager

    manager = AuthManager()
    profile_name = {
        "openai_codex": "codex",
        "anthropic_claude": "claude-subscription",
    }.get(provider)
    if profile_name is None:
        return
    profile = manager.list_profiles()[profile_name]
    model = profile.resolved_model.lower()
    target_model = None
    if provider == "openai_codex" and not model.startswith(("gpt-", "o1", "o3", "o4")):
        target_model = "gpt-5.4"
    elif provider == "anthropic_claude" and not model.startswith("claude-"):
        target_model = "sonnet"
    if not target_model:
        return
    manager.update_profile(profile_name, default_model=target_model, last_model=target_model)


def _bind_external_provider(provider: str) -> None:
    """Bind a provider to credentials managed by an external CLI."""
    from impact_vision.auth.external import default_binding_for_provider, load_external_credential
    from impact_vision.auth.storage import store_external_binding

    binding = default_binding_for_provider(provider)
    try:
        credential = load_external_credential(
            binding,
            refresh_if_needed=(provider == "anthropic_claude"),
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr, flush=True)
        raise typer.Exit(1)

    profile_label = credential.profile_label or binding.profile_label
    store_external_binding(
        binding.__class__(
            provider=binding.provider,
            source_path=binding.source_path,
            source_kind=binding.source_kind,
            managed_by=binding.managed_by,
            profile_label=profile_label,
        )
    )

    _maybe_update_default_model_for_provider(provider)
    label = _PROVIDER_LABELS.get(provider, provider)
    profile_name = {
        "openai_codex": "codex",
        "anthropic_claude": "claude-subscription",
    }[provider]
    print(f"{label} bound from {credential.source_path}.", flush=True)
    print(f"Use `oh provider use {profile_name}` to activate it.", flush=True)


def _login_provider(provider: str) -> None:
    """Authenticate or bind the given provider."""
    from impact_vision.auth.flows import ApiKeyFlow
    from impact_vision.auth.manager import AuthManager
    from impact_vision.auth.storage import store_credential

    manager = AuthManager()

    if provider == "copilot":
        _run_copilot_login()
        return

    if provider in ("openai_codex", "anthropic_claude"):
        _bind_external_provider(provider)
        return

    if provider in (
        "anthropic",
        "openai",
        "dashscope",
        "bedrock",
        "vertex",
        "moonshot",
        "gemini",
        "naxtclaude",
    ):
        label = _PROVIDER_LABELS.get(provider, provider)
        flow = ApiKeyFlow(provider=provider, prompt_text=f"Enter your {label} API key")
        try:
            key = flow.run()
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            raise typer.Exit(1)
        if provider == "naxtclaude":
            manager.store_profile_credential("naxtclaude", "api_key", key)
            print(f"{label} API key saved.", flush=True)
            return
        store_credential(provider, "api_key", key)
        try:
            manager.store_credential(provider, "api_key", key)
        except Exception:
            pass
        print(f"{label} API key saved.", flush=True)
        return

    print(f"Unknown provider: {provider!r}. Known: {', '.join(_PROVIDER_LABELS)}", file=sys.stderr)
    raise typer.Exit(1)


def _test_api_connection(manager, profile_name: str, model: str) -> None:
    """Send a minimal API request to verify the key and endpoint work."""
    import httpx

    from impact_vision.auth.storage import load_credential
    from impact_vision.config.settings import credential_storage_provider_name

    profile = manager.list_profiles()[profile_name]
    storage_ns = credential_storage_provider_name(profile_name, profile)
    cred = load_credential(storage_ns, "api_key")
    if not cred:
        cred = getattr(manager.settings, "api_key", "")
    if not cred:
        print("  No API key stored -- skipping test.", flush=True)
        return

    base_url = profile.base_url or ""
    if profile.provider == "anthropic" or profile.api_format == "anthropic":
        url = (base_url.rstrip("/") if base_url else "https://api.anthropic.com") + "/v1/messages"
        headers = {
            "x-api-key": cred,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = {"model": model, "max_tokens": 10, "messages": [{"role": "user", "content": "Hi"}]}
    else:
        if base_url:
            normalized = base_url.rstrip("/")
            if not normalized.endswith("/v1"):
                normalized += "/v1"
        else:
            normalized = "https://api.openai.com/v1"
        url = normalized + "/chat/completions"
        headers = {"Authorization": f"Bearer {cred}", "Content-Type": "application/json"}
        body = {"model": model, "messages": [{"role": "user", "content": "Hi"}], "max_tokens": 10}

    try:
        r = httpx.post(url, headers=headers, json=body, timeout=30)
        if r.status_code == 200:
            print("  API key is valid. Connection successful!", flush=True)
        elif r.status_code == 401:
            print("  API key rejected (401 Unauthorized). Please check your key.", flush=True)
            print("  Run 'impact-vision setup' again to enter a new key.", flush=True)
        elif r.status_code == 403:
            print("  Access denied (403 Forbidden). Your key may lack permissions.", flush=True)
        else:
            print(f"  API returned status {r.status_code}. Response: {r.text[:200]}", flush=True)
    except httpx.ConnectError:
        print(f"  Could not connect to {url}. Check the base URL.", flush=True)
    except httpx.TimeoutException:
        print("  Connection timed out. The server may be down or slow.", flush=True)
    except Exception as e:
        print(f"  Test failed: {e}", flush=True)


@app.command("setup")
def setup_cmd(
    profile: str | None = typer.Argument(None, help="Provider profile name to configure"),
) -> None:
    """Unified setup flow: choose workflow, authenticate if needed, then set the model."""
    from impact_vision.auth.manager import AuthManager
    from impact_vision.config.settings import display_model_setting

    manager = AuthManager()
    statuses = manager.get_profile_statuses()
    if not statuses:
        print("No provider profiles available.", file=sys.stderr)
        raise typer.Exit(1)

    target = profile
    if target is None:
        target = _select_setup_workflow(
            statuses,
            default_value=manager.get_active_profile(),
        )

    target = _specialize_setup_target(manager, target)
    manager = AuthManager()
    statuses = manager.get_profile_statuses()

    if target not in statuses:
        print(f"Unknown provider profile: {target!r}", file=sys.stderr)
        raise typer.Exit(1)

    info = statuses[target]
    if not info["configured"]:
        source_label = _AUTH_SOURCE_LABELS.get(info["auth_source"], info["auth_source"])
        print(f"{info['label']} requires {source_label}.", flush=True)
        _ensure_profile_auth(manager, target)
        manager = AuthManager()
    else:
        reauth = _select_from_menu(
            f"{info['label']} is already configured. Update API key?",
            [("no", "No, keep current key"), ("yes", "Yes, enter a new key")],
            default_value="no",
        )
        if reauth == "yes":
            _ensure_profile_auth(manager, target)
            manager = AuthManager()

    profile_obj = manager.list_profiles()[target]
    model_setting = _prompt_model_for_profile(profile_obj)
    if model_setting.lower() == "default":
        manager.update_profile(target, last_model="")
    else:
        manager.update_profile(target, last_model=model_setting)
    manager.use_profile(target)

    updated = manager.list_profiles()[target]
    print(
        "Setup complete:\n"
        f"- profile: {target}\n"
        f"- provider: {updated.provider}\n"
        f"- auth_source: {updated.auth_source}\n"
        f"- model: {display_model_setting(updated)}",
        flush=True,
    )

    print("\nTesting API connection...", flush=True)
    _test_api_connection(manager, target, display_model_setting(updated))


@auth_app.command("login")
def auth_login(
    provider: Optional[str] = typer.Argument(
        None, help="Provider name (anthropic, openai, copilot, …)"
    ),
) -> None:
    """Interactively authenticate with a provider.

    Run without arguments to choose a provider from a menu.
    Supported providers: anthropic, anthropic_claude, openai, openai_codex,
    copilot, dashscope, bedrock, vertex, moonshot, gemini, naxtclaude.
    """
    if provider is None:
        print("Select a provider to authenticate:", flush=True)
        labels = list(_PROVIDER_LABELS.items())
        for i, (name, label) in enumerate(labels, 1):
            print(f"  {i}. {label} [{name}]", flush=True)
        raw = typer.prompt("Enter number or provider name", default="1")
        try:
            idx = int(raw.strip()) - 1
            if 0 <= idx < len(labels):
                provider = labels[idx][0]
            else:
                print("Invalid selection.", file=sys.stderr)
                raise typer.Exit(1)
        except ValueError:
            provider = raw.strip()

    provider = provider.lower()
    _login_provider(provider)


@auth_app.command("status")
def auth_status_cmd() -> None:
    """Show authentication source and provider profile status."""
    from impact_vision.auth.manager import AuthManager

    manager = AuthManager()
    auth_sources = manager.get_auth_source_statuses()
    profiles = manager.get_profile_statuses()

    print("Auth sources:")
    print(f"{'Source':<24} {'State':<14} {'Origin':<10} Active")
    print("-" * 60)
    for name, info in auth_sources.items():
        label = _AUTH_SOURCE_LABELS.get(name, name)
        active_str = "<-- active" if info["active"] else ""
        print(f"{label:<24} {info['state']:<14} {info['source']:<10} {active_str}")
        if info.get("detail"):
            print(f"  detail: {info['detail']}")

    print()
    print("Provider profiles:")
    print(f"{'Profile':<20} {'Provider':<18} {'Auth source':<22} {'State':<12} Active")
    print("-" * 92)
    for name, info in profiles.items():
        status_str = "ready" if info["configured"] else info.get("auth_state", "missing auth")
        active_str = "<-- active" if info["active"] else ""
        print(
            f"{name:<20} {info['provider']:<18} {info['auth_source']:<22} {status_str:<12} {active_str}"
        )


@auth_app.command("logout")
def auth_logout(
    provider: Optional[str] = typer.Argument(
        None, help="Provider to log out (default: active provider)"
    ),
) -> None:
    """Clear stored authentication for a provider."""
    from impact_vision.auth.manager import AuthManager

    manager = AuthManager()
    if provider is None:
        target = manager.get_active_profile()
        manager.clear_profile_credential(target)
        print(f"Authentication cleared for profile: {target}", flush=True)
        return
    manager.clear_credential(provider)
    print(f"Authentication cleared for provider: {provider}", flush=True)


@auth_app.command("switch")
def auth_switch(
    provider: str = typer.Argument(..., help="Auth source or profile to activate"),
) -> None:
    """Switch the auth source for the active profile, or use a profile by name."""
    from impact_vision.auth.manager import AuthManager

    manager = AuthManager()
    try:
        manager.switch_provider(provider)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1)
    print(f"Switched auth/profile to: {provider}", flush=True)


# ---------------------------------------------------------------------------
# Copilot login helper (kept as a named function for reuse and backward compat)
# ---------------------------------------------------------------------------


def _run_copilot_login() -> None:
    """Run the GitHub Copilot device-code flow and persist the result."""
    from impact_vision.api.copilot_auth import save_copilot_auth
    from impact_vision.auth.flows import DeviceCodeFlow

    print("Select GitHub deployment type:", flush=True)
    print("  1. GitHub.com (public)", flush=True)
    print("  2. GitHub Enterprise (data residency / self-hosted)", flush=True)
    choice = typer.prompt("Enter choice", default="1")

    enterprise_url: str | None = None
    github_domain = "github.com"

    if choice.strip() == "2":
        raw_url = typer.prompt("Enter your GitHub Enterprise URL or domain (e.g. company.ghe.com)")
        domain = raw_url.replace("https://", "").replace("http://", "").rstrip("/")
        if not domain:
            print("Error: domain cannot be empty.", file=sys.stderr, flush=True)
            raise typer.Exit(1)
        enterprise_url = domain
        github_domain = domain

    print(flush=True)
    flow = DeviceCodeFlow(github_domain=github_domain, enterprise_url=enterprise_url)
    try:
        token = flow.run()
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr, flush=True)
        raise typer.Exit(1)

    save_copilot_auth(token, enterprise_url=enterprise_url)
    print("GitHub Copilot authenticated successfully.", flush=True)
    if enterprise_url:
        print(f"  Enterprise domain: {enterprise_url}", flush=True)
    print(flush=True)
    print("To use Copilot as the provider, run:", flush=True)
    print("  oh provider use copilot", flush=True)


@auth_app.command("copilot-login")
def auth_copilot_login() -> None:
    """Authenticate with GitHub Copilot via device flow (alias for 'oh auth login copilot')."""
    _run_copilot_login()


@auth_app.command("codex-login")
def auth_codex_login() -> None:
    """Bind OpenHarness to a local Codex CLI subscription session."""
    _bind_external_provider("openai_codex")


@auth_app.command("claude-login")
def auth_claude_login() -> None:
    """Bind OpenHarness to a local Claude CLI subscription session."""
    _bind_external_provider("anthropic_claude")


@auth_app.command("copilot-logout")
def auth_copilot_logout() -> None:
    """Remove stored GitHub Copilot authentication."""
    from impact_vision.api.copilot_auth import clear_github_token

    clear_github_token()
    print("Copilot authentication cleared.")


# ---- config subcommands ----


def _config_resolve_target(settings: object, key: str) -> tuple[object, str]:
    target = settings
    parts = key.split(".")
    for part in parts[:-1]:
        if not hasattr(target, part):
            raise KeyError(key)
        target = getattr(target, part)
    leaf = parts[-1]
    if not hasattr(target, leaf):
        raise KeyError(key)
    return target, leaf


def _config_coerce_value(current: object, raw: str) -> object:
    if isinstance(current, bool):
        lowered = raw.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
        raise ValueError(f"Invalid boolean value: {raw}")
    if isinstance(current, int) and not isinstance(current, bool):
        return int(raw)
    if isinstance(current, float):
        return float(raw)
    if isinstance(current, list):
        return [entry.strip() for entry in raw.split(",") if entry.strip()]
    if raw.strip().lower() in {"none", "null"}:
        return None
    return raw


@config_app.command("show")
def config_show() -> None:
    """Print the resolved settings JSON."""
    from impact_vision.config.settings import load_settings

    print(load_settings().model_dump_json(indent=2), flush=True)


@config_app.command("set")
def config_set(
    key: str = typer.Argument(..., help="Setting key, including dotted nested keys"),
    value: str = typer.Argument(..., help="Value to store"),
) -> None:
    """Persist one setting in ~/.openharness/settings.json."""
    from impact_vision.config.settings import load_settings, save_settings

    settings = load_settings()
    try:
        target, leaf = _config_resolve_target(settings, key)
    except KeyError:
        print(f"Unknown config key: {key}", file=sys.stderr)
        raise typer.Exit(1)
    try:
        coerced = _config_coerce_value(getattr(target, leaf), value)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1)
    setattr(target, leaf, coerced)
    save_settings(settings)
    print(f"Updated {key}", flush=True)


# ---- provider subcommands ----


@provider_app.command("list")
def provider_list() -> None:
    """List configured provider profiles."""
    from impact_vision.auth.manager import AuthManager

    statuses = AuthManager().get_profile_statuses()
    for name, info in statuses.items():
        marker = "*" if info["active"] else " "
        configured = "ready" if info["configured"] else "missing auth"
        base = info["base_url"] or "(default)"
        print(f"{marker} {name}: {info['label']} [{configured}]")
        print(f"    auth={info['auth_source']} model={info['model']} base_url={base}")


@provider_app.command("use")
def provider_use(
    name: str = typer.Argument(..., help="Provider profile name"),
) -> None:
    """Activate a provider profile."""
    from impact_vision.auth.manager import AuthManager

    manager = AuthManager()
    try:
        manager.use_profile(name)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1)
    print(f"Activated provider profile: {name}", flush=True)


@provider_app.command("add")
def provider_add(
    name: str = typer.Argument(..., help="Provider profile name"),
    label: str = typer.Option(..., "--label", help="Display label"),
    provider: str = typer.Option(..., "--provider", help="Runtime provider id"),
    api_format: str = typer.Option(..., "--api-format", help="API format"),
    auth_source: str = typer.Option(..., "--auth-source", help="Auth source name"),
    model: str = typer.Option(..., "--model", help="Default model"),
    base_url: str | None = typer.Option(None, "--base-url", help="Optional base URL"),
    credential_slot: str | None = typer.Option(
        None, "--credential-slot", help="Optional profile-specific credential slot"
    ),
    allowed_models: list[str] | None = typer.Option(
        None, "--allowed-model", help="Allowed model values for this profile"
    ),
    context_window_tokens: int | None = typer.Option(
        None, "--context-window-tokens", help="Optional context window override for auto-compact"
    ),
    auto_compact_threshold_tokens: int | None = typer.Option(
        None,
        "--auto-compact-threshold-tokens",
        help="Optional explicit auto-compact threshold override",
    ),
) -> None:
    """Create a provider profile."""
    from impact_vision.auth.manager import AuthManager
    from impact_vision.config.settings import ProviderProfile

    manager = AuthManager()
    manager.upsert_profile(
        name,
        ProviderProfile(
            label=label,
            provider=provider,
            api_format=api_format,
            auth_source=auth_source,
            default_model=model,
            last_model=model,
            base_url=base_url,
            credential_slot=credential_slot
            or _default_credential_slot_for_profile(name, auth_source),
            allowed_models=allowed_models
            or (
                [model]
                if credential_slot or _default_credential_slot_for_profile(name, auth_source)
                else []
            ),
            context_window_tokens=context_window_tokens,
            auto_compact_threshold_tokens=auto_compact_threshold_tokens,
        ),
    )
    print(f"Saved provider profile: {name}", flush=True)


@provider_app.command("edit")
def provider_edit(
    name: str = typer.Argument(..., help="Provider profile name"),
    label: str | None = typer.Option(None, "--label", help="Display label"),
    provider: str | None = typer.Option(None, "--provider", help="Runtime provider id"),
    api_format: str | None = typer.Option(None, "--api-format", help="API format"),
    auth_source: str | None = typer.Option(None, "--auth-source", help="Auth source name"),
    model: str | None = typer.Option(None, "--model", help="Default model"),
    base_url: str | None = typer.Option(None, "--base-url", help="Optional base URL"),
    credential_slot: str | None = typer.Option(
        None, "--credential-slot", help="Optional profile-specific credential slot"
    ),
    allowed_models: list[str] | None = typer.Option(
        None, "--allowed-model", help="Allowed model values for this profile"
    ),
    context_window_tokens: int | None = typer.Option(
        None, "--context-window-tokens", help="Optional context window override for auto-compact"
    ),
    auto_compact_threshold_tokens: int | None = typer.Option(
        None,
        "--auto-compact-threshold-tokens",
        help="Optional explicit auto-compact threshold override",
    ),
) -> None:
    """Edit a provider profile."""
    from impact_vision.auth.manager import AuthManager

    manager = AuthManager()
    try:
        manager.update_profile(
            name,
            label=label,
            provider=provider,
            api_format=api_format,
            auth_source=auth_source,
            default_model=model,
            last_model=model,
            base_url=base_url,
            credential_slot=credential_slot,
            allowed_models=allowed_models,
            context_window_tokens=context_window_tokens,
            auto_compact_threshold_tokens=auto_compact_threshold_tokens,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1)
    print(f"Updated provider profile: {name}", flush=True)


@provider_app.command("remove")
def provider_remove(
    name: str = typer.Argument(..., help="Provider profile name"),
) -> None:
    """Remove a provider profile."""
    from impact_vision.auth.manager import AuthManager

    manager = AuthManager()
    try:
        manager.remove_profile(name)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise typer.Exit(1)
    print(f"Removed provider profile: {name}", flush=True)


# ---------------------------------------------------------------------------
# Main command
# ---------------------------------------------------------------------------


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        "-v",
        help="Show version and exit",
        callback=_version_callback,
        is_eager=True,
    ),
    # --- Session ---
    continue_session: bool = typer.Option(
        False,
        "--continue",
        "-c",
        help="Continue the most recent conversation in the current directory",
        rich_help_panel="Session",
    ),
    resume: str | None = typer.Option(
        None,
        "--resume",
        "-r",
        help="Resume a conversation by session ID, or open picker",
        rich_help_panel="Session",
    ),
    name: str | None = typer.Option(
        None,
        "--name",
        "-n",
        help="Set a display name for this session",
        rich_help_panel="Session",
    ),
    # --- Model & Effort ---
    model: str | None = typer.Option(
        None,
        "--model",
        "-m",
        help="Model alias (e.g. 'sonnet', 'opus') or full model ID",
        rich_help_panel="Model & Effort",
    ),
    effort: str | None = typer.Option(
        None,
        "--effort",
        help="Effort level for the session (low, medium, high, max)",
        rich_help_panel="Model & Effort",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        help="Override verbose mode setting from config",
        rich_help_panel="Model & Effort",
    ),
    max_turns: int | None = typer.Option(
        None,
        "--max-turns",
        help="Maximum number of agentic turns (enforced by default in --print; optional cap for interactive mode)",
        rich_help_panel="Model & Effort",
    ),
    # --- Output ---
    print_mode: str | None = typer.Option(
        None,
        "--print",
        "-p",
        help="Print response and exit. Pass your prompt as the value: -p 'your prompt'",
        rich_help_panel="Output",
    ),
    output_format: str | None = typer.Option(
        None,
        "--output-format",
        help="Output format with --print: text (default), json, or stream-json",
        rich_help_panel="Output",
    ),
    # --- Permissions ---
    permission_mode: str | None = typer.Option(
        None,
        "--permission-mode",
        help="Permission mode: default, plan, or full_auto",
        rich_help_panel="Permissions",
    ),
    dangerously_skip_permissions: bool = typer.Option(
        False,
        "--dangerously-skip-permissions",
        help="Bypass all permission checks (only for sandboxed environments)",
        rich_help_panel="Permissions",
    ),
    allowed_tools: Optional[list[str]] = typer.Option(
        None,
        "--allowed-tools",
        help="Comma or space-separated list of tool names to allow",
        rich_help_panel="Permissions",
    ),
    disallowed_tools: Optional[list[str]] = typer.Option(
        None,
        "--disallowed-tools",
        help="Comma or space-separated list of tool names to deny",
        rich_help_panel="Permissions",
    ),
    # --- System & Context ---
    system_prompt: str | None = typer.Option(
        None,
        "--system-prompt",
        "-s",
        help="Override the default system prompt",
        rich_help_panel="System & Context",
    ),
    append_system_prompt: str | None = typer.Option(
        None,
        "--append-system-prompt",
        help="Append text to the default system prompt",
        rich_help_panel="System & Context",
    ),
    settings_file: str | None = typer.Option(
        None,
        "--settings",
        help="Path to a JSON settings file or inline JSON string",
        rich_help_panel="System & Context",
    ),
    base_url: str | None = typer.Option(
        None,
        "--base-url",
        help="Anthropic-compatible API base URL",
        rich_help_panel="System & Context",
    ),
    api_key: str | None = typer.Option(
        None,
        "--api-key",
        "-k",
        help="API key (overrides config and environment)",
        rich_help_panel="System & Context",
    ),
    bare: bool = typer.Option(
        False,
        "--bare",
        help="Minimal mode: skip hooks, plugins, MCP, and auto-discovery",
        rich_help_panel="System & Context",
    ),
    api_format: str | None = typer.Option(
        None,
        "--api-format",
        help="API format: 'anthropic' (default), 'openai' (DashScope, GitHub Models, etc.), or 'copilot' (GitHub Copilot)",
        rich_help_panel="System & Context",
    ),
    theme: str | None = typer.Option(
        None,
        "--theme",
        help="TUI theme: default, dark, minimal, cyberpunk, solarized, or custom name",
        rich_help_panel="System & Context",
    ),
    # --- Advanced ---
    debug: bool = typer.Option(
        False,
        "--debug",
        "-d",
        help="Enable debug logging",
        rich_help_panel="Advanced",
    ),
    mcp_config: Optional[list[str]] = typer.Option(
        None,
        "--mcp-config",
        help="Load MCP servers from JSON files or strings",
        rich_help_panel="Advanced",
    ),
    cwd: str = typer.Option(
        str(Path.cwd()),
        "--cwd",
        help="Working directory for the session",
        hidden=True,
    ),
    backend_only: bool = typer.Option(
        False,
        "--backend-only",
        help="Run the structured backend host for the React terminal UI",
        hidden=True,
    ),
    task_worker: bool = typer.Option(
        False,
        "--task-worker",
        help="Run the stdin-driven headless worker loop used for background agent tasks",
        hidden=True,
    ),
) -> None:
    """Start an interactive session or run a single prompt."""
    if ctx.invoked_subcommand is not None:
        return

    import asyncio
    import logging

    if debug:
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
            stream=sys.stderr,
        )
        logging.getLogger("openharness").setLevel(logging.DEBUG)
    elif os.environ.get("OPENHARNESS_LOG_LEVEL"):
        lvl = getattr(logging, os.environ["OPENHARNESS_LOG_LEVEL"].upper(), logging.WARNING)
        logging.basicConfig(
            level=lvl, format="%(asctime)s [%(name)s] %(levelname)s %(message)s", stream=sys.stderr
        )

    if dangerously_skip_permissions:
        permission_mode = "full_auto"

    # Apply --theme override to settings
    if theme:
        from impact_vision.config.settings import load_settings, save_settings

        settings = load_settings()
        settings.theme = theme
        save_settings(settings)

    from impact_vision.ui.app import run_print_mode, run_repl, run_task_worker

    # Handle --continue and --resume flags
    if continue_session or resume is not None:
        from impact_vision.services.session_storage import (
            list_session_snapshots,
            load_session_by_id,
            load_session_snapshot,
        )

        session_data = None
        if continue_session:
            session_data = load_session_snapshot(cwd)
            if session_data is None:
                print("No previous session found in this directory.", file=sys.stderr)
                raise typer.Exit(1)
            print(f"Continuing session: {session_data.get('summary', '(untitled)')[:60]}")
        elif resume == "" or resume is None:
            # --resume with no value: show session picker
            sessions = list_session_snapshots(cwd, limit=10)
            if not sessions:
                print("No saved sessions found.", file=sys.stderr)
                raise typer.Exit(1)
            print("Saved sessions:")
            for i, s in enumerate(sessions, 1):
                print(
                    f"  {i}. [{s['session_id']}] {s.get('summary', '?')[:50]} ({s['message_count']} msgs)"
                )
            choice = typer.prompt("Enter session number or ID")
            try:
                idx = int(choice) - 1
                if 0 <= idx < len(sessions):
                    session_data = load_session_by_id(cwd, sessions[idx]["session_id"])
                else:
                    print("Invalid selection.", file=sys.stderr)
                    raise typer.Exit(1)
            except ValueError:
                session_data = load_session_by_id(cwd, choice)
            if session_data is None:
                print(f"Session not found: {choice}", file=sys.stderr)
                raise typer.Exit(1)
        else:
            session_data = load_session_by_id(cwd, resume)
            if session_data is None:
                print(f"Session not found: {resume}", file=sys.stderr)
                raise typer.Exit(1)

        # Pass restored session to the REPL
        asyncio.run(
            run_repl(
                prompt=None,
                cwd=cwd,
                model=session_data.get("model") or model,
                backend_only=backend_only,
                base_url=base_url,
                system_prompt=system_prompt,
                api_key=api_key,
                restore_messages=session_data.get("messages"),
                restore_tool_metadata=session_data.get("tool_metadata"),
                permission_mode=permission_mode,
                api_format=api_format,
            )
        )
        return

    if print_mode is not None:
        prompt = print_mode.strip()
        if not prompt:
            print(
                "Error: -p/--print requires a prompt value, e.g. -p 'your prompt'", file=sys.stderr
            )
            raise typer.Exit(1)
        asyncio.run(
            run_print_mode(
                prompt=prompt,
                output_format=output_format or "text",
                cwd=cwd,
                model=model,
                base_url=base_url,
                system_prompt=system_prompt,
                append_system_prompt=append_system_prompt,
                api_key=api_key,
                api_format=api_format,
                permission_mode=permission_mode,
                max_turns=max_turns,
            )
        )
        return

    if task_worker:
        asyncio.run(
            run_task_worker(
                cwd=cwd,
                model=model,
                max_turns=max_turns,
                base_url=base_url,
                system_prompt=system_prompt,
                api_key=api_key,
                api_format=api_format,
                permission_mode=permission_mode,
            )
        )
        return

    asyncio.run(
        run_repl(
            prompt=None,
            cwd=cwd,
            model=model,
            max_turns=max_turns,
            backend_only=backend_only,
            base_url=base_url,
            system_prompt=system_prompt,
            api_key=api_key,
            api_format=api_format,
            permission_mode=permission_mode,
        )
    )


@framework_app.command("sfdr2")
def framework_sfdr2_cmd(
    article: str = typer.Option("8", help="Current SFDR article: 6, 8, or 9"),
    holdings: Path = typer.Option(
        ..., exists=True, readable=True, help="JSON array of portfolio holdings"
    ),
    threshold: float = typer.Option(0.70, min=0.0, max=1.0),
) -> None:
    """Preview migration to the proposed SFDR 2.0 categories."""
    from impact_vision.impact.frameworks.sfdr_recast import PortfolioHolding, migrate_from_v1

    rows = [
        PortfolioHolding.model_validate(row)
        for row in json.loads(holdings.read_text(encoding="utf-8"))
    ]
    result = migrate_from_v1(article, rows)
    if threshold != 0.70:
        from impact_vision.impact.frameworks.sfdr_recast import SFDRv2Category, classify_sfdr_v2

        target_cat = (
            SFDRv2Category(result["suggested_category"])
            if result.get("suggested_category")
            else result["result"].category
        )
        result["result"] = classify_sfdr_v2(rows, target_cat, threshold)
        result["gaps"] = result["result"].gaps
    print(json.dumps(result, indent=2, default=str))


@framework_app.command("cn-disclosure")
def framework_cn_disclosure_cmd(
    listing_venue: str = typer.Option("sse_main"),
    index: list[str] = typer.Option([], "--index"),
    dual_listed_overseas: bool = typer.Option(False),
) -> None:
    """Determine SSE/SZSE sustainability-reporting obligation."""
    from impact_vision.impact.engagements.regulatory import classify_cn_disclosure

    print(json.dumps(classify_cn_disclosure(listing_venue, index, dual_listed_overseas), indent=2))


@framework_app.command("mandatory-gaps")
def framework_mandatory_gaps_cmd(
    standard: str = typer.Option("sse_g14"),
    covered: list[str] = typer.Option([], "--covered"),
) -> None:
    """Triage a partial, source-linked article index without a compliance score."""
    from impact_vision.impact.standards_registry import mandatory_gap_scan

    print(json.dumps(mandatory_gap_scan(standard, covered), indent=2))


@dd_app.command("disclosure")
def dd_disclosure_cmd(
    topic: str = typer.Argument("climate"),
    report: Path = typer.Option(..., exists=True, readable=True),
) -> None:
    """Analyze a report against a four-pillar disclosure checklist."""
    from impact_vision.impact.disclosure_checklist import analyze_disclosure
    from impact_vision.impact.pipeline import read_document

    print(json.dumps(analyze_disclosure(topic, read_document(report)), indent=2))
