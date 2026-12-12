# Which report should I send?

For an investment committee (IC) meeting, start with the **one-pager** and
bring the **memo** for discussion. For an investee, send only the questions
and evidence requests you have cleared for them. For public distribution,
generate a **public** edition in a fresh folder and check the company label.
Changing the title of an internal document does not make it a public copy.

## Choose an edition

The audience controls the files written by `impact-vision assess`. It does
not give anyone permission to receive them.

| `--audience` | Reader and purpose | Files written |
| --- | --- | --- |
| `full` (default) | Deal team reviewing the complete assessment, including targets and feedback when available | Internal bundle below |
| `ic` | Committee reviewing a recommendation and unresolved questions | Internal bundle with the IC edition of the decision report |
| `lp` | Limited partner (LP) reviewing a single company, including evidence and risks | Decision report only, plus its optional PDF |
| `regulator` | Specialist reviewing evidence, risk and greenwashing indicators ahead of a filing | Decision report only, plus its optional PDF |
| `public` | General reader seeing the company label and aggregate scores | Limited decision report only, plus its optional PDF |

The LP and regulator editions can contain confidential evidence. Neither
is the public edition. A regulator edition is a working summary, not a
completed filing. The public report leaves out raw claims, deal terms,
source filenames and reviewer names. The company may still be identifiable.

```bash
# Each example uses a separate, previously unused directory.
impact-vision assess deck.pdf kpis.xlsx --audience ic -o committee/
impact-vision assess deck.pdf kpis.xlsx --audience lp --pdf -o investor/
impact-vision assess deck.pdf kpis.xlsx --audience public --lang zh-HK -o public-copy/
```

**Share only files listed for this run.** Reusing a folder can leave private
files alongside the new report or replace a report with the same filename.
Console output, including `--json`, and the company history created with
`--save` remain internal for every audience. The Python
[`write_deliverables` function](../src/impact_vision/impact/pipeline.py)
returns the paths it wrote.

## Inside the internal bundle

The asterisk stands for the file stem. One assessment can cover several
documents about the **same company**. Use `compare` for different companies.

| File | Use it to answer | Check before relying on it |
| --- | --- | --- |
| `*_impact_report.html` | What did the screen find, and what would change the conclusion? | Trace the outcome to the evidence ledger. “Ready for IC” means ready for review. |
| `*_ic_onepager.html` | Which issues should the committee discuss first? | This is a selection of outcomes, risks and proposed conditions. Read the memo for context. |
| `*_ic_memo.html` | How does the deal compare with the fund thesis? | Check that the thresholds belong to your fund rather than the bundled example. Suggested conditions are not commitments. |
| `*_dd_report.html` | Which due diligence (DD) questions and supporting documents should we request? | Check the matched passages too. A keyword match cannot verify a claim. |
| `*_technical_report.html` | Which inputs and assumptions drive the estimate? | Reconcile sources, periods, affected groups, uncertainty and potential harms. Check any spreadsheet import warnings before relying on a KPI. |
| `*_ic_memo.docx` and `*_dd_questionnaire.docx` | Where can the committee edit a draft or the founder answer selected questions? | Review the source label, internal comments and document properties before sending an edited copy. The review record starts blank. |
| `*_data.xlsx` and `*_data.csv` | Which figures can the analyst reconcile or import? | Inspect units and source values. The workbook can contain raw claims; the CSV is not a public summary. |
| `*_evidence_requests.csv` | Which evidence-plan actions and unanswered company questions need follow-up? | Internal working copy. Check relevance before assigning a request or contacting the company. |
| `*_summary.json` | What did this run produce? | This is an operator summary and file list, not a shareable edition. |
| `*_manifest.json` | Do the listed files still match the offline originals? | Compare against a trusted copy. The checksums are unsigned. |

