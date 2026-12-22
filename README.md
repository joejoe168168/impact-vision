# Impact Vision

**Local-first impact due diligence for venture capital and impact investors.**
Screen a pitch deck or investment memo, trace claims to their sources, and
see what the investment committee (IC) still needs to verify.

![Decision report showing the verdict, key figures, and open evidence requests](docs/images/report-overview.png)

[Sample gallery](demo/index.html) · [Fund-manager guide](docs/fund-manager-guide.md) · [Reporting guide](docs/reporting-guide.md) · [Release notes](CHANGELOG.md)

## Quick start

Requires **Python 3.11+** and Git. No model API key is needed for the demo or
deck screening. From a terminal:

```text
git clone https://github.com/joejoe168168/impact-vision.git
cd impact-vision
python -m venv .venv
```

Activate the environment:

- **Windows (PowerShell):** `.\.venv\Scripts\Activate.ps1`
- **macOS or Linux:** `source .venv/bin/activate`

Then install and run:

```text
python -m pip install -e .
impact-vision demo
impact-vision assess deck.pdf --open
```

The demo uses three fictional decks. Use `impact-vision demo --no-open` on a
machine without a browser. If activation or the command fails, see
[installation troubleshooting](docs/install-troubleshooting.md).

## Assess a deal

1. **Start with a deck or memo.** Use PDF, DOCX, PPTX, text, or Markdown.
   Add a CSV or XLSX KPI sheet to support or challenge the claims:
   `impact-vision assess deck.pdf kpis.xlsx`.
2. **Review the evidence.** The assessment flags unsupported claims, maps
   relevant figures to IRIS+ and the UN Sustainable Development Goals, scores
   the Five Dimensions of Impact, and prioritizes diligence questions.
