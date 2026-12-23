# Fund Manager Guide — task recipes

Short, web-first recipes for fund managers, analysts and impact consultants.
Every recipe starts in the browser; the command-line and Python equivalents
follow where they exist. Terms are defined in the [glossary](glossary.md) and
at the end of every report.

**Start the web app once:**

```bash
pip install "impact-vision[web]"
impact-vision serve-web --open        # http://127.0.0.1:8787
```

No API key is needed for deck screening, reports, the portfolio home or the
console. **Analyze a pitch deck** and `impact-vision assess` extract claims
on the machine running Impact Vision. Chat settings, `OPENAI_API_KEY` and
`IMPACT_VISION_EXTRACTOR` do not enable model extraction in these workflows.
Conversational chat is separate and may send messages to its configured provider.

**Python integrations:** `assess_document`, `assess_file` and `assess_files`
default to local rules. Only pass `extractor_id="llm"` for a document approved
for external processing. With `OPENAI_API_KEY` set, the bundled LLM extractor
sends up to 24,000 characters of scoring text to OpenAI, independently of chat
settings. A fallback to rules does not mean that no request was sent.
The lower-level `ImpactVision()` SDK retains automatic selection; use
`ImpactVision(extractor_id="regex")` there for local claim extraction.

---

## 1. Screen a pitch deck

1. In the chat, click **Analyze a pitch deck** and choose a PDF, Word,
   PowerPoint, Markdown or text file, with an Excel or CSV file of KPIs if you
   have one. No AI model is needed.
2. The report opens in the side panel: the verdict card, KPIs, *what would
   change our mind*, 5D, SDGs, the evidence ledger, risks and an action plan.
3. Read the gate: **INSUFFICIENT EVIDENCE** means the deck lacks data (send
   the questions), **FAIL** means a negative finding.

CLI: `impact-vision assess deck.pdf --open`. Agent: "screen this deck" runs
`assess_deal` and returns an `assessment_id` that other tools accept.

## 2. Send a report to someone

1. In the report viewer, pick the **edition** and **language**. Full and IC
   are internal. Choose Public, LP or Regulator for an external link.
2. Choose **Public** for an aggregate overview. It leaves out deal terms, raw
   figures, quotes, source filenames and reviewer names. The LP and IC editions
   are not public summaries. Check the company name and scores before sharing.
3. Click **Share…**, then read the preview before clicking **Create link**.
   The same edition and language are used for the link. Opening sharing
   options or changing a selection does not create a link. You can revoke a
   link from the sharing controls; revocation cannot retrieve saved copies.

For an offline copy, `impact-vision assess deck.pdf --audience public -o public-copy`
writes only the public decision report as HTML. Add `--pdf` for its PDF. The
`lp` and `regulator` editions also produce only the chosen report, but can include
non-public evidence. **Use a fresh output folder.** Older files in a reused
directory are not redacted or removed. Share only the exact files from this run.

Keep the `full` and `ic` bundles internal, including the technical report, IC
memo, one-pager, DD documents and data exports. Console output (including
`--json`) and the `--save` company record remain internal for every audience.
Web report-card downloads are internal files. Use the viewer's audience-specific
HTML or PDF export instead. One-pager exports require `audience=ic`.

Every output carries an **AI & automation disclosure** (EU AI Act Art 50)
and the **methodology version + config hash**. Two reports are directly
comparable only when the methodology stamps match.

## 3. Prepare the IC

- Use the **IC memo** (HTML / Word) from the report's file list. It is built
  on your fund thesis (§8) and lists the evidence warnings.
- The **DD questionnaire** (`.docx`) holds the open questions, risk-first,
  with founder-response slots. Send it to the company.
- Several deals: ask the agent to "compare these two deals"
  (`decision_workflow`).

## 4. See the whole portfolio

Click **Portfolio** in the left rail (or the **Open the portfolio** card), then
**Open portfolio home**: pipeline by IC-gate status, the 5D / SDG heat-map,
the evidence-review queue, stale assessments, and regulatory deadlines for
EU, US, UK and Hong Kong. Statutory dates inside 60 days appear under **Needs
attention** (for example California SB 253, annual Scope 1 and 2 reporting, first due 2026-11-10).

### Company record

