---
project: "AzLimits"
context_type: brownfield
created: 2026-12-05
updated: 2026-12-06
product_type: api              # existing; this change adds a data-pipeline surface
added_product_type: data-pipeline
target_scale:
  users: small                  # unchanged: one operator writes; existing consumers read
  qps: low
  data_volume: small
timeline_budget:
  delivery_weeks: 3
  hard_deadline: null
  after_hours_only: true
checkpoint:
  current_phase: 8
  phases_completed: [1, 2, 3, 4, 5, 6, 7]
  gray_areas_resolved:
    - topic: "change category"
      decision: "new module — standalone operator-run refresh workflow alongside the read-only API"
    - topic: "must preserve"
      decision: "provenance rule only (source URL, quote, confidence, verification state on every record); other breakage acceptable in PoC"
    - topic: "insight"
      decision: "heterogeneous pages need LLM extraction; LLM must be swappable (Claude Code now, OpenRouter/other later); discovery separate from classification"
    - topic: "primary persona"
      decision: "solo operator (project owner)"
    - topic: "auth change"
      decision: "none — workflow stays out-of-band, operator-run; consumer auth unchanged"
    - topic: "workflow privilege"
      decision: "limitation data only (sources + limitations); never users/licenses/tokens"
    - topic: "trigger"
      decision: "independent application separate from the API (e.g. GitHub Actions workflow or similar); option to run LLM steps via Claude Code with parameters/switches"
    - topic: "first scope"
      decision: "one source page"
    - topic: "review gate"
      decision: "dropped — no review; validation alone gates writes (Socrates on unattended runs)"
    - topic: "run guard"
      decision: "last run recorded in database; run skipped with a message if last run is newer than a configurable interval (default 24h)"
    - topic: "LLM provider swap"
      decision: "nice-to-have; MVP runs in Claude Code only, design must not block a later API-provider swap"
    - topic: "source list"
      decision: "source list kept in the database, seeded from the POC report (moved from repo file after Socrates)"
    - topic: "preserved capabilities"
      decision: "API/MCP read path"
    - topic: "removals"
      decision: "records missing from a fresh fetch are deleted; risk accepted for PoC"
    - topic: "domain rule"
      decision: "two new write-side rules: classify page content, then reconcile with dataset; existing query rule unchanged"
    - topic: "hand-seeded records"
      decision: "treated like any record when their source is refreshed"
    - topic: "migration"
      decision: "new storage for runs and source list; existing limitation schema read by the API untouched"
    - topic: "product surface"
      decision: "adds a data pipeline beside the existing API"
  frs_drafted: 12
  quality_check_status: accepted
---

# Shape Notes

## Seed idea

> i want to extend existing project with workflow to update database with fresh data. workflow should reach to suggested sources, look through pages and articles to find needed data and update database. workflow will need llm to analyse and classify data, ultimately we will use openrouter or other provider, but first i want to have an option to run it in claude code.

Prior MVP shape session archived at `context/foundation/archive/shape-notes-2026-12-05-1633.md`.

## Current System

- **Purpose:** AzLimits serves source-backed Azure limitation records to AI agents (MCP) and humans (REST).
- **Hosting / data access:** the application is hosted on Railway and only **reads** the limitation data from Postgres.
- **How data gets in today:** the database was updated **once, manually**. The repo script `seed.py <csv_path>` imports the curated CSV `concept/azure_limitations_db.csv`. It validates required fields and enum values, requires at least 93 records, and upserts sources and limitations.
- **Where sources live today:** only in old design documents. The 10 harvested sources are listed in `concept/azure_limitations_POC_report.md` §6 (Microsoft Learn docs and troubleshoot pages, Azure Local known-issues markdown on GitHub, ACR and Container Apps GitHub issues). The intended workflow was sketched in `concept/azure_limitations_service_concept.md` §2 and in `concept.md` "Ingestion workflow". No machine-readable source list exists yet.
- **Users:** a single operator (the project owner). Consumers of the data (agents, REST callers) only read it.
- **Tech stack (as-is):** Python, Postgres (Neon), Railway. Consumers authenticate with GitHub OAuth. CI is GitHub Actions: PR quality checks plus an exact-SHA release pipeline that deploys the API to Railway.

## Vision & Problem Statement

Refreshing the data was always planned as the second step after the read-only MVP, and that step is now. There is no repeatable way to bring fresh data into the database. The only path was one manual CSV import. Cost of that workaround: no real cost yet. It's a PoC; the cost is only that the planned second step isn't done.

The change: add a workflow that reaches the suggested sources, looks through their pages and articles, uses an LLM to analyse and classify what it finds, and updates the database. The LLM is first run through an interactive coding-agent session the operator already uses. Later it moves to a hosted LLM API provider.

