# Refresh Run Guard — Plan Brief

> Full plan: `context/changes/refresh-run-guard/plan.md`
> Roadmap item: `S-01: operator can start the refresh workflow as an independent application; every run is recorded, and a run inside the configured interval is skipped with a message`
> Planned autonomously by /10a-plan; all 8 Key Decisions were reviewed and confirmed by the operator on 2026-12-07.

## What & Why

The refresh workflow (PRD v2) needs a standalone entry point. It must record every run and refuse to run more often than a configured interval (default 24h). This first slice sets the package boundary (no imports from the API) and the write-boundary test that every later slice (fetch, classify, apply) relies on.

## Starting Point

There is no `refresh/` package and no run storage. Data only ever came in through the deprecated `seed.py`. `database.create_session_factory()` and a strict mypy override for `refresh.*` already exist.

## Desired End State

`uv run python -m refresh --llm-backend claude-code` records a run in a new `refresh_runs` table and prints a (currently empty) run summary. A second start within 24h prints `Skipped: last run started at …; next run allowed at …` and records a `skipped` row. Failures record only the exception class. No database URL or secret is ever printed or stored.

## Key Decisions

| Decision | Choice | Why (1 sentence) | Alternatives not taken | Source | Confidence |
| -------- | ------ | ---------------- | ---------------------- | ------ | ---------- |
| Scope boundary [D] | Run control only: CLI, run table, guard, empty run-body seam. No source list, classifier, fetch or apply. One approved exception: declare the existing `uq_licenses_active_user` index on `License` and add `alembic check` to CI | Roadmap S-01 outcome and PRD refs FR-001/002/003. Those other parts belong to S-02 to S-04 | Stub a `Classifier` now — designs the interface ahead of S-03 | Human (confirmed 2026-12-07; was Roadmap; exception added 2026-12-07 after review) | high |
| Model placement [S] | `refresh/models.py` with its own `RefreshBase`. `migrations/env.py` targets both metadatas | AGENTS.md lets `refresh/` import only `Source`/`Limitation` from `models.py` | Add `RefreshRun` to `models.py` on the shared `Base` — breaks the import rule | Human (confirmed 2026-12-07; was Plan (AGENTS.md)) | high |
| Which runs count for the guard [S] | Only `running` and `succeeded`, measured from `started_at`. `failed` and `skipped` never block. A `running` row older than 6h is marked `failed` (`AbandonedRun`) | Retries can't push the window forward, the operator can re-run after a fix, and a hard-killed run blocks for at most 6h | Any recorded run counts — a failed run would lock the operator out for 24h; no stale cutoff — a hard-killed run blocks for the full interval | Human (confirmed 2026-12-07; stale cutoff added 2026-12-07 after review) | high |
| Recording skipped attempts [D] | Insert a `skipped` row for each denied start | Roadmap outcome says "every run is recorded" | Record only executed runs — loses the audit of attempts | Human (confirmed 2026-12-07; was Roadmap) | high |
| Concurrency / edge cases [S] | Guard check and `running` insert in one transaction under `pg_advisory_xact_lock` | Without it, two concurrent starts both pass the guard. Cheap, and touches no API tables | Unique partial index on `running` — also blocks after a crash until manual cleanup | Human (confirmed 2026-12-07; was Plan) | high |
| Interval configuration [S] | `--min-interval-hours` > `REFRESH_MIN_INTERVAL_HOURS` > 24. `0` disables the guard. No `--force` flag | FR-002 asks for a configurable interval. `0` is an explicit, auditable bypass (stored in the row) | Separate `--force` flag — a second bypass path for the same effect | Human (confirmed 2026-12-07; was PRD / Plan) | high |
| Entry point and exit codes [S] | `python -m refresh`. Exit 0 = completed or skipped, 1 = run/database failure, 2 = usage/config | Needs no packaging change (`py-modules` list). Skipped is an expected outcome for a future scheduler | Console script `azlimits-refresh` — needs setuptools package config; separate exit code for skipped | Human (confirmed 2026-12-07; was Plan) | high |
| Testing approach [S] | Static AST import-boundary test, plus a runtime SQL-capture write-boundary test, plus PostgreSQL lifecycle tests with an injected clock | AGENTS.md requires a test that asserts the write boundary. Static plus runtime covers both imports and actual SQL | Static test only — misses raw SQL to forbidden tables | Human (confirmed 2026-12-07; was Plan (AGENTS.md)) | high |

