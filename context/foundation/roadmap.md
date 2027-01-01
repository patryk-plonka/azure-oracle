---
project: "AzLimits"
version: 2
status: draft
created: 2026-12-06
updated: 2027-01-01
prd_version: 2
main_goal: low-complexity
top_blocker: capacity
---

# Roadmap: AzLimits — limitation data refresh workflow

> Derived from `context/foundation/prd.md` (v2) + auto-researched codebase baseline.
> Edit-in-place; archive when superseded. The previous roadmap (PRD v1, read-only MVP) is at `context/foundation/archive/2026-12-06-roadmap.md`.
> Slices below are listed in dependency order. The "At a glance" table is the index.

## Vision recap

AzLimits already serves source-backed Azure limitation records to AI agents (MCP) and humans (REST), but the data got in once, through a manual CSV import, and there is no repeatable way to refresh it. This change adds an independent refresh workflow, run out-of-band by the solo operator. It fetches pages from a source list, uses a swappable LLM (first the operator's coding-agent session, later a hosted LLM API) to extract and classify limitations, and applies validated findings directly to the database. Provenance (source URL, quote, confidence, verification state) is the only gate before a write.

## North star

**S-04: operator refreshes one source end-to-end. Validated findings are applied to the database, the run is recorded, and a full run summary is shown.** This slice is the north star: the smallest end-to-end slice whose successful delivery proves the change works, placed as early as its prerequisites allow because everything else only matters if it works. It is the PRD's primary success criterion, and with a low-complexity goal, getting one source fully through the pipeline matters more than breadth.

## At a glance

| ID | Change ID | Outcome (user can …) | Prerequisites | PRD refs | Status |
|---|---|---|---|---|---|
| S-01 | refresh-run-guard | operator can start the refresh workflow as an independent application; every run is recorded, and a run inside the configured interval is skipped with a message | — | US-01, FR-001, FR-002, FR-003 | done |
| S-02 | refresh-source-list | operator can maintain the source list in the database, seeded from the POC report and the existing records' source URLs | — | FR-004 | done |
| S-03 | classify-one-source | operator can run the workflow with the coding-agent option against one source and see its extracted, classified, and rejected findings | S-01, S-02 | US-01, FR-001, FR-005, FR-006, FR-007, FR-009 | done |
| S-04 | apply-one-source-refresh | operator can refresh one source end-to-end: validated findings are applied, the run is recorded, and the full run summary is shown | S-03 | US-01, FR-008, FR-009, FR-012 | proposed |
| S-05 | refresh-all-poc-sources | operator can refresh all 10 POC-report sources in one workflow run | S-04 | FR-010 | proposed |
| S-06 | hosted-llm-classifier | operator can run the same workflow with a hosted LLM API provider instead of the coding-agent session | S-03 | FR-011 | proposed |

## Streams

Navigation aid: groups items that share a Prerequisites chain. Canonical ordering still lives in the dependency graph below; this table is the proposed reading order across parallel tracks.

| Stream | Theme | Chain | Note |
|---|---|---|---|
| A | Run control | `S-01` | Smallest standalone piece: the independent application, run records, and interval guard. Joins Stream B at `S-03`. |
| B | Source refresh | `S-02` → `S-03` → `S-04` → `S-05` / `S-06` (parallel after `S-03`) | The one-source path first, then breadth (`S-05`) or provider swap (`S-06`). Both are nice-to-haves, kept late under the low-complexity goal. |

## Baseline

What's already in place in the codebase as of 2026-12-06 (auto-researched, not human-confirmed — to correct a layer, edit its line, append `(human)`, and re-run; marked lines are kept).
Foundations below assume these are present and do NOT re-scaffold them.

- **Frontend:** absent — not applicable; PRD v2 Non-Goals exclude an admin UI.
- **Backend / API:** present — FastAPI app (`main.py`), query core (`query.py`), MCP tool (`mcp_server.py`). No refresh workflow package exists yet.
- **Data:** present — `Source` and `Limitation` models (`models.py`) with Alembic revisions in `migrations/versions/`, including `verification_state` and `verified_at`. No run-record or source-list storage exists yet.
- **Auth:** present — GitHub OAuth, EULA, Demo license, hashed tokens (`auth.py`). Unchanged by PRD v2. The workflow must not touch it.
- **Deploy / infra:** present — Railway config (`railway.json`) and GitHub Actions PR quality + exact-SHA production release (`.github/workflows/`). No runner exists for the refresh workflow.
- **Observability:** present — request/error logging with secret scrubbing (`logging_middleware.py`), API only. The workflow has no run summary yet.

## Framing decisions

Decided automatically from the PRD, baseline, and tech-stack (no interview). Review these first: they drive the whole sequence. To override, edit the value here, set its confidence to `human`, and re-run `/10a-roadmap`; `human` entries are kept as-is.

- **Main goal: `low-complexity`** — confidence: medium. Evidence: "Cost of the current workaround: no real cost yet. It's a PoC" and "Blast radius beyond provenance: none the operator is concerned about (PoC)". Together with `target_scale: small` and the "smallest proving flow" success criterion, the PRD asks for the simplest thing that proves the refresh loop. Nice-to-haves (all 10 sources, hosted provider) go last.
  - Alternative `learn` — reasonable when the real aim is to explore LLM extraction ("Source pages are heterogeneous, so extraction and classification need an LLM"). You'd pick this when the classification slice (`S-03`) should be pulled ahead of run control and iterated on before anything else.
  - Alternative `quality` — reasonable because the previous roadmap used it and the provenance guardrail is a hard rule. You'd pick this when write-side safety (delete-if-missing, write boundary) should be hardened before the first applied run, at the cost of a slower path to `S-04`.
- **North star: `S-04` — operator refreshes one source end-to-end** — confidence: medium. Evidence: the primary success criterion literally describes this flow: "Validated findings are applied to the database, the run is recorded as the last run, and a run summary … is shown."
  - Alternative `S-03` — reasonable when the most uncertain part is whether the LLM produces findings whose quotes actually appear on the page. You'd pick this when you want to stop and judge extraction quality before building reconcile/apply.
- **Top blocker: `capacity`** — confidence: medium. Evidence: `after_hours_only: true` and a single operator ("Users: a single operator (the project owner)"). One person working after hours is the limit on throughput, so slices are kept small. `S-01` and `S-02` have no dependency on each other, but they run one after the other: `S-02` is queued after `S-01` finishes (operator decision, 2026-12-07; this also avoids two Alembic heads).
  - Alternative `none` — reasonable because "there is no time pressure" and `hard_deadline: null`. You'd pick this when after-hours work is not seen as a limit, and sequencing would then follow dependencies alone.
  - Alternative `skills` — reasonable because `tech-stack.md` records `has_ai: false`: LLM-driven extraction has not been shipped in this codebase before. You'd pick this when the coding-agent integration is expected to be the hard part.
- **Investment areas:** invest deeply in **data** (write-side correctness: provenance validation, reconcile with delete-if-missing, the limitation-data-only write boundary; signals: PRD guardrails and FR-007/FR-008) and in the **backend LLM boundary** (one swappable classifier interface with strict parsing; signal: "The MVP must not block this swap" under FR-011). Go simple on infra (signal: "API deployment unaffected") and frontend (out of scope).

## Foundations

No foundations. Every layer this change needs is either already present (see Baseline) or appears for the first time inside the first slice that uses it: run-record storage in `S-01`, source-list storage in `S-02`, the LLM classifier interface in `S-03`, reconcile/apply in `S-04`. A separate scaffold would only build things ahead of need.

## Slices

### S-01: Operator starts the refresh workflow and the run guard applies

- **Outcome:** operator can start the refresh workflow as an independent application (separate from the API, with a switch for the LLM backend); every run is recorded in the database, and a run started before the configured interval (default 24h) is skipped with a message stating the last run and the next allowed time.
- **Change ID:** refresh-run-guard
- **PRD refs:** US-01, FR-001, FR-002, FR-003
- **Prerequisites:** —
- **Parallel with:** — (S-02 is queued after S-01 finishes; operator decision, 2026-12-07)
- **Blockers:** —
- **Unknowns:**
  - Where unattended runs eventually execute (operator machine vs a scheduled runner "or similar"). The MVP runs locally with the coding-agent option. — Owner: user. Block: no.
- **Risk:** First code in the new package, so it sets the module boundary (no API imports) and the write-boundary test that every later slice relies on. Getting it wrong spreads to every later slice.
- **Status:** done

### S-02: Operator maintains the source list

- **Outcome:** operator can maintain the suggested sources as a list in the database, seeded from the 10 sources in the POC report §6 and from the source URLs of existing records.
- **Change ID:** refresh-source-list
- **PRD refs:** FR-004
- **Prerequisites:** —
- **Parallel with:** — (queued after S-01 finishes; operator decision, 2026-12-07. Its Alembic revision builds on S-01's `20261207_01`)
- **Blockers:** —
- **Unknowns:**
  - How the operator edits the list without an admin UI or endpoint (both are non-goals): a workflow command, or seeding only for the PoC. — Owner: user. Block: no.
- **Risk:** Independent of run control, so it can land alongside `S-01`. The seed must keep the existing source records intact because the API still reads them.
- **Status:** done

### S-03: Operator classifies one source with the coding-agent option

- **Outcome:** operator can run the workflow with the coding-agent option against one source from the list and see its extracted and classified findings, plus the rejected ones with reasons (missing provenance, or a quote that is not on the fetched page). Nothing is applied yet.
- **Change ID:** classify-one-source
- **PRD refs:** US-01, FR-001, FR-005, FR-006, FR-007, FR-009
- **Prerequisites:** S-01, S-02
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:**
  - How the workflow drives the operator's coding-agent session (a headless invocation behind the classifier interface vs an interactive hand-off). — Owner: user. Block: no.
  - Which source page is the first one-page target. — Owner: user. Block: no.
- **Risk:** This is where the LLM's output quality shows up. Keeping it read-only lets extraction quality be judged before any record can change or be deleted.
- **Status:** done

### S-04: Operator refreshes one source end-to-end

- **Outcome:** operator can refresh one source end-to-end. Validated findings are reconciled against that source's stored records and applied directly (added, changed, or deleted if missing), each confirmed record's verification date is updated, the run is recorded as the last run, and the summary shows added / changed / unchanged / deleted / rejected with reasons. The API and MCP keep reading the data unchanged.
- **Change ID:** apply-one-source-refresh
- **PRD refs:** US-01, FR-008, FR-009, FR-012
- **Prerequisites:** S-03
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:**
  - Purge the 93 hand-seeded records before the first applied run, or reconcile them in place (the PRD accepts both). — Owner: user. Block: no.
  - How a refreshed finding is matched to an existing record, which decides "changed" vs "deleted + added". — Owner: TBD. Block: no.
- **Risk:** Delete-if-missing means one bad fetch or LLM miss deletes valid records (risk accepted for the PoC). Search must also stay under 800 ms p95 while changes are applied.
- **Status:** proposed

### S-05: Operator refreshes all 10 POC sources

- **Outcome:** operator can refresh all 10 sources listed in the POC report §6 in one workflow run, with one combined run summary.
- **Change ID:** refresh-all-poc-sources
- **PRD refs:** FR-010
- **Prerequisites:** S-04
- **Parallel with:** S-06
- **Blockers:** —
- **Unknowns:**
  - Whether GitHub-hosted sources (known-issues markdown, issue threads) need a different fetch path than Microsoft Learn pages. — Owner: TBD. Block: no.
- **Risk:** Nice-to-have, so it comes after the north star. Varied page shapes may surface extraction gaps that one page did not.
- **Status:** proposed

### S-06: Operator runs the workflow with a hosted LLM provider

- **Outcome:** operator can run the same workflow with a hosted LLM API provider instead of the coding-agent session, selected by the same switch, without changing the rest of the workflow.
- **Change ID:** hosted-llm-classifier
- **PRD refs:** FR-011
- **Prerequisites:** S-03
- **Parallel with:** S-04, S-05
- **Blockers:** —
- **Unknowns:**
  - Which hosted provider to use first and how its key reaches the runner without ever showing up in logs or run records. — Owner: user. Block: no.
- **Risk:** Nice-to-have. It is sequenced after `S-03` because it proves the classifier interface can be swapped. Doing it earlier would design that interface around two backends before one works.
- **Status:** proposed

## Backlog Handoff

| Roadmap ID | Change ID | Suggested issue title | Ready for `/10a-plan` | Notes |
|---|---|---|---|---|
| S-01 | refresh-run-guard | Refresh workflow: independent app, run records, interval guard | yes | Run `/10a-plan refresh-run-guard` |
| S-02 | refresh-source-list | Refresh workflow: source list in the database, seeded | yes | Run `/10a-plan refresh-source-list` after S-01 is finished (queued, operator decision 2026-12-07) |
| S-03 | classify-one-source | Refresh workflow: fetch + classify one source via coding-agent option | no | After S-01 and S-02 |
| S-04 | apply-one-source-refresh | Refresh workflow: reconcile and apply one source, full run summary | no | North star; after S-03 |
| S-05 | refresh-all-poc-sources | Refresh workflow: all 10 POC sources | no | Nice-to-have; after S-04 |
| S-06 | hosted-llm-classifier | Refresh workflow: hosted LLM provider backend | no | Nice-to-have; after S-03 |

## Open Roadmap Questions

1. **Source list vs existing source records.** — **Resolved 2026-12-06:** existing source records are treated like all other, normal records. Their source URLs are added to the crawl list. `seed.py` is deprecated and not supported from now on. Owner: user. Block: no.
2. **Cost of the current workaround.** — **Resolved 2026-12-06:** no real cost yet. Owner: user. Block: no.
3. **Unattended runner.** Where the workflow runs once it no longer depends on the operator's interactive session (scheduled CI job "or similar" vs operator machine). This affects how the hosted-provider key and database credential reach it. — Owner: user. Block: no (affects S-05, S-06; not the one-source path).
4. **Failure backoff for unattended runs.** In S-01, `failed` runs never count toward the run guard, so the operator can re-run right after a fix. Once a scheduler exists (Q3), a source that always fails would be retried at every trigger, and each retry may spend LLM calls. Decide the backoff rule, e.g. N consecutive `failed` runs (from `refresh_runs.status` / `error_type`) count as blocking for a cooldown period. Deliberately deferred from S-01 (decided 2026-12-07) because the right N and cooldown depend on the runner's cadence. It needs no schema change, only `evaluate_guard` and its query. — Owner: user. Block: no (decide together with Q3, before the first unattended run; affects S-05, S-06).

## Parked

- **Admin UI or API endpoint for runs/sources** — Why parked: PRD v2 §Non-Goals ("The workflow stays out-of-band").
- **Changelog or notification feed for consumers** — Why parked: PRD v2 §Non-Goals ("Changes surface only as updated records and freshness dates").
- **Review/approval step before writes** — Why parked: dropped in PRD v2 (FR-008 Socrates note); validation alone gates writes.
- **Manual CSV seed path (`seed.py`)** — Why parked: PRD v2 Constraints mark it deprecated and unsupported.
- **Carried from roadmap v1: token revocation (FR-005b), region/SKU filter (FR-009), full structured logging (FR-014), audit trail (FR-015), non-GitHub identity** — Why parked: PRD v1 nice-to-haves / open questions, untouched by PRD v2.

## Done

### From roadmap v1 (PRD v1 read-only MVP)

IDs below refer to `context/foundation/archive/2026-12-06-roadmap.md`, not to this roadmap's items.

- **CI/CD: GitHub Actions-controlled Railway release pipeline** — Implemented
  2026-08-26 in `context/changes/deploy-pipeline/`: every `main` push reuses
  canonical exact-SHA quality checks, deploys serially with pinned Railway CLI,
  verifies `/version` then `/health`, and retains normalized evidence. Railway
  native branch autodeploy is an alternative control plane and must remain
  disabled under this design. Hosted canary and rollback evidence are completed
  at production enablement.

- **S-01: user can query limitations via the REST search endpoint and receive source-backed records with a support-status verdict.** — Completed 2026-08-05 → `context/changes/rest-search-query-core/`.
- **S-01: user can query limitations via the REST search endpoint and receive source-backed records with a support-status verdict.** — Archived 2026-08-06 → `context/archive/2026-08-03-rest-search-query-core/`. Lesson: —.
- **F-01: (foundation) a deployable FastAPI `app` object exists at `main:app`, `/health` reports process liveness, and Railway config is in place. Dependency-aware readiness remains pending.** — Archived 2026-07-29 → `context/archive/2026-07-20-deploy-skeleton-health/`. Lesson: —.
- **F-02: (foundation) external Neon Postgres wired, limitations schema, curated CSV import (≥93 verified records) — the minimum data contract the query core can retrieve from.** — Archived 2026-07-29 → `context/archive/2026-07-29-postgres-schema-seed/`. Lesson: —.
- **S-02: user can log in with GitHub, accept EULA, get Demo license, generate/expire a token** — Archived 2026-08-15 → `context/archive/2026-08-06-developer-onboarding-token/`. Lesson: —.
- **F-04: (foundation) request + error logging middleware with secrets stripped from logs and error bodies — the minimal logging floor the PRD NFR requires.** — Archived 2026-08-03 → `context/archive/2026-08-02-observability-logging-floor/`. Lesson: —.
- **F-03: (foundation) GitHub OAuth callback, EULA acceptance record, Demo license assignment, API token generation (stored hash-only), and per-request token-validity + Demo-license-state validation middleware — the smallest auth contract that lets a protected endpoint proceed.** — Archived 2026-08-03 → `context/archive/2026-07-29-auth-scaffold-token-license/`. Lesson: —.
- **S-03: agent can query the same query core through an MCP tool** — Archived 2026-08-17 → `context/archive/2026-08-16-mcp-tool-wrapper/`. Lesson: —.

### This roadmap (PRD v2)

- **S-01: operator can start the refresh workflow as an independent application (separate from the API, with a switch for the LLM backend); every run is recorded in the database, and a run started before the configured interval (default 24h) is skipped with a message stating the last run and the next allowed time.** — Archived 2026-12-09 → `context/archive/2026-12-07-refresh-run-guard/`. Lesson: —.
- **S-02: operator can maintain the suggested sources as a list in the database, seeded from the 10 sources in the POC report §6 and from the source URLs of existing records.** — Archived 2026-12-09 → `context/archive/2026-12-09-refresh-source-list/`. Lesson: —.
- **S-03: operator can run the workflow with the coding-agent option against one source from the list and see its extracted and classified findings, plus the rejected ones with reasons (missing provenance, or a quote that is not on the fetched page). Nothing is applied yet.** — Archived 2027-01-01 → `context/archive/2026-12-09-classify-one-source/`. Lesson: —.
