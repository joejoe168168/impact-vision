# Impact Vision architecture

This guide follows a document from upload to an investment committee (IC)
screen and, later, to a limited partner (LP) comparison. It describes the
current implementation unless a section is marked **Proposed**.

**Decision boundary:** the software organises evidence and estimates outcomes.
An IC screen is not an investment decision. A modelled range is not a measured
effect. Neither a framework check nor a signed report supplies independent assurance.

## Current application

The [CLI](../src/impact_vision/cli.py) and the browser's deck assessment
share a Python pipeline. The browser runs on FastAPI; the terminal agent,
Streamlit dashboard and Model Context Protocol (MCP) server are separate
surfaces. Not every tool runs a complete assessment.

```mermaid
flowchart LR
    CLI["CLI: assess and demo"] --> P["Document pipeline"]
    Browser["Browser"] --> Web["FastAPI web app"]
    Web --> Reports["Reports API"]
    Reports --> P
    Web --> Chat["Chat and REST tools"]
    Terminal["Terminal agent"] --> Tools["Tool registry"]
    Chat --> Tools
    MCP["MCP server"] --> Tools
    Tools -->|assess_deal| P
    Tools --> Domain["Impact domain modules"]
    Dashboard["Streamlit dashboard"] --> Domain
    P --> SDK["Python SDK"]
    SDK --> Domain
    P --> Output["Report renderers and exports"]
```

The [web application](../src/impact_vision/web/app.py) mounts chat, the tool
console, report routes and streaming on the REST gateway. The domain layers
for [frameworks](../src/impact_vision/impact/frameworks/) and
[engagements](../src/impact_vision/impact/engagements/) do not depend on the web UI.

## Data flow

```mermaid
sequenceDiagram
    participant A as Analyst
    participant W as Web app
    participant P as Document pipeline
    participant F as Report files
    participant D as Assessment database
    A->>W: Upload deck and optional KPI sheet
    W-->>A: Return stored names
    A->>W: Assess selected stored names
    W->>P: Resolve inputs in tenant storage
    P-->>W: AssessmentBundle with report data
    W->>F: Write deliverables
    W->>D: Attempt to save assessment and company record
    D-->>W: Assessment ID or filing error
    W->>F: Save report.json and available assessment ID
    W-->>A: Report ID, summary and file list
```

A **report ID** identifies web files. An **assessment ID** identifies a
database snapshot. The web app can generate a report even if filing fails.
Check the assessment ID and company timeline before treating a report as
filed. The CLI writes to the chosen output folder and files a snapshot only
when `--save` is specified.

The CLI `assess` command, browser deck assessment and Python
`assess_document`, `assess_file` and `assess_files` default to rule-based
extraction on the host. To opt into remote extraction in these Python
functions, pass `extractor_id="llm"` only for approved material. A fallback
to rules does not prove that no remote request occurred. The lower-level
[SDK](../src/impact_vision/impact/sdk.py) retains automatic selection; use
`ImpactVision(extractor_id="regex")` for local claim extraction. Chat and
connector traffic are separate. See the [fund-manager guide](fund-manager-guide.md).

## Assessment workflow

```mermaid
flowchart TD
    Inputs["Deck or memo plus optional KPI sheet"] --> Parse["Parse and structure text"]
    Parse --> Claims["Extract claims and map metric IDs"]
    Inputs --> KPIs["Import reported KPI values"]
    Claims --> Screen["Score, check exclusions and identify gaps"]
    KPIs --> Screen
    Screen --> Review["Review source text, assumptions and evidence plan"]
    Review -->|More evidence| Inputs
    Review -->|File before investment| Expected["Expected outcome"]
    Review -->|File a later forecast| Projection["Projection"]
    Monitor["Annual monitoring submission"] --> Actual["Reported actual after investment"]
    Expected --> Compare["Check comparability"]
    Actual --> Compare
    Compare --> LP["LP levels and matched variance"]
```

