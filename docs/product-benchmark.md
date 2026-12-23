# Product benchmark: from a deal memo to a checked result

**Decision:** Use Impact Vision when a deal team can collect evidence itself
and needs to check a deck, challenge the numbers and prepare an investment
committee (IC) pack. The main gap is an authenticated, cross-organisation
workflow for approving and revising each figure. Keep that history in a
controlled system of record, not in an exported spreadsheet.

**Basis, 12 December 2026.** The comparisons below use vendor documentation,
not hands-on tests of commercial accounts. Novata's guides describe Atlas
Metrics workflows; the quality guide covers a particular KfW Capital cycle.
Sopact's guides mix product descriptions with recommended practice. The
Impact Vision column refers to repository code and local regression tests.
The comparison does not establish feature parity or cover pricing.

## What a fund can do today

| Task | Vendor-described workflow | Impact Vision and the remaining work |
| --- | --- | --- |
| Gather portfolio data | [UpMetrics Collect](https://help.upmetrics.com/introduction-to-collect) describes importing CSV or Google Sheets, gathering survey responses and organising stories alongside datasets. | [`assess_files`](../src/impact_vision/impact/pipeline.py) accepts a company's documents with CSV/XLSX metrics. The optional [Drive connector](connectors.md) exports Sheets to XLSX. This is file intake, not live two-way sheet or story synchronisation. |
| Review exceptions | [Novata's quality guide](https://knowledge.novata.com/atlas-metrics/how-do-i-use-the-data-quality-tool) describes reviewing unusual values, missing submissions and reporting tiers. Reviewers explain why some flagged numbers stand. | [Spreadsheet review](../src/impact_vision/impact/metric_import.py) surfaces source rows and selection problems. A separate [metric-quality rubric](../src/impact_vision/impact/data_quality.py) checks completeness, recency, consistency, source and verification metadata. Neither reproduces KfW thresholds nor confirms the figures. |
| Ask for corrections | [Novata's reporting request](https://knowledge.novata.com/atlas-metrics/how-to-complete-a-reporting-request) separates preparing a metric from sharing it. Corrections require another explicit share. | The [offline evidence review](reporting-guide.md#review-replies-offline) ties returns to a verified report snapshot, displays differing replies, and records reviewer notes separately. It does not send anything, authenticate counterparties or update an investor's copy. |
| Find issues and preserve review context | [Position Green's Review Data](https://help.positiongreen.com/en/support/solutions/articles/103000328027) shows data issues separately from review status and displays evidence in a period grid. | The report card separates withheld spreadsheet rows from evidence-plan actions. The technical report shows which input rows were excluded, and the evidence review annex records replies and decisions. There is no hosted cross-company issue queue. |
| Hear from affected people | [Sopact's feedback guide](https://www.sopact.com/use-case/stakeholder-feedback) recommends keeping responses in group context and examining who did not respond. | [Stakeholder voice](../src/impact_vision/impact/stakeholder_voice.py) provides survey templates, consent records, feedback quality checks and links to claims. [Survey delivery](../src/impact_vision/impact/survey_delivery.py) formats messages and parses replies. [Provider setup](fund-manager-guide.md#survey-delivery-channels) and inbound authentication are separate. A dispatch record is not a delivery receipt. |
| Check the response | [Sopact's management guide](https://www.sopact.com/use-case/social-impact-management) distinguishes assigning an action from testing its effect later. | [Annual monitoring](../src/impact_vision/impact/annual_monitoring.py) collects post-investment results through a token link. [Company history](../src/impact_vision/impact/company_record.py) retains observations and compares compatible expectations and actuals. A team must still confirm whether its action helped and report back to stakeholders. |

## More tools compared, 22 December 2026

Read on the vendors' own pages or in published reports, not tested. "Added in 0.31"
means repository code with tests.

| Tool | What it does well | Impact Vision 0.31 |
| --- | --- | --- |
| [60 Decibels](https://www.prosperglobal.org/sites/default/files/2026-04/impact-performance-report-sustained-uganda.pdf) | Client surveys with question wording, sample size, segments, unresolved challenges and a benchmark beside each result | Added a survey report with sample sizes, margin of error and small-group suppression. There is no peer database: a benchmark appears only if you supply and cite one. |
| [BlueMark](https://bluemark.co/app/uploads/2024/01/rtb2-framework.pdf) | Independent rating of an impact report's completeness and reliability | Added an LP report self-check on similar themes. It is a self-check, not verification. |
| [KEY ESG](https://www.keyesg.com/article/how-to-prepare-for-esg-reporting-season-a-practical-guide-to-data-collection) | Flags gaps, outliers and yearly jumps before review | Added plausibility checks to the annual-results form: large changes, likely ×1,000 errors and impossible percentages need a reason. |
| [CRANE / Koi](https://docs.koi.eco/docs/data-and-methodology/crane-tier) | Unit impact × volume, with [planned and potential](https://www.cranetool.org/methodology) emissions impact kept apart | Not built. Avoided tonnes are read as stated and kept separate from emissions. |
| [Impact Frontiers](https://impactfrontiers.org/wp-content/uploads/2025/04/IPRN-Guidance-Reporting-a-Share-of-Outcome_20250428.pdf) (guidance) | Investor's share shown beside the total | Added: the company total comes first, then the share with its method. It is not called attribution. |
| [Amp Impact](https://verasolutions.org/blog-amp-impact-indus-powerful-new-features-for-indicators-targets-results-and-more) and [ActivityInfo](https://www.activityinfo.org/blog/posts/2025-09-09-guide-to-creating-an-indicator-tracking-table.html) | Indicator tables with baseline, targets by period, source and owner | Added a company indicator page that breaks the series when a definition or unit changes. |
| [Social Value Engine](https://socialvalueengine.com/) and [HACT](https://www.hact.org.uk/tools-and-services/uk-social-value-bank/) | Sourced libraries of social values | No value library. SROI needs your own sourced proxies. |
| [Upright](https://www.uprightproject.com/products/investors-impact-quantification) | Modelled positive and negative impacts for many companies | Negative impacts are screened from the documents and now appear in the LP report. There is no modelled company database. |
| [IFC AIMM](https://www.ifc.org/en/our-impact/measuring-and-monitoring) | Rates the size of the development gap and market effects | Not built. Need figures are kept out of reach but not scored. |

**Where commercial tools remain stronger:** peer benchmark data, hosted
multi-company collection with sign-in, and independent verification. None of
these can be replaced by code in this repository.

## Walk through a disputed indicator

Suppose a deck reports 4,000 households reached but a spreadsheet records
4,000 individuals. Do not treat the identical totals as corroboration. For
this fictional company, start with a new output directory:

```bash
impact-vision assess deck.pdf kpis.xlsx --name Example --audience ic -o review/
```

1. **Screen locally.** The [deck screening path](../tests/test_offline_assessment_boundary.py)
   uses local extraction by default, unlike some chat and SDK configurations.
   Review the five impact dimensions, material SDGs and evidence behind the
   verdict. “Ready for IC” means ready for discussion, not approval to invest.
2. **Trace the number.** Inspect the technical report and
   `bundle.report_data["metric_import_quality"]` in Python. The importer uses
   the first non-empty sheet per workbook. Check file, sheet, row, period and
   unit. The report shows examples, not every row. Conflicting values for one
   period, different units or mixed reporting frequencies can exclude a KPI
   from spreadsheet inputs. Compare the deck separately. A page match or
   [IRIS+ mapping](../src/impact_vision/impact/claim_metric_mapper.py) does not
   establish that two groups are equivalent. Keep households separate from
   people unless a documented conversion is justified.
3. **Request and review evidence.** Generate a bound response template with
   `impact-vision evidence-review`. Ask for the count definition, reporting
   period and a deduplicated source total. Import completed copies to compare
   replies and record an accepted note or rejection. Deliberately update the
   verified source before re-assessing. A note does not overwrite a metric.
4. **Reassess and verify.** Correct the source, rerun in a new folder and check the
   [methodology versions and configuration hash](../src/impact_vision/impact/methodology.py).
   Changed assumptions can move P10, P50 and P90. These are modelled
   percentiles, not observed outcomes. The
   [calibration protocol](methodology/calibration-protocol.md) describes a
   study, not proof of calibration. To check the original pack, run
   `impact-vision verify-bundle review/example_manifest.json`. The internal
   [manifest](../src/impact_vision/impact/bundle_manifest.py) records file sizes
   and SHA-256 hashes for listed files. Keep the original manifest separately
   from the working copy. This unsigned check cannot establish
   authorship, verify claims or rule out extra files in the folder.
5. **Release the right edition.** In the web viewer, check the exact edition
   and choose **Create link** only after reviewing. [Full and IC runs](reporting-guide.md) write
   five internal HTML reports: decision report, IC memo, IC one-pager, due
   diligence report and technical report. The offline data exports and request
   register are internal too. `lp`, `regulator` and `public` runs write only the
   selected decision report and optional PDF. LP and regulator reports may
   retain confidential evidence. Generate a fresh public edition and check
   the company label before wider distribution.

For framework review, distinguish the [local GIIN COMPASS proxies](../src/impact_vision/impact/frameworks/giin_compass.py)
from official calculations. The [Impact Frontiers screen](../src/impact_vision/impact/frameworks/impact_frontiers_norms.py)
counts disclosure cues and confirmations, not compliance or assurance.

Regression checks: [spreadsheet selection](../tests/test_v8_metric_import.py),
[technical report warnings](../tests/test_technical_import_checks.py),
[file integrity](../tests/test_bundle_manifest.py) and
[audience restrictions](../tests/test_deliverable_audiences.py).

## Public report patterns worth carrying over

| Public example | Pattern to use in Impact Vision |
| --- | --- |
| IFC's Timor Solar [investment summary](https://disclosures.ifc.org/project-detail/SII/48399/timor-solar) and [E&S review](https://disclosures.ifc.org/project-detail/ESRS/48399/Timor%20Solar) | Give investment readers the decision and the deal context first; keep the reviewed documents, stakeholder evidence, adverse impacts and follow-up actions in a companion. Connect each unresolved action to an explicit next step, not to a generic positive badge. |
| BII's [jobs and taxes chapter](https://ar2025.bii.co.uk/growth-in-action/supporting-economic-growth-through-jobs-and-taxes/) and [financial-services chapter](https://ar2025.bii.co.uk/growth-in-action/strengthening-financial-services/) | Put the counting basis beside the number. Distinguish investee results from what the investor caused, and a change in reporting coverage from actual growth. Don't aggregate bookings and unique people or treat a wider sample as improved impact. |
| FMO's [performance chapter](https://annualreport.fmo.nl/2025/annual-report-2025/report-of-the-management-board/performance-against-our-strategy) and [climate methodology](https://annualreport.fmo.nl/2025/annual-report-2025/sustainability-statement/e1-climate-change) | Keep reported and modeled values visible, absolute and avoided emissions separate, and mark corrections to past numbers. A corrected source should trigger an explicit reassessment, not overwrite the previous record. |
| Sopact's [HDC report, pp. 7 and 19](https://info.sopact.com/hubfs/Impact%20Reports/HDC%20Impact%20Report%20%20122321.pdf#page=7) | Show invitations and response rate with themes, and put risks alongside contribution evidence. Do not present a survey response count as representative of all users. Vendor-hosted example, not proof of a one-click product export. |

**Where to lead:** make one disputed metric traceable from the report to the
original file, row, and period; keep differing responses, a named review note,
and the original bundle intact; then preview the exact external edition
before sharing it. This is a useful local-first workflow, not evidence that a
competitor lacks the same capability. Judge it on whether an unfamiliar
reviewer can trace the number, explain what remains uncertain, and identify
which file is safe to send.

## Acceptance checks before expanding to shared collection

1. **Versioned requests across organisations.** Require named senders and
   reviewers, retain each submitted value and its evidence, and test that a
   correction needs approval before it replaces an earlier shared revision.
2. **Comparable reporting cycles.** Extend [matched comparisons](../tests/test_lp_matching_policy.py)
   beyond the latest expectation and actual. Test a changed definition, an absent
   company and a genuine zero separately. Preserve the original cohort and
   explain any break in the series.
3. **Feedback follow-through.** Test a configured channel end to end,
   including consent withdrawal and unsuccessful delivery. Record both the
   action taken and the later outcome check before describing a concern as
   resolved.
