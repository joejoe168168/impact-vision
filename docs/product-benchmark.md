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
| Ask for corrections | [Novata's reporting request](https://knowledge.novata.com/atlas-metrics/how-to-complete-a-reporting-request) separates preparing a metric from sharing it. Corrections require another explicit share. | Use the internal request CSV for diligence, or the [offline investee form](../src/impact_vision/impact/investee_portal.py) for local JSON responses. [Submission review helpers](../src/impact_vision/impact/investee_collection.py) support approval and resubmission, but editing a CSV does not invoke them or update an investor's copy. |
| Hear from affected people | [Sopact's feedback guide](https://www.sopact.com/use-case/stakeholder-feedback) recommends keeping responses in group context and examining who did not respond. | [Stakeholder voice](../src/impact_vision/impact/stakeholder_voice.py) provides survey templates, consent records, feedback quality checks and links to claims. [Survey delivery](../src/impact_vision/impact/survey_delivery.py) formats messages and parses replies. [Provider setup](fund-manager-guide.md#survey-delivery-channels) and inbound authentication are separate. A dispatch record is not a delivery receipt. |
| Check the response | [Sopact's management guide](https://www.sopact.com/use-case/social-impact-management) distinguishes assigning an action from testing its effect later. | [Annual monitoring](../src/impact_vision/impact/annual_monitoring.py) collects post-investment results through a token link. [Company history](../src/impact_vision/impact/company_record.py) retains observations and compares compatible expectations and actuals. A team must still confirm whether its action helped and report back to stakeholders. |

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
3. **Request evidence.** In a working copy of [`*_evidence_requests.csv`](../src/impact_vision/impact/evidence_request_register.py),
   assign an owner and due date. Ask for the count definition, period and a
   deduplicated source total. Record the reply and source reference. The
   register starts from unanswered company questions and the evidence plan. Add
   issues it misses. Keep edits separate from generated files; nothing is
   sent, imported back or approved by editing this copy.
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
5. **Release the right edition.** [Full and IC runs](reporting-guide.md) write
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