**Formats.** Install `.[office]` for Word and ensure `openpyxl` is installed
for Excel. With the [PDF extra and Chromium](../README.md#1-install),
`--pdf` prints each generated HTML report with the same stem and a `.pdf`
extension. Confirm the PDF is in the returned list: the CLI can fall back
to HTML when the printing engine is unavailable.

**Languages.** `--lang en`, `--lang zh-HK` and `--lang zh-CN` select English,
Traditional Chinese and Simplified Chinese report labels and supported
explanations in HTML and its PDF. Names, quotations and unmatched source
text can stay in their original language. The editable Word templates are
English. The evidence register uses supported translations for request text
but keeps its column names in English. The figures CSV, workbook and JSON
do not become translated reports.

## Verify and work with an internal copy

1. Keep the original offline bundle together. To check a copy after moving
   it, use the original manifest in the same directory as the copied files.
   For example, if the stem is `solar_ltd`:

   ```bash
   impact-vision verify-bundle committee/solar_ltd_manifest.json
   ```

   The command checks the byte size and SHA-256 digest of each listed
   file. Exit code 0 means they match. Exit code 1 means a file is missing,
   changed or unreadable, or the manifest is invalid. Add `--json` for a
   machine-readable result. The check ignores other files, including old
   reports and the manifest itself. It cannot authenticate an author,
   certify claims or detect someone replacing both the files and the
   manifest. Mutable web reports omit this manifest because sign-off can
   change the files.
2. To review KPI import quality, open **Spreadsheet checks** in the internal
   technical report when spreadsheets were supplied. It shows counts and examples, not
   every row. Review the first nonempty worksheet of each Excel file or
   the source CSV. The importer uses the latest comparable period
   for each metric, not the order in which files were supplied. Check any
   conflicts in units, cadence or same-period values against the source.
   A spreadsheet value is reported data, not independent verification.
   The [product benchmark](product-benchmark.md) walks through a disputed
   indicator and explains which follow-up steps still need a reviewer.
3. Copy `*_evidence_requests.csv` outside the output directory **before
   editing**. Each request starts as `Open`. Fill in owner, due date,
   response and source reference as evidence arrives. The register does
   not send requests or sync edits back to the assessment. Regenerating
   the bundle replaces the template; editing the original changes its hash.
   Conflicts shown in Spreadsheet checks also get one reconciliation
   request per affected metric.

## Review replies offline

Start from an existing **full** or **IC** offline export. Keep its original
manifest and files together; the browser viewer does not issue a manifest.
Run the three steps in new output directories:

```bash
impact-vision evidence-review review/company_manifest.json --out request-cycle
impact-vision evidence-review review/company_manifest.json returned.csv --out first-review
impact-vision evidence-review review/company_manifest.json returned.csv \
  --decisions analyst-reviewed.csv --out reviewed
```

1. Send a **copy** of `response_template.csv` through a channel you control.
   It may contain confidential questions. Do not send the original report
   bundle with it. Fill in only owner, due date, response and source reference.
2. Review `evidence_review.html` for differences and `outstanding.csv` for
   unresolved requests. Supply several return copies in the same command
   when different parties provide evidence.
3. In a separate copy of `review.csv`, mark an accepted note or rejection
   and enter reviewer and rationale. If answers differ, identify the reply
   you accepted. Rerun with those decisions and the same return copies.

An accepted note does **not** update a metric or score, authenticate
the reviewer or counterparty, verify a claim, edit the original reports, or
send anything. To change a figure, verify the underlying evidence, update the
source file, then re-assess into a new directory.

## Fund policy checks

An explicit fund mandate can set `adverse_thresholds.worker_fatality_max_per_year`.
Supply the IRIS+ occupational fatalities metric (`OI6525`) with a whole-number
count and a completed annual reporting period in a structured KPI file. A
reported zero can satisfy **this check only**. A reported count above the
limit fails it. Missing, disputed, nonannual or forecast evidence needs
review; it does not establish compliance or investment readiness. Confirm
the workforce boundary and year-end dates against the incident register.

The bundled example is not a fund policy. The scope 1 intensity and
non-performing-loan threshold fields are reserved for manual review, not
automated decision rules. This screen is not a regulatory or assurance opinion.

## Other views and handoffs

- **Web viewer.** Start at **Review evidence** for the internal technical
  report; with spreadsheet inputs it opens at Spreadsheet checks. Reports
  and data downloads are grouped separately. To send a decision report,
  review the exact edition in the viewer, then choose **Create link**.
  Opening sharing options or changing the edition, language or expiry does
  not create a link. Sharing opened from an internal view starts on the
  public preview; LP and regulator editions may contain confidential data.
  The one-pager export requires `audience=ic`. Anyone with a valid link
  can read that edition. Expiry or revocation cannot retrieve copies already
  saved. See [sharing controls](fund-manager-guide.md#2-send-a-report-to-someone).
- **Deal comparison.** `impact-vision compare a.pdf b.pdf` produces
  `comparison.html` and `comparison.json` for internal review. Compare
  ranges within the same kind of outcome; the tool does not pick a winner.
- **Portfolio LP report.** This web view compares saved baselines and
  monitoring results across companies. Check both coverage counts and the
  matched companies used for change. A missing value is not zero. This
  differs from `assess --audience lp`, which covers one company.
- **Portfolio metrics.** The dashboard's portfolio report shows shared
  metric concepts across companies. Matching a concept alone does not
  reconcile different units, reporting periods or affected populations.

## Check a claim before circulation

Suppose a deck says **10,000 households reached** and cites a **20% saving**
in a pilot. Ask how many households were in the pilot, when costs were
measured and what the comparison was. Until the populations and dates line
up, report reach separately and label any extrapolation as an assumption.
Do not say that 10,000 households achieved the saving.

1. Record the source, period, unit, population and baseline. Distinguish a
   management claim, modelled estimate and monitored result. P50 is the
   modelled median. P10 to P90 spans the middle 80% of modelled values,
   not a confidence interval for observed impact.
2. Check adverse effects as well as benefits. Assign each unresolved issue
   to a person, set a due date and specify what evidence would close it.
   A proposed control is not proof that the control works.
3. Check the methodology version and configuration before comparing runs.
   A changed estimate may reflect changed assumptions rather than a real
   change in performance. Review the exact file intended for the reader.

## Public examples behind these choices

These are design references, not templates, endorsements or claims that the
software applies an institution's methodology. The right column gives our
own review practice, including checks that require human judgement.

| Public source | What the reader can check | How to use that distinction here |
| --- | --- | --- |
| [IFC: Anticipated Impact Measurement and Monitoring](https://www.ifc.org/en/our-impact/measuring-and-monitoring) | IFC connects expected outcomes to indicators and tracks results during supervision. | Give each forecast an indicator and revisit it with dated monitoring evidence. |
| [IFC: Disclosure Portal FAQs](https://disclosures.ifc.org/ifc-disclosure-portal-faqs) | The investment summary and environmental and social review serve different purposes. Where applicable, the review links to an action plan. | Keep the investment rationale in the memo and the evidence requests in the DD work. |
| [IFC: Abydos Solar II, project 50309](https://disclosures.ifc.org/project-detail/ESRS/50309/abydos-solar-ii) | The review identifies documents, a site visit and meetings. It links management plans to construction and operating milestones in actions 2 and 3. | Say what the desk review covered. Ask for the relevant plan and evidence of implementation. Impact Vision has not visited a site, interviewed stakeholders or agreed corrective actions. |
| [FMO: 2025 climate statement](https://annualreport.fmo.nl/2025/annual-report-2025/sustainability-statement/e1-climate-change) | FMO explains its financed-emissions boundary, modelling and use of 2024 or older customer data where 2025 figures were unavailable. | Show the observation year separately from the report year. Identify estimates, missing coverage and method changes. |
| [Impact Frontiers: Impact Performance Reporting](https://impactfrontiers.org/work/impact-performance-reporting) | Investor reporting may contain information unsuitable for a public report. | Generate the public edition separately. Confirm clearance even for names and aggregate results. |
| [FCDO and British International Investment: Evaluation and Learning Programme, p. 5](https://assets.bii.co.uk/wp-content/uploads/2022/03/31160049/fcdo-bii-evaluation-and-learning-programme-plan-updated-nov-2024.pdf#page=5) | Routine monitoring sits alongside separate evaluations and evidence reviews. | Identify which assumptions need independent study. A screen or a reviewer name does not provide independent assurance. |