Every deck you analyze is filed under its company. In the **Portfolio** panel,
click a company to see its assessments, expected against actual impact, and
review decisions. You can:

- move it between stages (screening, due diligence, IC review, invested,
  monitoring, exited) and say why;
- add a comment, a correction or the IC decision, with your name.

`impact-vision assess deck.pdf --save --stage ic_review` files an assessment
from the command line.

### Annual results from a portfolio company

Once a company is **Invested**, open its record, enter the year and a contact
email under **Annual results**, and click **Request results**. You get a private
link to a short form. Copy it straight away: it is shown once. A new request for
the same year replaces the old link. The answers are scored like the IC
assessment and appear as **Actual** beside what was expected.

```bash
impact-vision monitoring request "SunPath Energy Ltd" --period 2025 \
  --email results@example.org --base-url https://impact.yourfund.org
impact-vision monitoring list                 # open and submitted requests
impact-vision monitoring remind --dry-run     # who would be reminded today
```

### LP report for the portfolio

In the **Portfolio** panel, **Open LP report** shows expected and reported impact
for every invested company, why results differ from the plan, material negative
impacts, restated figures and a list of what the report leaves out. The button
appears once one company is invested.

Choose the **edition** before you download or print:

- **Internal** is the default. It holds names, reasons and company text nobody has cleared.
- **External** is for limited partners. It leaves out names, and any company
  text until someone clears that exact wording. It still names each
  company, so read it before it leaves the fund.

```bash
impact-vision portfolio lp-report --edition external --lang zh-HK --out lp-report.html
impact-vision company texts "SunPath Energy Ltd"          # what is waiting for review
impact-vision company review-text "SunPath Energy Ltd" "variance 2026" --reviewer "Your name"
impact-vision portfolio self-check                         # gaps in the report; not verification
```

`--investor-share` adds your pro-rata share under each company total, once
ownership is on file (`company set-terms`). It is not attribution.

### Indicators, corrections and lessons

`company indicators` writes one page per company: baseline, target, every
reported period, gap, source, owner and evidence. If the unit or population
changes, the series breaks and nothing is compared across it. When a figure for
the same period changes, the old value is kept with the reason and author.

```bash
impact-vision company indicators "SunPath Energy Ltd" --out indicators.html
impact-vision company corrections "SunPath Energy Ltd"
impact-vision company add-lesson --help
```

The annual-results form asks for a reason when a figure looks unusual: a large
change from last year, a likely ×1,000 slip or an impossible percentage. It never
changes the figure.

### Customer survey report

Turn a CSV with one row per respondent into a page with Net Promoter Score, first
access, quality of life, challenges and how many are unresolved, each with its
sample size. Small groups are hidden. A benchmark appears only if you supply and cite one.

```bash
impact-vision survey report answers.csv --company "SunPath Energy Ltd" \
  --segment Gender --invited 480 --sampling random --out survey.html
```

### Exit assessment

Open an invested, monitored or exited company and click **Exit assessment (OPIM
Principle 7)**. Principle 7 asks you to consider the effect of the exit on
sustained impact. The result is a residual-impact score out of 100 and
the risks to the impact lasting, taken from the latest assessment and any
shortfall against plan. Each run adds a note to the company record.

### Compare two assessments

```bash
impact-vision diff 12 19                      # two saved assessment IDs
impact-vision diff deck_2025.pdf deck_2026.pdf --json
```

It lists what changed: the IC gate, expected impact, evidence quality and
claims. The command line and the web app read the same records when they run as
the same user.

## 5. Check regulatory exposure

For a first look across frameworks, paste a description or a longer extract:

```bash
impact-vision framework scan "Pay-as-you-go solar for rural households in Kenya" --sector energy
```

Coverage reflects the text you supply. A short description scores near zero
because it says little, not because the company does little. For one framework,
use `impact-vision framework assess`; `impact-vision framework list` names them.

Ask the agent, or use the console form for `regulatory_calendar`:

- *"What is due in the next 90 days for an EU and Hong Kong fund?"*
  gives a per-jurisdiction calendar with live alerts.
- *"Show the regulatory watch-list"* gives market-wide dates (revised ESRS,
  VSME, ISSA 5000 / HKSSA 5000, UK SRS, AI Act, SFDR 2.0), each with its
  source link.