Insights (why this is not "just a scraper"):
- Source pages are heterogeneous, so extraction and classification need an LLM. Regex scraping is not enough (POC finding).
- The LLM must be swappable: the same workflow runs with the operator's coding-agent session now and with a hosted LLM API provider later.
- Discovery is separate from classification: finding candidate content and deciding its support status are distinct steps.

Change category: **new module**: an independent application, separate from the API, with an option to run its LLM steps through the operator's coding-agent session.

## User & Persona

**Primary persona: the solo operator (project owner).** Runs the refresh workflow and is the only person who writes data. The AI agents and REST callers that read AzLimits benefit indirectly from fresher data.

## Access Control

**Current model (preserved):** consumers (agents and REST callers) authenticate with their existing identity provider sign-in, accept the EULA, receive a Demo license, and use API tokens stored only as hashes. Token validity and license state are checked on every protected request, and access is read-only.

**This change:** no changes to the access model. The refresh workflow is run out-of-band by the solo operator, as `seed.py` is today. It adds no new API endpoint and no new product role.

**Workflow privilege:** the workflow's credentials may write **limitation data only** (sources and limitations). It must never read or write users, licenses, or tokens.

## Success Criteria

Smallest proving flow (delta for the operator):

1. The operator starts the workflow (an independent application, separate from the API) with the coding-agent option.
2. The workflow reads the last-run record from the database. If the last run is newer than the configured interval (default 24h), it stops with a message saying when the last run was and when the next run is allowed.
3. It fetches one source page from the source list.
4. Findings on the page are extracted and classified into limitation records.
5. Findings that pass validation are applied to the database (added, changed, or deleted if missing). The run is recorded as the new last run.
6. The operator sees a run summary: added, changed, unchanged, deleted, and rejected (with reasons).

### Primary
- The operator runs the flow above with the coding-agent option against one source page. Validated findings are applied to the database, the run is recorded as the last run, and a run summary (added / changed / unchanged / deleted / rejected with reasons) is shown.
- A run started before the configured interval (default 24h) has elapsed since the last recorded run is skipped with an explanatory message.

### Secondary
- The workflow refreshes all 10 sources listed in `concept/azure_limitations_POC_report.md` §6, not just one.

### Guardrails
- Provenance: no record is applied to the database without source URL, quote, confidence, and verification state.
- Limitation data only: a run never touches users, licenses, or tokens.

## Timeline budget

- `delivery_weeks: 3`. The operator said ~3 weeks after-hours "sounds good" and there is no time pressure.
- Blast radius beyond provenance: none the operator is concerned about (PoC).

## Functional Requirements

### Run control
- FR-001: Operator can run the refresh workflow as an independent application, separate from the API, with an option (parameters, switches) to run its LLM steps through the operator's coding-agent session. Priority: must-have. Change: new
  > Socrates: Counter-argument considered: "ties the workflow to a chat; the later API-provider version would mean rewriting the steps." Resolution: reworded. The workflow is an independent application (runtime choice recorded in `## Forward: tech-stack`), and the coding-agent session is a run option selected with parameters/switches.
- FR-002: Operator can configure the minimum interval between runs (default 24h). Priority: must-have. Change: new
  > Socrates: Counter-argument considered: "premature for manual runs; the operator can decide when to run." Resolution: kept. It guards against misconfiguration and matters more now that runs may be unattended.
- FR-003: System records each run in the database and skips a run started before the configured interval has elapsed, with a message. Priority: must-have. Change: new
  > Socrates: No counter-argument; stands as written.

### Sources
- FR-004: Operator can maintain the suggested sources as a list in the database, seeded from the POC report and from the source URLs of the existing records. Priority: must-have. Change: new
  > Socrates: Counter-argument considered: "a repo file needs a commit per source change and can drift from the database." Resolution: the source list moves to the database.

### Extraction & classification
- FR-005: Workflow can fetch a source page and extract candidate limitations from it. Priority: must-have. Change: new
  > Socrates: No counter-argument; stands as written.
- FR-006: Workflow can classify findings into the existing record fields (support status, limitation type, confidence, …). Priority: must-have. Change: new
  > Socrates: No counter-argument; stands as written.
- FR-007: Workflow rejects any finding without source URL, quote, confidence, and verification state. Priority: must-have. Change: new
  > Socrates: No counter-argument; stands as written. (With review dropped, this validation is the only gate before writes.)

### Apply & report
- FR-008: Workflow applies validated findings directly to the database (add, change, and delete records missing from a fresh fetch), touching limitation data only. Priority: must-have. Change: new
  > Socrates (review step, formerly its own FR): Counter-argument considered: "a review step conflicts with unattended runs; nobody is there to approve." Resolution: review dropped; validation alone gates writes.
  > Socrates (apply): Counter-argument considered: "removals are risky; a finding missed in one fetch (page down, LLM miss) deletes a valid record." Resolution: delete if missing; risk accepted for the PoC.