[Company records](../src/impact_vision/impact/company_record.py) distinguish
a forecast from an actual result by its basis as well as the pipeline stage.
An investee submission is a reported result, not independent verification.
Earlier rows are not automatically relabelled.

LP reporting selects the latest recognised period within each series.
It displays levels separately and computes a percentage only for comparable
pairs with a positive baseline. Unit, stakeholder and period type must agree.
A year and a fiscal year are distinct. Matching cadence does not prove that
two observations cover the same dates. Check the dates before publication.

For example, if company A reports 100 against a baseline of 100, B reports
900 without a baseline and C has a baseline of 300 without a result, the
two totals are 1,000 reported and 400 expected. Only A is matched: **0%
change**, not a comparison of the two unmatched totals.

## Scoring dependencies

```mermaid
flowchart TD
    Metrics["Company data and metric catalogue"] --> Scores["Five Dimensions, SDG alignment and gaps"]
    Text["Claims and scoring text"] --> Scores
    Text --> Risks["Exclusions, negative impacts and greenwashing"]
    Text --> Inputs["Reach, linked change, climate figures and assumptions"]
    Inputs --> Model["Expected-impact ranges"]
    Text --> Quality["Document evidence quality"]
    Scores --> Thesis["Fund thesis checks"]
    Risks --> Thesis
    DD["Due diligence coverage"] --> Thesis
    Thesis --> Gate["Default IC screen and evidence plan"]
    Risks --> Gate
    Quality --> Gate
    Model --> Gate
```

- [Core scoring parameters](../data/methodology/v1.yaml) and the
  [expected-impact model](../data/methodology/v2.yaml) have their own
  versions. The [methodology stamp](../src/impact_vision/impact/methodology.py)
  includes a hash of the configured scoring files. Also retain the source
  documents, fund thesis and software version for reproducibility.
- The [people model](../src/impact_vision/impact/expected_impact.py) checks
  whether a change figure refers to the group counted. An unlinked percentage
  is not measured depth. An audit reference is not a comparison group.
  P10, P50 and P90 are model percentiles, not validated confidence limits.
- Evidence quality describes signals in the document. It is distinct from
  metric coverage and from verification of any particular result. See the
  [calibration protocol](methodology/calibration-protocol.md).

## Storage and relationships

The diagram shows **logical joins**, not enforced foreign keys.
`company_name` links the pipeline, assessments and company history;
`assessment_id` is optional on outcomes and events. A report can exist
without a database match.

```mermaid
erDiagram
    PIPELINE o|--o{ ASSESSMENTS : company_name
    PIPELINE o|--o{ STAGE_TRANSITIONS : company_name
    PIPELINE o|--o{ OUTCOME_RECORDS : company_name
    PIPELINE o|--o{ COMPANY_EVENTS : company_name
    PIPELINE o|--o| MONITORING_SCHEDULES : company_name
    PIPELINE o|--o{ MONITORING_ALERTS : company_name
    ASSESSMENTS o|--o{ OUTCOME_RECORDS : assessment_id
    ASSESSMENTS o|--o{ COMPANY_EVENTS : assessment_id
    ASSESSMENTS o|--o{ WEB_REPORT_FILES : assessment_id
```

| Store | What lives there | Configuration |
|---|---|---|
| [Assessment SQLite](../src/impact_vision/impact/storage.py) | Assessments, pipeline, outcomes, company events, schedules and alerts | `IMPACT_VISION_DB`, otherwise an existing `data/impact_vision.db` or `~/.impact-vision/impact_vision.db` |
| [State store](../src/impact_vision/impact/state_store.py) | JSON by tenant, kind and key, including engagement workspaces, review queues and audit feeds | `IMPACT_VISION_STATE_STORE`: `sqlite` by default, `postgres` via `IMPACT_VISION_STATE_DSN`, or ephemeral `memory`. SQLite uses `IMPACT_VISION_STATE_DB` or `~/.impact-vision/state.db` |
| [Web files](../src/impact_vision/web/reports_api.py) | Uploads, chat sessions, report folders, deliverables and the share registry inside `report.json` | `IMPACT_VISION_WEB_HOME` defaults to `~/.openharness`. `IMPACT_VISION_UPLOAD_DIR` can override upload storage |