- *"Can this fund call itself an impact fund under SFDR 2.0?"* runs the
  Commission / Council / Parliament category preview and the "impact"
  wording check (Art 7/9, theory of change, measured outcomes) via
  `framework_assess`.
- *"Screen this company against the Hong Kong Taxonomy"* gives eligibility
  candidates, plus alignment % once you supply the revenue split.

## 6. Collect data from investees

- **SME investees:** use `sector="vsme"` for an intake template. Verify which
  current value-chain rules apply to the reporting entity, its partner, and
  the reporting period before treating a field as mandatory. A template
  or coverage screen does not establish legal applicability.
- **LP reporting:** use the EDCI-first pack (`bundle_id="edci_core"`).
- **Offline portal:** `investee_portal` produces a self-contained HTML form
  with plain-language SFDR PAI guidance.
- **Evidence requests:** [review replies linked to a verified assessment](reporting-guide.md#review-replies-offline).
  Keep reviewer notes and outstanding requests separate from updated source
  figures and reassess only after a deliberate correction.

## 7. Run a consultant engagement

`engagement_workspace` and `engagement_suite` cover proposal → data room →
ToC / KPI framework → reporting studio → assurance bundle. In the chat's
**Reports** panel, **Open engagements** shows every engagement: deliverable
and checklist progress, what is overdue, and what is due in the next 14 days. Engagements, the
audit trail and review queues are saved to `~/.impact-vision/state.db`
(override with `IMPACT_VISION_STATE_DB`, or use Postgres with
`IMPACT_VISION_STATE_STORE=postgres` + `IMPACT_VISION_STATE_DSN`), so work
survives a restart.

## 8. Configure your fund

The IC gate reads `data/fund_thesis.yaml`, or the file you pass with
`impact-vision assess deck.pdf --thesis my_fund.yaml`. Until you supply one,
the bundled example thesis is used and the memo says so. Four regional packs ship as
examples: `fund_thesis.climate_eu.yaml`,
`fund_thesis.inclusive_finance_africa.yaml`,
`fund_thesis.gender_lens_south_asia.yaml` and `fund_thesis.indigenous_led_na.yaml`.
The `branding:` block (fund name, logo, colour, footer) is applied to every
HTML deliverable.

---

## For developers: the same flows in Python

```python
from impact_vision import ImpactVision
from impact_vision.pipeline import assess_file, write_deliverables

bundle = assess_file("deck.pdf", sector="energy")        # one deck → everything
write_deliverables(bundle, "reports/", lang="zh-HK")      # HTML, memo, DD, docx, data
print(bundle.summary()["gate"], bundle.summary()["methodology"])

iv = ImpactVision()                                       # LLM extractor if a key is set
thesis = iv.load_thesis("data/fund_thesis.climate_eu.yaml")
asst = iv.assess_company_text("Acme Solar", text=deck_text, sector="energy")
sc = iv.evaluate_deal_against_thesis(asst, thesis=thesis)
iv.render_ic_memo(asst, scorecard=sc, output_format="docx", path="ic/acme.docx")
reg = iv.build_regulatory_calendar(jurisdiction="HK", fiscal_year_end="2026-12-31")
print(reg.alerts)
```

REST: every tool is `POST /api/v1/tools/{name}` (schemas at
`GET /api/v1/tools?schemas=true`). MCP: `impact-vision serve-mcp` exposes the same
48 tools plus playbook prompts. The full list is in
[reference/tools.md](reference/tools.md).

## Survey delivery channels

`survey_delivery` renders WhatsApp, SMS, voice, or self-contained web content
without coupling the engine to a vendor SDK. Deployments configure Twilio/Meta
or another provider to forward signed inbound payloads to
`POST /api/v1/surveys/webhook/{channel_id}`. Each dispatch and response must
carry an active `ConsentRecord`; respondent references should be pseudonymous,
PII stays in the delivery provider, and `STOP`/`退订` immediately opts out the
dispatch. Keep the API bearer-authenticated and validate provider signatures at
the reverse proxy before forwarding the normalized payload.

## Where to go next

- [Web chat guide](web-chat-guide.md) — the chat UI in detail.
- [Roadmap v7](roadmap-v7.md) — current direction; [CHANGELOG](../CHANGELOG.md) — release history.
- [CLAUDE.md](../CLAUDE.md) — codebase map for developers.