- FR-009: Operator sees a run summary (added / changed / unchanged / deleted / rejected with reasons). Priority: must-have. Change: new
  > Socrates: No counter-argument; stands as written.

### Coverage & provider
- FR-010: Workflow can refresh all 10 sources from the POC report. Priority: nice-to-have. Change: new
  > Socrates: No counter-argument; stands as written.
- FR-011: Operator can run the same workflow with a hosted LLM API provider instead of the coding-agent session. Priority: nice-to-have. Change: new
  > Socrates: No counter-argument; stands as written. The MVP must not block this swap.

### Preserved
- FR-012: Agents and REST callers can read limitation data through the existing API endpoints and MCP tool, unchanged. Priority: must-have. Change: preserved
  > Socrates: No counter-argument; stands as written.

## User Stories

### US-01: Operator refreshes limitation data from one source

- **Given** the source list has at least one source and the last run is older than the configured interval
- **When** the operator starts the workflow with the coding-agent option
- **Then** the workflow fetches the source, classifies findings, applies validated findings to the database, records the run, and shows a run summary

#### Acceptance Criteria
- Findings without provenance appear in the summary as rejected (with reason) and are never applied.
- A run inside the interval is skipped with a message stating the last run and the next allowed time.
- Only limitation data changes; users, licenses, and tokens are never touched.
- Before: data changed only through a manual CSV import (`seed.py`).

## Business Logic

The workflow decides which statements on a source page are Azure limitations and classifies each one (service, support status, limitation type, confidence), with its exact quote as provenance. It then decides which records to add, update, or delete so the dataset matches the refreshed source.

The existing domain rule is unchanged: given a described Azure configuration, AzLimits decides which curated limitations apply and returns them with a support-status verdict and source-backed provenance. This change adds two rules on the write side, which run in order:

1. **Classify.** The input is a source page from the source list. The output is a set of candidate limitation records, each with source URL, exact quote, classification, and confidence. A finding without full provenance is rejected and reported with a reason.
2. **Reconcile.** The input is the validated findings for a refreshed source plus the records currently stored for that source. The output is a set of adds, updates, and deletes (records no longer found on the source are deleted). Hand-seeded records follow the same rules as any other record.

The operator encounters these rules through the run summary after each run. Consumers see them indirectly, as changed records and updated freshness dates through the unchanged API/MCP.

## Constraints & Preserved Behavior

- **Preserved:** the API/MCP read path and its response contract (FR-012). Consumers keep reading limitation data unchanged.
- **Provenance rule (project hard rule):** no record is stored or served without source URL, quote, confidence, and verification state.
- **Storage:** run records and the source list get new storage. The existing structure of the limitation data the API reads stays untouched (its records may still be updated, deleted, or purged as described below).
- **Existing data:** the 93 hand-seeded records are treated like any record when their source is refreshed. They can be updated or deleted. Purging the current records before the workflow's initial run is also acceptable.
- **Privilege:** the workflow writes limitation data (plus its own run and source-list storage) only, never users, licenses, or tokens.
- **Existing CI:** the current PR quality checks and exact-SHA release pipeline must stay green.
- **API deployment unaffected:** adding the workflow must not change how or when the API is deployed.
- **Same data store:** the workflow writes to the same data store the API reads. There is no separate data store.
- **Manual seed path:** `seed.py` is deprecated and not supported from now on.

## Non-Functional Requirements

- No database credential or LLM provider key appears in logs, run summaries, or stored run records.
- API/MCP search stays < 800 ms p95 while a refresh run is applying changes.
- Each record's verification date shows when it was last confirmed by a refresh, so record freshness is observable to consumers.

## Non-Goals

- **No admin UI or API endpoint:** runs are not triggered and sources are not edited through a dashboard or a new endpoint. The workflow stays out-of-band.
- **No changelog or notification feed:** consumers get no "what changed" feed or notifications. Changes surface only as updated records and freshness dates.

## Open Questions

1. **Source list vs existing source records.** — **Resolved 2026-12-06:** existing source records are treated like all other, normal records. Their source URLs are added to the crawl list. `seed.py` is deprecated and not supported from now on. Owner: user. Block: no.

## Forward: tech-stack (not part of PRD)

- The workflow may run as a GitHub Actions workflow "or similar", as an application independent from the API.
- First LLM option: Claude Code (the operator's coding-agent session), selected with parameters/switches. Later: OpenRouter or another hosted LLM API provider.
- Constraints in product terms map to the existing stack: "API deployment unaffected" = Railway deploys; "same data store" = Postgres (Neon); "identity provider sign-in" = GitHub OAuth.
