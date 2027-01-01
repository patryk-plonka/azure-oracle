# Refresh Source List — Plan Brief

> Full plan: `context/changes/refresh-source-list/plan.md`
> Roadmap item: `S-02: operator can maintain the source list in the database, seeded from the POC report and the existing records' source URLs`
> Planned autonomously by /10a-plan — no interview. Review "Key Decisions" first.

## What & Why

The refresh workflow needs a machine-readable list of pages to crawl (PRD v2 FR-004). Today the sources exist only in the POC report §6 and implicitly in the `sources` rows behind the 93 seeded records. This slice puts the list in the database, seeds it, and gives the operator a way to maintain it without an admin UI. S-03 then picks its page from the list.

## Starting Point

S-01 delivered the `refresh/` package with its own `RefreshBase` metadata (already targeted by `migrations/env.py`), the `refresh_runs` table (head `20261207_01`), a `python -m refresh` CLI, and static plus runtime boundary tests. No source list exists.

## Desired End State

`uv run python -m refresh sources seed` fills a new `refresh_sources` table with 15 POC pages plus any other URL found in `sources`. It is idempotent and never overwrites. `sources list | add | remove` let the operator maintain the list. `python -m refresh` without a subcommand behaves exactly as before. Tests prove that only `refresh_sources` is written.

## Key Decisions

| Decision | Choice | Why (1 sentence) | Alternatives not taken | Source | Confidence |
| -------- | ------ | ---------------- | ---------------------- | ------ | ---------- |
| Scope boundary [D] | Storage, seed, and maintenance commands only. The run body does not read the list yet | Roadmap S-02 outcome and its single PRD ref FR-004. Consuming the list is S-03 | Also wire "pick one source" into `run_refresh` — pre-empts S-03's design | Roadmap | high |
| Storage [S] | New `refresh_sources` table on `RefreshBase` (url unique, title, source_type, origin, created_at). No FK to `sources`, no per-source state | PRD v2 Constraints: "the source list gets new storage"; AGENTS.md forbids altering columns the API reads; S-04 may delete `sources` rows | Add a `crawl` flag to `sources` — alters API-read limitation data; an FK to `sources` — breaks when S-04 deletes a source | PRD / AGENTS.md | high |
| Seed content [D] | POC §6 items 1–9 plus the 6 GitHub issues item 10 names (= the 15 URLs of the existing records), then any other `sources` URL. Repo issue-list pages are not seeded | Item 10 is "issues via `gh` CLI", not one page. The 6 named issues are exactly what the records cite (verified against the CSV) | Seed `github.com/Azure/acr/issues` and `…/azure-container-apps/issues` as list pages — discovery pages hold no limitation text and need a different fetch path (open in S-05) | Roadmap + PRD; item-10 reading is Plan | medium |
| Seeding mechanism [S] | Explicit, idempotent `sources seed` command (`ON CONFLICT DO NOTHING`, never overwrites) | Keeps the workflow out-of-band, testable, and re-runnable after records change | Alembic data migration — runs on every API deploy, duplicates the POC list into `migrations/`, can't re-run | Plan | high |
| Operator maintenance [D] | Subcommands under the existing entry point: `python -m refresh sources list|seed|add|remove` (hard delete) | Resolves roadmap Unknown "a workflow command, or seeding only" with the smallest command set that "maintains" a list | Seed only — the operator can't add or drop a page without SQL; a separate `python -m refresh.sources` module — second entry point; `enabled` flag instead of delete — state no slice needs yet | Plan | medium |
| Validation and edge cases [S] | URLs must be `https` with a host; trim whitespace and drop `#fragment`, nothing else. `source_type` limited to the 4 existing values (DB check). Invalid input exits 2; unknown URL on remove exits 1; source commands never touch `refresh_runs` or the interval setting | Matches existing `source_type` enum (`seed.py:60-65`) and CLI exit-code contract (`refresh/cli.py:30-32`) | Full URL canonicalisation (case, trailing slash, query) — risks merging distinct Learn pages | Plan | high |

(Source `Plan` = recommended option taken by this run from codebase evidence or as the conservative default. Every `low` row and every `[D]` row sourced `Plan` is also listed under Open Risks. To override a decision, edit the row, set Source to `Human`, and re-run after a plan review — `Human` rows are kept.)

## Scope

**In scope:**
- `RefreshSource` model + revision `20261209_01`; conftest TRUNCATE; metadata-ownership test widened
- `refresh/sources.py`: `POC_SOURCES`, `normalize_url`, `list_sources`, `seed_sources`, `add_source`, `remove_source`
- `sources` CLI subcommands, tests (unit, PostgreSQL, runtime write boundary), README section

**Out of scope:**
- Reading the list during a run (S-03), fetch/classify/apply (S-03/S-04), per-source state, enable/disable flag
- Any change to `sources`/`limitations`, `seed.py`, the run guard, or API deployment
- Seeding production (an explicit operator step after deploy)

## Architecture / Approach

`cli.main` → if `command == "sources"`: open a session from `create_session_factory()` → call one function in `refresh/sources.py` (one transaction each) → print the result. Otherwise the unchanged S-01 run path. `seed_sources` inserts `POC_SOURCES` (origin `poc_report`), then `SELECT`s `models.Source` and inserts missing URLs (origin `existing_record`). Every insert is `ON CONFLICT (url) DO NOTHING`.

## Phases at a Glance

| Phase     | What it delivers       | Key risk                  |
| --------- | ---------------------- | ------------------------- |
| 1. Source-list storage | `refresh_sources` table, migration, drift/round-trip and metadata tests | Constraint names drifting between model and migration (`alembic check`) |
| 2. Source-list operations | POC list, validation, seed/add/remove/list, runtime write-boundary test | Seed accidentally writing `sources` or overwriting operator edits |
| 3. Operator CLI and documentation | `python -m refresh sources …`, exit codes, README, manual smoke | Subparser change altering the no-subcommand run path |

**Prerequisites:** none per roadmap (S-01 is done; its head `20261207_01` is the base). Needs a disposable PostgreSQL for `TEST_DATABASE_URL`.
**Complexity:** MEDIUM — new table and migration, a seed that reads limitation data, and CLI subcommands, but no change to existing behavior.

## Open Risks & Assumptions

- **Assumption (seed content, item 10):** POC §6 item 10 is read as its 6 named issues, not the two repo issue-list pages. If the operator wants the list pages crawled for discovery, add them with `sources add` once S-05 settles the GitHub fetch path.
- **Assumption (maintenance commands):** the roadmap Unknown on how the operator edits the list is resolved as CLI subcommands with hard delete. Removing a source leaves its existing limitation records alone; whether they should go is S-04's reconcile question.
- Seed is additive: it never removes a list entry, even after S-04 deletes the matching `sources` row. Removal is always an explicit `sources remove`. This is intended.
- Production `refresh_sources` stays empty until the operator runs `sources seed` there. S-03 must report an empty list clearly.

## Warnings

- None.

## Success Criteria (Summary)

- The operator seeds the list once (15 POC pages plus any extra record URLs) and re-seeding changes nothing.
- The operator can list, add, and remove sources from the CLI. The run command is unchanged.
- Tests prove the workflow writes only `refresh_sources` here and never touches users, licenses, or tokens; full CI passes with coverage ≥ 88%.
