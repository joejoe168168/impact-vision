# Impact Vision

**Open-source impact due diligence for VC and impact funds.** Screen a pitch
deck or investment memo, trace claims to evidence, and see what an investment
committee still needs to ask. Generate reports in English, 繁體中文 or 简体中文.
Deck screening runs locally on the machine hosting Impact Vision, without an API key.

**Read the result as decision support.** “Ready for IC” means ready for
committee review, not approval to invest. Modelled ranges depend on assumptions.
A framework screen or reviewer sign-off does not establish compliance,
certification, independent assurance or a causal effect.

Built on [OpenHarness](https://github.com/HKUDS/OpenHarness), with GIIN's IRIS+
catalogue, the UN SDGs, the 5 Dimensions of Impact and 30+ ESG, impact and
regulatory frameworks (ISO/UNDP 53001, B Lab V2, Impact Frontiers IPRN, ISSA 5000,
ISSB, HKFRS S1/S2, ESRS/VSME, SFDR, UK SDR, TCFD, SASB, GRI, PCAF, SBTi, EU/HK Taxonomy, TNFD, CDP, TISFD, 2X, SBTN). Release notes: [CHANGELOG.md](CHANGELOG.md) ·
methodology: [docs/methodology/calibration-protocol.md](docs/methodology/calibration-protocol.md).

![Decision-first impact report: verdict, headline numbers and what would change our mind](docs/images/report-overview.png)

## See it in 60 seconds

```bash
git clone https://github.com/joejoe168168/impact-vision.git && cd impact-vision
pip install -e .
impact-vision demo                     # three fictional sample decks → reports in your browser
impact-vision assess your_deck.pdf --open
```

No deck handy? Browse the fictional examples in [`demo/index.html`](demo/index.html).
To export PDFs, install the [PDF extra and Chromium](#1-install) first.

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/images/web-chat.png" alt="Browser chat UI with starter cards"><br><em><b>Browser chat</b> (<code>impact-vision serve-web</code>): <b>Analyze a pitch deck</b> works offline, no API key.</em></td>
<td width="50%"><img src="docs/images/report-glance.png" alt="SDG wheel and impact pathway"><br><em><b>Impact at a glance</b>: SDG wheel of material goals and the impact pathway from the deck's own claims.</em></td>
</tr>
<tr>
<td><img src="docs/images/web-report-viewer.png" alt="Report viewer with share link"><br><em><b>Report viewer</b> in the browser: switch edition, language and theme; <b>Share…</b> makes a signed read-only link.</em></td>
<td><img src="docs/images/portfolio-home.png" alt="Portfolio home"><br><em><b>Portfolio home</b>: pipeline by IC gate, 5D/SDG heat-map, SFDR/CSRD/SB 253 deadlines and evidence to review.</em></td>
</tr>
<tr>
<td><img src="docs/images/engagements.png" alt="Engagement view"><br><em><b>Engagements</b>: deliverables, checklist progress and what is overdue or due soon, saved across restarts.</em></td>
<td><img src="docs/images/report-sdg.png" alt="SDG alignment"><br><em><b>SDG alignment</b>: material goals only, scored from goal-specific evidence.</em></td>
</tr>
<tr>
<td><img src="docs/images/report-5d.png" alt="5 Dimensions with sector benchmark"><br><em><b>5 Dimensions</b> against the sector benchmark, with an evidence label per dimension.</em></td>
<td><img src="docs/images/report-evidence.png" alt="Evidence ledger"><br><em><b>Evidence ledger</b>: every claim with its NESTA level, verification signals and mapped IRIS+ metric.</em></td>
</tr>
<tr>
<td><img src="docs/images/report-pdf.png" alt="A4 PDF pages"><br><em><b>Print-ready PDF</b> (A4, page numbers) via <code>--pdf</code>.</em></td>
<td><img src="docs/images/report-zh-hk.png" alt="Traditional Chinese report"><br><em><b>繁體中文 / 简体中文</b> reports via <code>--lang zh-HK</code> or <code>zh-CN</code>.</em></td>
</tr>
<tr>
<td><img src="docs/images/report-dark.png" alt="Dark theme"><br><em><b>Dark mode</b>: follows the reader's system setting, with a validated palette.</em></td>
<td><img src="docs/images/report-greenwashing.png" alt="Greenwashing review"><br><em><b>Greenwashing review</b>: risk components against the finding threshold.</em></td>
</tr>
<tr>
<td><img src="docs/images/ic-memo.png" alt="IC memo"><br><em><b>IC memo</b> (HTML, PDF, Word) with the gate result and thesis fit.</em></td>
<td><img src="docs/images/dd-report.png" alt="DD questionnaire helper"><br><em><b>DD questionnaire helper</b>: risk-ranked areas and questions to send.</em></td>
</tr>
<tr>
<td><img src="docs/images/investee-portal.png" alt="Investee data portal"><br><em><b>Investee data portal</b>: an offline, single-file form for collecting data.</em></td>
<td><img src="docs/images/gallery.png" alt="Results gallery"><br><em><b>Results gallery</b> produced by <code>impact-vision demo</code>.</em></td>
</tr>
<tr>
<td><img src="docs/images/cli-assess.png" alt="impact-vision assess in a terminal"><br><em><b>One command, no API key</b>: <code>impact-vision assess deck.pdf</code> writes every deliverable.</em></td>
<td><img src="docs/images/report-mobile.png" alt="Report on a phone" width="45%"><br><em>Every report works on a <b>phone</b>.</em></td>
</tr>
</table>

## What it does

**Start with a pitch deck or memo** (PDF, DOCX, PPTX, text or Markdown).
Use the CLI, the browser's **Analyze a pitch deck** action or the
`assess_deal` agent tool. In the CLI, add CSV or XLSX metrics alongside a
document, for example `impact-vision assess deck.pdf kpis.xlsx`.

1. **Extract impact claims** and grade the evidence signals on a NESTA-inspired scale,
   spotting third-party verification, audits and controlled evaluations.
2. **Map the numbers to IRIS+ metrics** (787 in the catalogue), e.g.
   "920 tonnes CO2e avoided" → OI2764.
3. **Estimate expected impact with a range** (people reached × depth of
   change × duration, P10–P50–P90 by evidence level), then score the 5
   Dimensions of Impact and material SDGs.
4. **Run sector-specific impact due diligence** (122 questions from GIIN, PCV,
   Seraf, IMP and AFME) and list what to ask the founders.
5. **Review greenwashing risk** claim by claim.
6. **Give a verdict**: *Ready for IC*, *Evidence plan required* (with what to
   collect first) or *Fails thesis* — only for something found, never for
   missing data.
7. **Choose the report for the reader.** The default `full` and `ic` runs
   produce five internal HTML reports: the decision report, IC memo, IC
   one-pager, due diligence (DD) report and technical report. Add `--pdf` to
   print each one. The internal bundle also includes a figures CSV,
   an evidence request register and a JSON summary, plus an Excel workbook
   and editable Word memo and questionnaire when their dependencies are installed.

   The `lp`, `regulator` and `public` runs write only the selected decision
   report and its optional PDF. See [which report to send](docs/reporting-guide.md)
   for examples, language support and the limits of each edition.

   Check the methodology version and configuration hash before comparing
   reports. A change in the model can move the estimate even if the
   underlying company data has not changed.

> **Using Impact Vision in a fund?** The
> [fund-manager guide](docs/fund-manager-guide.md) starts with the no-code
> path, then the Python SDK. New to the jargon (5D, NESTA, OPIM, SFDR…)? See
> the [plain-language glossary](docs/glossary.md).

<details>
<summary><b>New to impact investing?</b> Key concepts</summary>

| Concept | What it means |
|---------|---------------|
| **IRIS+** | GIIN's "GAAP for impact": about 787 standard metrics for social and environmental outcomes |
| **SDGs** | The 17 UN Sustainable Development Goals and their 169 targets |
| **5 Dimensions** | What outcome, Who benefits, How much, Contribution (would it happen anyway?), Risk |
| **Impact DD** | Due diligence on whether an investment will actually create the claimed impact |
| **ESG** | Environmental, social and governance risk frameworks (SASB, GRI, TCFD, SFDR, EDCI, ISSB, ESRS…) |
| **NESTA evidence** | Five levels of evidence strength: 1 = narrative … 5 = rigorous evaluation |

</details>

## Quick Start

### 1. Install

You need **Python 3.11+** and Git. Node.js 24+ is needed only for the
interactive terminal agent.

```bash
git clone https://github.com/joejoe168168/impact-vision.git && cd impact-vision
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .                                       # core assessment and HTML reports
```

The core install (`pip install -e .`) runs `demo`, `assess`, the reports and
the agent. Extras add the other surfaces: `[web]` (browser chat + REST API),
`[dashboard]` (Streamlit), `[office]` (Word/PowerPoint), `[tui]` and `[all]`.
For PDF output use `pip install -e ".[pdf]"` followed by
`playwright install chromium`. Neither `[all]` nor `[dev]` installs the PDF extra. If
`impact-vision` isn't found, see
[install troubleshooting](docs/install-troubleshooting.md) or use
`python -m impact_vision`.

### 2. Try it without an API key

```bash
impact-vision demo                                     # sample decks → reports + gallery
impact-vision assess deck.pdf --open                   # your own deck or memo
impact-vision assess memo.pdf --sector agriculture --audience lp --lang zh-HK --pdf -o reports/
impact-vision compare a.pdf b.pdf                      # deals side by side: ranges, evidence, verdict; no winner
impact-vision catalog search "climate"                 # 787 IRIS+ metrics, bundled
impact-vision framework xref OI4112                    # metric across frameworks
impact-vision dd analyze memo.txt --sector energy      # DD coverage for a document
```

To keep an assessment on the company record, use
`impact-vision assess deck.pdf --save --stage ic_review --period 2026`.
With `--save`, the stage is a pipeline step. Without it, `--stage` describes
funding maturity, such as `seed`. Filing a new forecast for an invested
company does not count as an actual result. Use annual monitoring for that.

For a real fund mandate, pass `--thesis fund.yaml` and include a KPI sheet
with the relevant annual evidence. See
[which worker-safety limits the screen can check](docs/reporting-guide.md#fund-policy-checks).

Use [offline evidence review](docs/reporting-guide.md#review-replies-offline)
to compare returned answers and record review notes without changing the
assessment. In the browser, **Review evidence** opens the technical report.

### 3. Connect a model for the AI agent (optional)

The CLI `assess` command and browser **Analyze a pitch deck** use local
claim extraction even if an API key is configured. Conversational chat
can send content to its selected provider. For Python integrations, see
the [data flow and extraction settings](docs/architecture.md#data-flow).

```bash
impact-vision setup                                    # provider wizard; keys stay local
```

| Provider | Setup choice | Best for |
|----------|--------------|----------|
| Anthropic | Anthropic-Compatible API (Claude Sonnet 5.5 by default) | Highest-quality impact analysis |
| OpenAI, OpenRouter, DeepSeek, Qwen, Gemini, Kimi, Mistral, xAI, Groq, Together | Pre-filled profile: just paste a key | Hosted models; OpenRouter reaches most of them with one key |
| Your own server | Custom endpoint (OpenAI-compatible) | vLLM, LiteLLM, LM Studio, an internal gateway |
| Ollama | Ollama profile, or `impact-vision ollama-setup --model llama3.2` | Local, private, offline (no key) |

Pick a model with reliable tool calling.

### 4. Chat in the browser or the terminal

```bash
pip install -e ".[web]" && impact-vision serve-web     # http://127.0.0.1:8787
impact-vision                                          # terminal agent (Node.js 24+)
```

Try: *"Screen this pitch deck: ./deck.pdf"*, *"What SDGs does a solar energy
company align with?"* or *"Draft the LP edition of the report for assessment 3."*

### 5. Update the IRIS+ Catalog (optional)

All 787 IRIS+ 5.3c metrics are already bundled and work out of the box. If GIIN releases a newer version of the catalog:

1. Download the new Excel file from [GIIN IRIS+](https://iris.thegiin.org/) (free registration)
2. Place it in `data/raw/`
3. Run:

```bash
impact-vision catalog load    # Parse Excel into JSON cache
impact-vision catalog stats   # Verify metric count
```

### 6. Launch the dashboard (optional)

```bash
pip install -e ".[dashboard]"   # already included in [dev]
impact-vision dashboard
```

Opens the six-tab dashboard at http://localhost:8501. `iv` is shorthand for
`impact-vision`; see the [CLI Reference](#cli-reference) for all subcommands.

## Usage

Impact Vision ships **48 impact agent tools** covering screening, diligence,
monitoring, reporting, assurance, and exit. Paste the examples below into the
agent or the web chat UI; `impact_advisor` routes unfamiliar requests.

### Analyzing a Pitch Deck

```
> Screen this pitch deck: /path/to/pitch_deck.pdf
```

The agent calls `assess_deal`, which runs the whole screen in one step. That
covers claims and evidence, IRIS+ mapping, 5D, SDGs, gaps, sector DD coverage,
greenwashing and the IC gate. It returns the verdict plus an `assessment_id`
that other tools reuse, so follow-ups don't re-type the company:

```
> Write the LP edition of the report for assessment 3, in Traditional Chinese
> Review greenwashing risk claim by claim for assessment 3
> Draft a Theory of Change for the company and link it to IRIS+ metrics
> Which DD questions should we send the founders first?
```

### ESG Toolbox

Use the unified ESG toolbox when you need practical support across
disclosure standards, ESG ratings, export compliance, supplier audits,
sustainable finance, water stewardship, responsible mining, and carbon
accounting. Module knowledge tracks current regulatory milestones
(CBAM Omnibus definitive period, EUDR 2026/27 application dates,
post-Omnibus CSRD/CSDDD thresholds, EU Battery Regulation timeline,
SBTi V2 transition, CDP 2026 cycle, SMETA 7.0, AWS Standard V3.0).

The `esg_toolbox` agent tool supports `list`, `search`, `get`, `methodology`,
`checklist`, `assess`, `crosswalk`, `source_profile`, `recommend`, `workflow`,
and `input_plan` actions. These cover module discovery, evidence planning,
readiness scoring, framework crosswalks, source inspection, and next-question
generation.

The toolbox routes to existing tools where a dedicated implementation exists
(frameworks, HRDD, product passports, verification, regulatory calendars, and
emission factors). It reuses uploaded documents, company profiles, metrics,
product codes, and supplier context; `recommend` selects the best-fit modules
and `input_plan` asks only for unresolved fields.

### Catalog, DD & Scoring

```
# IRIS+ catalog
> Search for IRIS+ metrics related to financial inclusion
> Show me metrics mapped to SDG 7 (Clean Energy)
> Get details for metric OI1479

# DD checklist
> Show me the full impact DD checklist
> Analyze this document against the DD checklist: /path/to/memo.pdf

# SDG alignment + 5 Dimensions
> Map BrightPath Finance to SDG goals. They report metrics PI4060, OI8869, OI6213...
> Score this company on the 5 Dimensions of Impact
> What are the gaps in the "Contribution" dimension?

# Cross-framework lookup
> Look up cross-references for IRIS+ metric OI4112
> What's the GRI equivalent of SFDR PAI indicator #1?
```

### Generating Reports

```
> Generate the IC edition of the impact report for BrightPath Finance as PDF
> Export the assessment as XLSX for our LP report
```

The full and IC decision reports open with a verdict (Ready for IC / Evidence
plan required / Fails thesis) with its reasons, four headline tiles and *what
would change our mind*. Then come:
- **Expected impact**: P10–P50–P90 per outcome and what drives the range;
- **Impact at a glance**: SDG wheel and impact pathway;
- the **5 Dimensions** against sector benchmarks and the **material SDGs**;
- an **evidence ledger** of every claim and metric;
- the **greenwashing review**, risks and a de-duplicated **action plan**;
- methodology and a glossary.

**Choose the audience before sharing.** LP and regulator editions can include
detailed evidence. The public edition shows a company label and aggregate
scores, not raw claims. Check whether the company may be named. Use a new
folder for each audience: earlier files in a reused folder remain private
and are not removed. Console output and saved company records are internal.

```bash
impact-vision assess deck.pdf --audience public --lang zh-HK -o public-copy/
```

The [reporting guide](docs/reporting-guide.md) explains how to check the
evidence behind a number, select a file and review it before sending.

**Checking an internal handoff?** For offline `full` or `ic` bundles, run
`impact-vision verify-bundle path/to/company_manifest.json` with the actual
manifest filename. It compares listed files with unsigned SHA-256 checksums,
not an author's signature. Edit a copy of `*_evidence_requests.csv` outside
the output folder so a new run does not overwrite your notes.

The decision report works offline and supports dark mode. For A4 PDFs
with page numbers, install the PDF extra and use `--pdf`.

### Improving Scores Through Q&A

```
> Help me improve my impact scores for this pig farm
> Ask me questions to strengthen the assessment
```

The agent identifies your weakest dimensions, asks targeted questions
("How many direct beneficiaries?", "Do you track emissions?"), maps your
answers to IRIS+ metrics, and re-runs the assessment to show exactly how
each answer improved the score.

### ESG Frameworks, Theory of Change & Compliance

```
# Multi-framework assessment
> Scan this company against all ESG frameworks
> What are the material SASB topics for a fintech company?
> Assess TCFD / ISSB S1+S2 / EU CSRD-ESRS readiness for our disclosures
> Classify our fund under SFDR Article 6/8/9
> Preview our SFDR 2.0 category (Sustainable / Transition / ESG Basics)

# Theory of Change
> Assess our fund's ToC against RS Group's Blended Value principles and the GIIN checklist
> Help me develop a Theory of Change for our microfinance investment

# Greenwashing & compliance
> Run a greenwashing check on this pitch deck
> Assess EU green-claims (ECGT) and UK FCA Anti-Greenwashing Rule alignment
> Compute the Green Authenticity Index and Cheap Talk Index for this report

# Verification & product passport
> Check our readiness for IFC OPIM verification
> Import Digital Product Passport data and map it to IRIS+/ESRS metrics
```

### LP DDQ Export & Portfolio Batch Analysis

```
> Generate an ILPA DDQ response for BrightPath Finance
> Export EDCI annual survey as XLSX: output_path="edci_survey.xlsx"
> Analyze this portfolio CSV file: examples/sample_portfolio.csv
> Run portfolio roll-up with fund-level 5D scores and generate an LP report
> Show impact attribution by sector and geography
```

### Pipeline, Monitoring & Guided Assessment

```
> Add EcoFinance to the pipeline at screening stage
> Transition EcoFinance to DD in progress with rationale "Strong SDG alignment"
> Set quarterly monitoring for EcoFinance and record metric PI4060 = 15000
> Check alerts for our portfolio and run a full re-assessment for EcoFinance
> Start a screening assessment for BrightPath Finance — what's the next step?
```

### Climate Accounting (Scope 1/2/3 + PCAF)

The carbon calculator supports an entity workflow with revenue-based
intensity, Scope 2 certificate adjustments, manufacturing Scope 3 activity
methods, and three-year comparable emissions. Results retain factor
provenance and verification metadata in the Impact Vision output.

```
> Calculate a Scope 1/2 GHG inventory from this fuel + electricity data
> Run the entity carbon calculator with revenue intensity and valid I-REC coverage
> Estimate Scope 3 from purchased-goods spend, T&D losses, freight tonne-km, and waste
> Compare Scope 1/2/3 totals across the last three reporting years
> Apply emission factor catalog v2 with uncertainty bands
> Run PCAF financed-emissions attribution for the loan book
> Check SBTi 1.5 °C alignment
```

Lifecycle assessment (`lca_assessment`) — goal and scope, inventory, hotspots,
sensitivity and life-cycle-management plans — is covered in
[docs/climate-and-lca.md](docs/climate-and-lca.md).

### Evidence, assurance & LP questions

```
# Stakeholder voice
> Build a Lean Data survey template for smallholder farmers in Kenya
> Register GDPR-compliant consent records and link feedback to outcome claims

# AI extraction review + verification
> Auto-approve claims above 0.85 confidence that cite audited sources
> Open a verification workspace for the assurer and share only approved evidence

# LP narrative + Q&A (verified data only)
> Generate an LP quarterly narrative for the Inclusive Finance fund
> Answer LP question "what % of beneficiaries are women" using only approved data

# Portfolio natural-language query
> What was the average CO2e intensity across the climate portfolio last year?
> Top 5 companies by beneficiary reach, verified data only

# Exit impact (OPIM Principle 8)
> Score exit-impact durability for Solar Co and build a 12-month exit impact plan
```

### Consultant engagements

The v4 engagement suite is a single tool (`engagement_suite`) that covers
scoping, data rooms, ToC/KPI design, reporting studios, training, public
website output, and the three-pillar assurance bundle.

```
> Create an engagement workspace for "Acme Solar Advisory Q2" at scoping stage
> Build a proposal with a fixed-fee rate card and send it for client signature
> Design a Theory of Change + KPI tree and validate it against IRIS+
> Build a client data room, score completeness, and issue coaching cards
> Move the draft report from "in_review" to "published" and log the state change
> Issue a readiness badge once training modules + diagnostic are complete
> Sign the final assurance bundle (evidence graph + audit trail + workspace) with HMAC
```

### Single-Prompt Mode

For CI/CD or scripting:

```bash
impact-vision -p "Search IRIS+ catalog for climate-related metrics"
```

## CLI Reference

`impact-vision` (or the `iv` shorthand) exposes seven top-level
subcommand groups, two quickstart commands and four service commands. Run any command with
`--help` for full flags.

```bash
impact-vision demo [--deck pig-farm|solar|microfinance|all] [--no-open]   # no-key quickstart
impact-vision assess deck.pdf [--sector S] [--audience full|ic|lp|regulator|public] [--thesis fund.yaml] [--lang zh-HK|zh-CN] [-o DIR] [--json] [--open] [--pdf]
impact-vision compare a.pdf b.pdf [c.pdf] [-o DIR] [--json]   # comparison.html/.json; no composite, no winner; per-US$1m when the deck states its raise

# Interactive agent
impact-vision                              # Start interactive agent session
impact-vision -p "your prompt"             # Single prompt, then exit
impact-vision --model opus                 # Use a specific model

# Provider / auth setup
impact-vision setup                        # Interactive provider wizard (OpenRouter/Claude/OpenAI/Ollama)
impact-vision ollama-setup --model llama3.2
impact-vision provider list | use | add | edit | remove
impact-vision auth   login | status | logout | switch | copilot-login | codex-login | claude-login

# IRIS+ catalog
impact-vision catalog load [EXCEL_PATH] [--force]
impact-vision catalog stats
impact-vision catalog search "climate"

# ESG / sustainability frameworks & longitudinal diff
impact-vision framework list | scan "company description" | assess iso_53001 report.pdf | xref OI4112 | hkfrs-s1 report.pdf | hkfrs-s2 report.pdf | hk-pack report.pdf | hkex-esg report.pdf
impact-vision diff older_deck.pdf newer_deck.pdf         # Longitudinal P50, evidence & claim diff (IDs or files)

# Due-diligence checklist (122 questions / 34 categories)
impact-vision dd list [--category "What (Outcomes)"] · dd categories
impact-vision dd analyze "text or /path/to/doc.txt"
impact-vision monitoring request "SunPath" --period 2026 --email cfo@… | list | remind   # annual results
impact-vision connect docs folder|gdrive|sharepoint [--assess] · connect deals affinity|dealcloud  # docs/connectors.md
impact-vision calibrate packet|analyze · eval agents --model claude-api:claude-sonnet-5-5   # docs/methodology/calibration-protocol.md

# Service surfaces
impact-vision serve-mcp                                  # MCP server (stdio)
impact-vision serve-mcp --transport http --port 8765     # MCP over HTTP (token auth)
impact-vision serve-web                                  # Chat UI + tool console + REST API (http://127.0.0.1:8787)
impact-vision dashboard [--port 8501]                    # Streamlit portfolio dashboard ([dashboard] extra)

# Developer utilities
impact-vision mcp      list | add | remove | token       # MCP server configs + tokens
impact-vision plugin   list | install | uninstall | enable | disable   # Manage entry-point plug-ins
impact-vision cron     start | stop | status | list | toggle | history | logs   # Cron scheduler
```

## Architecture

Start with [the architecture guide](docs/architecture.md) for the assessment
workflow, scoring dependencies, storage layout and permission boundaries.

| If you're changing… | Start here |
|---|---|
| How a deck becomes a report | [Document pipeline](src/impact_vision/impact/pipeline.py) and [Python SDK](src/impact_vision/impact/sdk.py) |
| Evidence, estimates and the IC gate | [Expected impact](src/impact_vision/impact/expected_impact.py) and [versioned parameters](data/methodology/) |
| Monitoring and LP comparisons | [Company record](src/impact_vision/impact/company_record.py) and [annual monitoring](src/impact_vision/impact/annual_monitoring.py) |
| Browser, REST API and terminal | [Web application](src/impact_vision/web/), [gateway](src/impact_vision/api_gateway/) and [terminal client](frontend/terminal/) |
| Frameworks and agent integrations | [Framework modules](src/impact_vision/impact/frameworks/), [tool reference](docs/reference/tools.md) and [connectors](docs/connectors.md) |
| Report content and audience rules | [Reporting guide](docs/reporting-guide.md), [decision report](src/impact_vision/impact/report_templates/decision_report.py) and [exports](src/impact_vision/impact/exports.py) |

## DD Checklist

**122 questions** across **34 categories** (18 core, 15 sector sets, SDG),
drawn from the GIIN Impact Toolkit, Pacific Community Ventures, Seraf, the
Impact Management Project and AFME/OECD ESG due diligence. Each answered question
is graded on the NESTA standards of evidence (1 = narrative … 5 = rigorous
evaluation). Only the company's own sector set is applied. Full category
tables: [docs/dd-checklist.md](docs/dd-checklist.md).

## Frameworks & Standards

This table describes the project's screening coverage. Confirm the applicable
jurisdiction, reporting period and current requirements against the original
standard before relying on a result. See the [tool reference](docs/reference/tools.md)
for available checks and the `cross_reference` module (61 concept mappings).

| Category | Framework | Coverage |
|----------|-----------|----------|
| **Core taxonomy** | GIIN IRIS+ 5.3c | ~787 metrics, SDG mappings, 5-Dimension tags |
| | UN SDGs | 17 Goals, 169 Targets |
| | Impact DD Checklist | 122 questions / 34 categories (GIIN, PCV, Seraf, IMP, AFME + 15 sectors) with NESTA evidence (1-5) |
| | Sector Benchmarks | 18 sectors (GIIN survey data) with aggregated 5D scores and coverage |
| | Cross-Reference Mapping | 61 concepts mapped across IRIS+/GRI/EDCI/SFDR PAI/SASB/TCFD/ESRS/ISSB/PCAF/SBTi/TNFD/CDP/EU Taxonomy |
| **ESG disclosure** | SASB | 17 industries, 77+ material topics |
| | GRI | 34 standards (Universal + Topic), 120+ disclosures; GRI 101 Biodiversity 2024 (from 2026); [GRI 102](https://www.globalreporting.org/pdf.ashx?id=29514) and [GRI 103](https://www.globalreporting.org/publications/documents/english/gri-103-energy-2025/) apply to reports and other materials published from 1 January 2027 |
| | TCFD / IFRS S2 | 4 pillars, 11 disclosures, scenario analysis, Scope 1/2/3 |
| | EDCI | 2026 PE/VC KPI fields, including non-core cybersecurity testing |
| | UNPRI | 6 Principles, 27 actions |
| | Theory of Change | RS Group 8 Blended Value Principles + GIIN 8-step ToC Checklist |
| | ISSB IFRS S1 | General sustainability disclosure (4 pillars); HKFRS S1 gap check of a report, ¶-referenced, en / zh-HK (v0.19) |
| | ISSB IFRS S2 · HKFRS S2 | Climate-related disclosures + 2025 targeted amendments (effective 2027-01-01); bilingual HKFRS S2 climate gap check (`en` / `zh-HK`) and unified `hk_pack` (v0.21) |
| | EU CSRD / ESRS | 11 standards, double-materiality; revised ESRS (Delegated Reg 2026/1563, mandatory FY2027) with date-aware legal status |
| | EFRAG VSME | Voluntary SME standard (Delegated Reg 2026/1560): Basic B1-B11 + Comprehensive C1-C9, investee template, value-chain cap enforced on data requests |
| | 2X Criteria | Gender-lens investing standard (6 dimensions + governance/GBVH minimum requirements) |
| | TISFD (beta) | Inequality & Social-related Financial Disclosures readiness: 4 pillars, 13 disclosures, GRI/ESRS crosswalk |
| **Regulatory** | SFDR | 14 mandatory + 9 optional PAI indicators, Article 6/8/9 classification, deadline scheduler |
| | SFDR 2.0 preview | Sustainable / Transition / ESG Basics preview (Commission, Council, Parliament or 2026-11-19 provisional agreement; 70% threshold, >=20% Taxonomy CapEx floor for fossil transition holdings, naming gate & professional AIF opt-out; proposed law, ~2029) |
| | EU Omnibus I scope | CSRD/CSDDD in-scope decision tree (employee + turnover thresholds, FY2025-26 pause, VSME fallback) |
| | CSDDD / HRDD | UNGP + OECD 6-step value-chain human-rights due diligence (salience ranking, grievance score, remediation tracker, readiness band) |
| | EU Taxonomy | 6 environmental objectives, DNSH + Minimum Safeguards; [(EU) 2026/73](https://eur-lex.europa.eu/eli/reg_del/2026/73/oj), optional below-10% test per KPI for non-financial undertakings with separate OpEx conditions; `framework_assess` `eu_taxonomy` |
| | UK FCA SDR & Anti-Greenwashing | Fair/clear/not-misleading check + PS23/16 *Sustainability Impact* label (≥70% qualifying assets, ToC, investor contribution, `ESG 4.3.2R` `"impact"` naming guard) & BlueMark Fund ID 4-pillar rating (v0.21) |
| | EU green claims (ECGT 2024/825) | Likely ECGT/UCPD breaches (generic claims, offset-based neutrality, unplanned future claims) in `greenwashing_detect`; shelved-GCD tests as best practice |
| | HKEX ESG Code · Hong Kong Taxonomy | Appendix C2 gap check of a report: Part B, Part C A1–A3 / B1–B8 KPIs (met, explained or silent), Part D climate by issuer type, en / zh-HK. HKMA Taxonomy: eligibility candidates from text + alignment % (Phase 1 / 2A; 2B flagged as consultation) |
| | UK SRS (FCA PS26/19) | Listed-issuer comply-or-explain obligation from 2027 in the UK jurisdiction profile |
| | EU Digital Product Passport (ESPR) | Import + map to IRIS+/ESRS/SDG |
| | Per-jurisdiction packs | EU-SFDR, EU-CSRD, EU-CSDDD, UK-FCA-SDR, US-SEC-ESG, HK-HKEX-ESG, AU-AASB-S2, ISSB-global; deadline calendars for 10 jurisdictions incl. Hong Kong; China profile with the MoF Basic and Climate No. 1 (Trial) standards (v0.19) |
| | ASEAN Taxonomy v3 · MAS SAT | Green / Amber (Transition) / Red traffic-light screen across 8 regional activities + MAS TRACTION Transition Credits integrity check for managed early coal phase-outs (v0.21) |
| **Climate & nature** | PCAF | Financed-emissions attribution, sector defaults, weighted data quality; Dec-2025 Part A update (10 asset classes; `framework_assess` `pcaf`) (v0.21) |
| | SBTi (Corporate & FINZ for Funds) | Corporate 1.5 °C / Net-Zero (`sbti`; V1.3.1 & V2.0 window) + **SBTi FINZ V1.0** for PE & impact funds (`sbti_finz`; ≥25% + board boundary, 24m grace, fossil halt, 2030/2050) (v0.21) |
| | ISSB Nature ED · TNFD v1 LEAP | Oct 2026 ISSB Practice Statement 1 Exposure Draft + 14 TNFD disclosures, 4 LEAP steps, FPIC (`G.C`) & GBF Target 15 (`framework_assess` `tnfd` / `issb_nature`) (v0.21) |
| | CDP | Climate / water / forests questionnaire intake + readiness screen (`framework_assess`) |
| | GHG Protocol · PACM Art 6.4 & CCPs | Scope 1/2 inventory (Scope 3 via PCAF) with versioned factor catalog + Paris Agreement Article 6.4 (`6.4ERs` CA / 2% OMGE / 5% SOP) & ICVCM CCP credit screen (v0.21) |
| | NGFS scenarios | Physical/transition portfolio exposure across 7 NGFS pathways + illustrative value-at-risk |
| **Impact management** | ISO/UNDP 53001:2026 · UNDP SDG Impact | Certifiable SDG Management System Standard (Clauses 4–10 PDCA + Strategy, Management Approach, Transparency & Governance pillars) (v0.21) |
| | B Lab Standards V2 (Version 7) | Foundation Requirements + non-compensatory pass/fail minimums across all 7 Mandatory Impact Topics, scaled by size tier (v0.21) |
| | Impact Frontiers IPRN · GIIN COMPASS | [IPRN V1](https://impactreporting.org/what-to-report/) has six content sections including optional independent review. Our five local groups measure cue coverage, not conformance. [GIIN COMPASS](https://thegiin.org/publication/research/compass-the-methodology-for-comparing-and-assessing-impact/) is a reference: `giin_compass` returns local period change, linear pace and attributed change per USD 1 million, not the [official calculations](https://s3.amazonaws.com/giin-web-assets/giin/assets/publication/research/compass-methodology-for-service-providers.pdf#page=21). |
| | ICMA Harmonised Impact · SLBP | GSS+ Use-of-Proceeds 4 pillars, Green Enabling safeguards, Harmonised Impact Reporting (pro-rata & ex-ante/ex-post) & SLBP/SLLP 5-component check + Convergence 4Cs Catalytic Capital Stack designer (v0.21) |
| | IFC OPIM | 9-principle verification readiness + Principle 8 exit-impact |
| | SROI | Deadweight / attribution / displacement / drop-off adjustments |
| | MOI + Impact-adjusted IRR | Newton-Raphson, optional shadow price |
| | IFVI / VBA monetary valuation | Value-factor catalogue → net monetary impact, benefit/cost ratio, impact multiple of money |
| | Welfare quantifier (QALYs) | breadth × depth × theme × geography → QALYs / lives improved + cost-per-QALY + portfolio roll-up |
| | Impact Target Setter | Context-driven conservative/base/stretch IRIS+/SDG target ranges from theme × geography × capital |
| | LCA / LCSA | Goal/scope, inventory, impact hotspots, sensitivity, lifecycle cost/social dimensions, and management-plan readiness |
| **Greenwashing & NLP** | Standard greenwashing scoring | Vague-language + quantitative-evidence checks |
| | Green Authenticity Index (GAI) | Ratio of substantive to vague claims |
| | Cheap Talk Index (CTI) | Forward-looking vs. evidenced statements |
| | Per-claim explainable reviewer | `concrete` / `mixed` / `vague` / `buzzword_only` classification + severity |
| **Assurance** | ISSA 5000 / HKSSA 5000 · ISAE 3000 / AA1000 | 8-domain ISSA 5000 limited & reasonable assurance readiness screen (effective 2026-12-15) + management-assertion, subject-matter & evidence pack (v0.21) |
| | SOC 2 Type II / ISO 27001 | Starter control set with readiness report |
| | Verification workspace | Finding lifecycle + threaded comments (v0.15.0) |
| | 3-pillar assurance bundle | HMAC-signed evidence graph + audit trail + workspace (v4) |
| | AI governance (EU AI Act) | Model card + data lineage + human-oversight log + risk classification & obligations; Art 50 AI/automation disclosure stamped on every report, memo and export; named reviewer sign-off in the report and its machine-readable marking (v0.19) |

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
| Frameworks & reporting | `framework_assess` (incl. ISO 53001, B Corp V2, Impact Frontiers, ISSA 5000, UK SDR, ASEAN v3, ISSB Nature/TNFD, PCAF, ICMA, VSME, EU/HK Taxonomy, SBTi, HKEX ESG Code, HKFRS S1/S2, SFDR 2.0), `esg_toolbox`, `cross_reference`, `impact_report`, `impact_valuation` |
| Decisions & deadlines | `decision_workflow`, `regulatory_calendar` |
| Portfolio | `portfolio_analyze`, `portfolio_query`, `pipeline`, `monitoring`, `trend_analysis` |
| Stakeholder voice & narrative | `stakeholder_voice`, `improvement_advisor`, `lp_narrative` |
| Evidence & assurance | `emission_factors`, `evidence_review`, `verification_workspace`, `exit_impact` |
| Lifecycle & climate | `lca_assessment`, `climate_scenario_risk` |
| Consultant engagements | `engagement_workspace`, `toc_builder`, `engagement_suite` |
| Frontier measurement & governance | `impact_quantifier`, `hrdd_assess`, `ai_governance`, `investee_portal` |
| Comparable, assured & connected | `contribution_tracker`, `carbon_credit_integrity`, `impact_linked_finance`, `dmrv_evidence`, `survey_delivery`, `ddq_responder` |

## Streamlit Dashboard

For a curated visual workflow, run:

```bash
streamlit run src/impact_vision/dashboard/app.py
```

The six tabs cover company assessment, IRIS+, DD, framework scans, the ESG
toolbox, and portfolio analysis.

## Web Interface

One command serves a browser chat UI, the tool console and the REST API on a
single port:

```bash
impact-vision serve-web --open        # http://127.0.0.1:8787
```

| URL | Surface |
|-----|---------|
| `/` | **Chat UI** — ChatGPT-style conversation with the full agent |
| `/console` | **Tool console** — a form for every impact tool, generated from its schema |
| `/shared/…` | **Read-only shared report** — signed, expiring link; no login needed |
| `/docs` | OpenAPI explorer |
| `/api/v1/*` | REST gateway |

**No API key needed to start:** click **Analyze a pitch deck** (or drop a
PDF/Word/Markdown file on the welcome screen). Choose **View report** to
open the decision report full-screen
with audience (full / IC / LP / regulator / public), language (English /
繁體中文 / 简体中文) and theme switches, plus downloads (IC memo, Word, Excel,
CSV). **Share…** creates a signed read-only link. Anyone with the link can
open its edition until expiry or withdrawal. Revoke one link in the viewer
or delete the report to invalidate all its links. If you host the app for
others, review [team deployment](docs/team-deployment.md) first.

The chat UI runs the same agent as the CLI (tools, skills, permissions) with
streaming replies, tool cards, uploads, a **Companies** tab (stage, expected
vs actual, IC approvals) and provider settings (Claude, OpenAI, OpenRouter,
DeepSeek, Ollama or any compatible endpoint). No build step, no CDN.

**→ Full walkthrough: [`docs/web-chat-guide.md`](docs/web-chat-guide.md)**

## Development

```bash
# Install with dev dependencies
pip install -e ".[dev]"

# Run the test suite
python -m pytest tests/ -v

# Include the local Chromium checks used in the report-qa CI job
pip install -e ".[dev,pdf]" axe-playwright-python
python -m playwright install chromium
python -m pytest tests/visual tests/test_web_chat_browser.py -q

# Focused subsets
python -m pytest tests/test_impact.py -v                    # engine + frameworks
python -m pytest tests/test_v4_tracks_3_to_10.py -v         # v4 engagement suite

# Import smoke checks (verifies all package exports work)
python scripts/check_imports.py --all

# Lint
ruff check src/

# v6 data-quality and lifecycle checks
python -m pytest tests/test_quality_review_v6.py tests/test_lca.py tests/test_climate_accounting.py -v
```

GitHub Actions runs import smoke, full tests, and ruff on every push/PR.

## MCP Server (Use with Claude, Cursor, VS Code)

Impact Vision can run as an **MCP server**, exposing every impact tool
(generated from the tool registry, with real typed schemas), a **prompt per
playbook** (`deal_screening`, `lp_reporting`, `regulatory_compliance`, …)
and 5 read-only resources to any MCP-compatible AI client.

```bash
impact-vision serve-mcp                               # stdio (desktop clients)
impact-vision mcp token create ci-bot --scope assess  # prints a bearer token once
impact-vision serve-mcp --transport http --port 8765  # remote clients, authenticated
```

Use stdio for local desktop clients such as Claude Desktop, Cursor, and
VS Code. Use `--transport http` for remote clients: stateless Streamable
HTTP at `/mcp` with bearer tokens, per-tool scopes (`read` / `assess` /
`write` / `files` / `admin`) and every call written to the audit trail.

### Client setup

For Cursor or VS Code, add the `impact-vision` stdio server to the client's MCP
configuration. For Claude Desktop, copy `examples/claude_desktop_config.json`
into its configuration directory. See
[docs/cursor-integration.md](docs/cursor-integration.md) for client notes.

### MCP Resources

| Resource URI | Purpose |
|--------------|---------|
| `impact://catalog/stats` | IRIS+ catalog counts, categories, and themes |
| `impact://dd-checklist/categories` | DD checklist categories and question counts |
| `impact://frameworks/list` | Supported ESG / impact frameworks |
| `impact://cross-reference/{metric_id}` | Cross-framework mapping for one metric |
| `impact://sdg/goals` | UN SDG goal reference data |

## REST API

FastAPI REST gateway backing the web chat UI, MCP server, and third-party
integrations:

```bash
# Start the API server
uvicorn impact_vision.api_gateway.router:app --reload

# Authenticated (set env var for production)
IMPACT_VISION_API_KEY=your-secret-key uvicorn impact_vision.api_gateway.router:app
```

Shared team server with OIDC sign-in, tenants and roles: [docs/team-deployment.md](docs/team-deployment.md).

Every impact tool is one generic route, generated from the tool registry:

```bash
curl localhost:8000/api/v1/tools                       # list tools (add ?schemas=true for JSON schemas)
curl -X POST localhost:8000/api/v1/tools/assess_deal \
     -H 'Content-Type: application/json' \
     -d '{"text": "We sell solar home systems in Kenya...", "company_name": "SunPath"}'
```

For safety, remote callers can't make the server read its own files or fetch
URLs (`file_path`, `url`, `output_path`, …); send content inline, or set
`IMPACT_VISION_API_ALLOW_PATHS=1` on a trusted single-user deployment. The
older named endpoints (`/api/v1/score`, `/api/v1/report`, `/api/v1/batch`, …)
remain, and `/api/v1/playbooks` lists the multi-tool workflows. See the
OpenAPI docs at `/docs`.

## Roadmap & Release History

- [`CHANGELOG.md`](CHANGELOG.md) — single source of truth for release history, new standards, and breaking changes.
- [`docs/methodology/calibration-protocol.md`](docs/methodology/calibration-protocol.md) — expert calibration protocol (57-deck rater kit) for Methodology 2.x parameters, which remain *illustrative* until rated.

## Contributing

Have ideas? Open an [issue](https://github.com/joejoe168168/impact-vision/issues) or submit a PR!

## License

MIT License. See [LICENSE](LICENSE) for details.

## Acknowledgments

Thanks to AvantFaire Investment Management, GIIN, Pacific Community Ventures,
Seraf, the Impact Management Project, and OpenHarness for the frameworks,
practices, and infrastructure that inform Impact Vision.