3. **Record what needs follow-up.** Use the evidence request register to
   collect replies and [review them offline](docs/reporting-guide.md#review-replies-offline).
   Review notes do not silently rewrite the source report or alter its scores.

Use `impact-vision compare a.pdf b.pdf` to review two assessments side by side.

### After you invest

- **Collect annual results** through a private form that queries unusual figures.
- **Report to limited partners (LPs):** `impact-vision portfolio lp-report --edition external`
  shows expected and actual impact, reasons for differences, negative impacts and restatements.
- **Track one company:** `impact-vision company indicators "Name"` shows every
  target and reported period.
- **Hear from customers:** `impact-vision survey report answers.csv` reports results
  with sample sizes and hides small groups.

See the [fund-manager guide](docs/fund-manager-guide.md) for the full workflow.

**Decision support only.** “Ready for IC” means ready for committee review,
not approval to invest. Modeled estimates depend on assumptions. Framework
checks and reviewer sign-off do not establish compliance, independent
assurance, or causation.

## Reports and sharing

| Audience | What the CLI writes |
| --- | --- |
| **Full / IC** | Decision report, IC memo and one-pager, due diligence report, technical report, and internal evidence and data files. The Office extra adds editable Word documents and an Excel workbook. |
| **LP / regulator** | The selected decision report only. Review it for sensitive evidence before sharing. |
| **Public** | A limited decision report with the company label and aggregate results, not raw claims. Check whether the company may be named. |

HTML is the default. Add the PDF extra for print output, and select a language
with `--lang en`, `--lang zh-HK`, or `--lang zh-CN`. Not all editable exports
have the same localization coverage.

```text
python -m pip install -e ".[pdf,office]"
python -m playwright install chromium
impact-vision assess deck.pdf --audience public --lang zh-HK --pdf -o public-copy/
```

**Use a fresh output folder for every audience.** Running an external edition
does not remove or redact files already in that folder. Console output and
saved company records are internal. For an internal handoff, run
`impact-vision verify-bundle` with the actual manifest path. The check compares
file hashes; it does not authenticate the author.

## Browser, dashboard, and integrations

```text
python -m pip install -e ".[web]"
impact-vision serve-web --open
```

In the browser, choose **Analyze a pitch deck** to screen locally, then
**Review evidence** to inspect the technical report. Preview the audience
edition before creating a signed share link. Anyone with the link can open
that edition until expiry or withdrawal. See the
[web walkthrough](docs/web-chat-guide.md) and
[team deployment guide](docs/team-deployment.md) before hosting for others.

| Interface | Start here |
| --- | --- |
| CLI | `impact-vision --help` or `impact-vision assess --help` |
| Portfolio dashboard | Install `.[dashboard]`, then run `impact-vision dashboard` |
| Optional conversational agent | Run `impact-vision setup` to select a provider. Hosted chat can send content to that provider; deck screening remains local by default. The terminal agent requires Node.js 24+. |
| Python, REST, and MCP | [Architecture and data flow](docs/architecture.md), [connectors](docs/connectors.md), [MCP client setup](docs/cursor-integration.md) |

## Frameworks & Standards

| Area | Selected coverage |
| --- | --- |
| Impact and evidence | IRIS+, UN SDGs, Five Dimensions of Impact, sector diligence, evidence-strength screening |
| ESG disclosure and private markets | ISSB, HKFRS S1/S2, ESRS, VSME, GRI, SASB, and a partial EDCI readiness preview |
| Regulatory readiness | SFDR, UK SDR, EU and Hong Kong taxonomies, and jurisdiction-specific checks |
| Climate and nature | Financed emissions (PCAF), selected SBTi readiness checks, CDP, TNFD, and climate scenarios |
| Impact management and assurance | Operating Principles for Impact Management (OPIM), ISO/UNDP 53001, Impact Frontiers, and assurance readiness |

Coverage varies by framework, edition, jurisdiction, and reporting period.
Check the module’s source notes and the original standard before relying on
a result. See the [tool reference](docs/reference/tools.md),
[diligence checklist](docs/dd-checklist.md),
[climate and lifecycle guide](docs/climate-and-lca.md), and
[methodology and calibration](docs/methodology/calibration-protocol.md).

### Agent Tools (48)

Every tool is registered once and exposed identically to the interactive
agent, web chat, REST API and MCP server. The full generated list, with each
tool's description and the counts quoted in these docs, is in
[docs/reference/tools.md](docs/reference/tools.md).

| Task area | Tools |
|-----------|-------|
| Start here / routing | `assess_deal`, `impact_advisor` |
| Pre-screen & core assessment | `pitch_deck_analyze`, `iris_catalog`, `sdg_mapper`, `five_dimension_assess`, `gap_analysis`, `impact_metric_recommender`, `impact_data_quality` |
| Due diligence & evidence | `dd_checklist`, `product_passport` |
| Risk & credibility | `greenwashing_detect` (incl. EU ECGT, UK FCA), `impact_risk_opportunity`, `exclusion_screening` |
| Frameworks & reporting | `framework_assess` (incl. ISO 53001, B Corp V2, Impact Frontiers, ISSA 5000, UK SDR, ASEAN Taxonomy (Version 3 screen), ISSB Nature/TNFD, PCAF, ICMA, VSME, EU/HK Taxonomy, SBTi, HKEX ESG Code, HKFRS S1/S2, SFDR 2.0), `esg_toolbox`, `cross_reference`, `impact_report`, `impact_valuation` |
| Decisions & deadlines | `decision_workflow`, `regulatory_calendar` |
| Portfolio | `portfolio_analyze`, `portfolio_query`, `pipeline`, `monitoring`, `trend_analysis` |
| Stakeholder voice & narrative | `stakeholder_voice`, `improvement_advisor`, `lp_narrative` |
| Evidence & assurance | `emission_factors`, `evidence_review`, `verification_workspace`, `exit_impact` |
| Lifecycle & climate | `lca_assessment`, `climate_scenario_risk` |
| Consultant engagements | `engagement_workspace`, `toc_builder`, `engagement_suite` |
| Frontier measurement & governance | `impact_quantifier`, `hrdd_assess`, `ai_governance`, `investee_portal` |
| Comparable, assured & connected | `contribution_tracker`, `carbon_credit_integrity`, `impact_linked_finance`, `dmrv_evidence`, `survey_delivery`, `ddq_responder` |

## Development

```text
python -m pip install -e ".[dev]"
python -m pytest tests/ -q
python scripts/check_repo_invariants.py
ruff check src/
```

See [architecture](docs/architecture.md) for code entry points and
[CHANGELOG.md](CHANGELOG.md) for release history.

## License

[MIT](LICENSE). Built on [OpenHarness](https://github.com/HKUDS/OpenHarness).