(Source `Plan` = recommended option taken by this run from codebase evidence or as the conservative default. Every `low` row and every `[D]` row sourced `Plan` is also listed under Open Risks. To override a decision, edit the row, set Source to `Human`, and re-run after a plan review — `Human` rows are kept.)

## Scope

**In scope:**
- `refresh/` package (`models`, `settings`, `run_guard`, `runs`, `summary`, `workflow`, `cli`, `__main__`)
- Alembic revision `20261207_01` creating `refresh_runs`; `env.py` metadata list
- Approved scope exception: `uq_licenses_active_user` declared on `License` (no migration); `alembic check` step in `pr-quality.yml`
- Tests: boundary (static and runtime), guard/settings units, PostgreSQL lifecycle, CLI
- README `## Refresh Workflow` section; `.env.example` entry

**Out of scope:**
- Source list (S-02), fetch and classify (S-03), reconcile and apply (S-04), hosted provider (S-06)
- Scheduler or unattended runner, any change to API deployment, `--force` flag

## Architecture / Approach

The CLI resolves `RunSettings` and calls `workflow.run_refresh(session_factory, settings, body)`. That has three steps:

1. `runs.begin_run`: advisory lock, then the pure `evaluate_guard`, then insert a `running` or `skipped` row.
2. Call `body(settings)`. It is a no-op in this slice.
3. `runs.finish_run` or `runs.fail_run`.

Each step runs in its own `with session_factory()` block, and only `refresh_runs` is touched.

## Phases at a Glance

| Phase     | What it delivers       | Key risk                  |
| --------- | ---------------------- | ------------------------- |
| 1. Package skeleton and run-record storage | `refresh_runs` table, separate metadata, static import-boundary test | `License` index declaration must match migration `20260806_01` exactly |
| 2. Run guard and run lifecycle | Guard, settings, run lifecycle, orchestrator with body seam, write-boundary SQL test | Transaction/lock sequencing on body failure |
| 3. Operator CLI and documentation | `python -m refresh` with switches, exit codes, no secret echo, README | Database driver error text leaking the URL |

**Prerequisites:** none (roadmap S-01 has no prerequisites). Needs a disposable PostgreSQL for `TEST_DATABASE_URL`.
**Complexity:** MEDIUM. It adds a new package, a migration, a CLI, concurrency-safe guard logic and two boundary tests, but touches no existing behavior.

## Open Risks & Assumptions

- S-02 (`refresh-source-list`) is queued after S-01 (operator decision, 2026-12-07), so its migration builds on `20261207_01`. `roadmap.md` records the sequencing.
- The 6h stale cutoff assumes no legitimate run lasts 6h. If S-05 (all 10 sources) gets close to that, raise `STALE_RUN_AFTER` or add a heartbeat.
- `failed` runs do not block a re-run (confirmed). Failure backoff is deliberately deferred to the unattended-runner decision: tracked as roadmap Open Question 4 (tied to Q3). Add it when the runner exists, not in S-01.
- A run in S-01 does nothing yet, but it still counts as a `succeeded` run for the guard. Operators testing locally should use `--min-interval-hours 0`.

## Warnings

- None.

## Success Criteria (Summary)

- The operator starts the workflow with `--llm-backend claude-code`. The run is recorded, and a second start within 24h is skipped with both timestamps shown.
- Tests prove the workflow imports nothing from the API and writes only `refresh_runs`.
- All AGENTS.md CI checks pass, with coverage ≥ 88%.