Selecting PostgreSQL for consultant state does **not** move assessment
history or report files there. Back up the stores together. Deleting a web
report invalidates its links; it is not a purge of the original uploads,
downloaded copies or company history. Report writers use a per-report lock
and atomic replacement of `report.json`. This does not create a transaction
across files, databases and the audit feed.

## Authentication and permissions

```mermaid
flowchart TD
    Local["Trusted local user"] --> Default["Default identity and workspace"]
    Team["Signed-in user"] --> OIDC["OIDC session and route permission"]
    Machine["Configured API client"] --> Web["API key check and configured context"]
    OIDC --> Context["Active identity and tenant"]
    Web --> Context
    Default --> Context
    Context --> Store["Tenant-specific files, assessment DB and state access"]
    Link["Share recipient"] --> Verify["Check signature and expiry"]
    Verify --> Registry["Resolve tenant and check registered link status"]
    Registry --> Edition["Render selected edition only"]
    Portal["Investee"] --> Form["Resolve monitoring request and tenant"]
```

Use [team deployment](team-deployment.md) for shared servers. Local mode
is for a trusted user. OIDC permissions and token scopes are distinct from
report audience choices. Engagement tools restore the active tenant's state
on each call. Share URLs are bearer links: anyone with a valid URL can open
that edition. Legacy links without an individual registry entry expire or
stop working when the report is deleted.

The [public projection](../src/impact_vision/impact/report_templates/decision_report.py)
limits public reports to selected fields, including the company label and
aggregate scores. Preview the label before sending. LP and regulator editions
may include detailed evidence. The IC one-pager and the entire output folder
are **not** public editions.

## Integration points

```mermaid
flowchart LR
    Provider["Configured chat provider"] <--> Agent["Conversational agent"]
    Python["Python pipeline with explicit opt-in"] --> Extractor["Remote claim extraction"]
    Sources["Document and CRM sources"] --> Connectors["Optional connectors"]
    Connectors --> Domain["Impact services"]
    API["REST clients"] --> Gateway["FastAPI gateway"]
    Gateway --> Domain
    Client["MCP clients"] --> MCP["Local stdio or scoped HTTP"]
    MCP --> Tools["Registered tools"]
    Tools --> Domain
    Agent --> Tools
```

Choose integrations deliberately. Review [connector settings](connectors.md),
[MCP setup](cursor-integration.md) and the [tool catalogue](reference/tools.md)
before granting access to a real portfolio.

## Proposed: versioned records and reproducible publication

This is a design direction, **not current functionality**. Keep the local
workflow and add explicit boundaries around the data that needs to agree.

```mermaid
flowchart LR
    Draft["Editable draft"] --> Validate["Validate units, periods and source references"]
    Validate --> Snapshot["Immutable assessment revision"]
    Snapshot --> Decision["Stored decision and methodology snapshot"]
    Decision --> Editions["Audience-specific renderers"]
    Editions --> Manifest["Versioned publication manifest"]
    Snapshot --> Events["Append-only events with conflict checks"]
    Manifest --> Registry["Separate link registry and counters"]
```

1. Introduce stable company and observation IDs alongside existing names.
   Preserve old lookups and require review of ambiguous matches.
2. Commit each assessment revision and its event together, or mark a
   recoverable pending state. Check revisions before accepting concurrent edits.
3. Render every format from the same saved decision. Verify all requested
   files before publishing the manifest, without changing the previous edition.
4. Compare old and new results on the same fixtures before migrating historical
   data. Keep local, no-model operation as a release criterion.
