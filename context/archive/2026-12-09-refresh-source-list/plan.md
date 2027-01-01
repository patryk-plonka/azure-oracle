# Refresh Source List Implementation Plan

## Overview

Roadmap S-02 (PRD v2 FR-004): give the refresh workflow a machine-readable source list in the database. The list is seeded from the 10 sources in `concept/azure_limitations_POC_report.md` §6 and from the source URLs of the records already stored. The operator maintains it with `python -m refresh sources …` subcommands. No admin UI or API endpoint is added (PRD v2 Non-Goals). S-03 (`classify-one-source`) will read this list to pick the page it fetches.

## Current State Analysis

- The refresh package exists (S-01, archived at `context/archive/2026-12-07-refresh-run-guard/`). Its tables live on a dedicated `RefreshBase` (`refresh/models.py:17`), and `migrations/env.py` already targets `[Base.metadata, RefreshBase.metadata]`, so a new table on `RefreshBase` is picked up by autogenerate and `alembic check` with no `env.py` change.
- The Alembic head is `20261207_01` (`migrations/versions/20261207_01_create_refresh_runs.py`). The roadmap records that S-02's revision builds on it (one head).
- `models.Source` (`models.py:26-33`) is limitation data: `url` (unique), `title`, `source_type`. The API reads it through `limitations.source_id`. It holds one row per page that backs a record. For the 93 seeded records that is 15 URLs: POC §6 items 1–9 plus the 6 GitHub issues named in item 10 (verified against `concept/azure_limitations_db.csv`).
- POC §6 item 10 is not one page. It is "Product GitHub repo issues via `gh` CLI" for ACR (#790, #381) and Container Apps (#801, #611, #488, #1151). Exactly those 6 issue URLs appear in the existing records.
- `source_type` values in use are `learn_docs`, `learn_troubleshoot`, `github_docs_repo`, `github_repo_issue` (`seed.py:60-65`).
- The operator CLI (`refresh/cli.py:37-57`) has no subcommands. `python -m refresh [--llm-backend …] [--min-interval-hours …]` starts a guarded run. Exit codes: 0 ok/skipped, 1 failure, 2 usage/config (`refresh/cli.py:30-32`). Errors print only exception class names (`refresh/cli.py:116-118`).
- Boundary tests: the static import test (`tests/test_refresh_boundary.py`) asserts `RefreshBase.metadata.tables == {"refresh_runs"}` (line 90-91). That assertion must be widened. The runtime SQL-capture write-boundary test (`tests/test_refresh_workflow.py:256-288`) is the pattern to copy for source commands.
- `tests/conftest.py:50-56` TRUNCATEs every table, `refresh_runs` included. `refresh_sources` must be added.
- No machine-readable source list exists anywhere. `seed.py` is deprecated (PRD v2 Constraints) and must not be reused or imported (it is in `FORBIDDEN_MODULES`).

## Desired End State

- A new `refresh_sources` table, owned by the workflow, holds the crawl list: URL, title, source type, origin, and creation time.
- `uv run python -m refresh sources seed` inserts the POC sources and every URL in `sources` that is not listed yet. It never changes or deletes an existing list entry, and never writes `sources`/`limitations`. Running it twice reports `added: 0` the second time.
- `uv run python -m refresh sources list` prints the list. `sources add <url> --title … --source-type …` adds an entry. `sources remove <url>` removes one.
- `uv run python -m refresh` with no subcommand behaves exactly as in S-01 (all existing CLI tests pass unchanged).
- Tests prove that source commands write only `refresh_sources`, read `sources` only during seed, and never touch users, licenses, tokens, lifecycle events, auth grants, or OAuth state.

### Key Discoveries:

- `RefreshBase` + `env.py` metadata list already exist: `refresh/models.py:17`, `migrations/env.py:16`.
- Static metadata assertion to update: `tests/test_refresh_boundary.py:90-91`.
- Runtime write-boundary pattern (`captured_sql` fixture, `WRITE_TARGET` regex): `tests/test_refresh_workflow.py:256-288`.
- Idempotent insert pattern: `insert(...).on_conflict_do_…(index_elements=[…])` in `seed.py:181-190` (pattern only; `seed.py` itself is not imported).
- Safe CLI error handling: `refresh/cli.py:114-118`.
- Migration round-trip with `finally` re-upgrade: `tests/test_refresh_runs_migration.py:34-49`.

## What We're NOT Doing

- No fetching, classifying, or reading the list during a run. S-03 consumes it. `refresh/workflow.py` is unchanged.
- No change to `sources` or `limitations` (structure or rows). Seed only reads `sources`.
- No foreign key from `refresh_sources` to `sources`. S-04 may delete `sources` rows, and the crawl list must not depend on them.
- No per-source state (last fetched, enabled flag, ETag, failure count). Add it in S-04/S-05 when a run needs it.
- No GitHub issue-list discovery pages (`https://github.com/Azure/acr/issues`, `https://github.com/microsoft/azure-container-apps/issues`). See Key Decisions in the brief.
- No admin UI, API endpoint, or new product role (PRD v2 Non-Goals, Access Control).
- No change to `seed.py` (deprecated) and no Alembic data migration.
- No URL canonicalisation beyond trimming whitespace and dropping a `#fragment` (no trailing-slash, case, or query rewriting).

## Implementation Approach

Three phases: storage first, then pure-ish operations over a session, then the CLI and docs.

- **Storage:** `RefreshSource` on `RefreshBase` in `refresh/models.py`, created by revision `20261209_01`. Check constraints restrict `source_type` to the four existing values and `origin` to `poc_report | existing_record | operator`.
- **Operations:** a new `refresh/sources.py` holds the static POC list (a typed tuple, the machine-readable form of POC §6) and four functions: `list_sources`, `seed_sources`, `add_source`, `remove_source`. Each opens its own transaction on a session passed in by the CLI from `create_session_factory()`, as `refresh/runs.py` does.
- **CLI:** an optional `sources` subparser on the existing parser. With no subcommand, `main` follows the current run path unchanged. Source commands are dispatched *before* the min-interval resolution and never touch `refresh_runs` or the run guard.

**Runner-up (not chosen): seed with an Alembic data migration.** It would run automatically on every Railway deploy (`railway.json` runs `alembic upgrade head`). That ties source-list content to the API deploy (PRD v2: "API deployment unaffected"), needs the POC list duplicated into `migrations/`, and cannot be re-run after records change. An explicit, idempotent command keeps the workflow out-of-band, is unit-testable, and can be re-run any time.

## Critical Implementation Details

**State sequencing:** in `main`, dispatch on `args.command == "sources"` before `resolve_min_interval`. Otherwise an invalid `REFRESH_MIN_INTERVAL_HOURS` would break `sources list`, and a sources command could touch the run path.

**Seed never overwrites:** `seed` uses `ON CONFLICT (url) DO NOTHING`. An entry the operator added or re-titled is never rewritten. A POC URL that is also in `sources` is inserted once, with origin `poc_report` (POC entries are inserted first).

## Phase 1: Source-list storage

### Overview

Add the `refresh_sources` table on the workflow's own metadata, wire it into test cleanup, and widen the boundary and drift tests.

### Changes Required:

#### 1. Source-list model

**File**: `refresh/models.py`

**Intent**: Declare the crawl list as a workflow-owned table so `refresh/` never needs a new column on the API's `Source`.

**Contract**: `class SourceOrigin(StrEnum)`: `POC_REPORT = "poc_report"`, `EXISTING_RECORD = "existing_record"`, `OPERATOR = "operator"`. `SOURCE_TYPES: tuple[str, ...] = ("learn_docs", "learn_troubleshoot", "github_docs_repo", "github_repo_issue")`. `class RefreshSource(RefreshBase)`, `__tablename__ = "refresh_sources"`, with columns:
- `id` UUID PK (default `uuid4`)
- `url` Text not null, unique (constraint `uq_refresh_sources_url`)
- `title` Text not null, check `ck_refresh_sources_title_not_blank`: `btrim(title) <> ''`
- `source_type` `String(64)` not null, check `ck_refresh_sources_source_type_allowed`: `source_type IN (<the four values>)`
- `origin` `String(32)` not null, check `ck_refresh_sources_origin_allowed`: `origin IN ('poc_report','existing_record','operator')`
- `created_at` timestamptz not null, `server_default=func.now()`

#### 2. Alembic revision

**File**: `migrations/versions/20261209_01_create_refresh_sources.py`

**Intent**: Create and drop `refresh_sources` (table, unique constraint, check constraints), following the style of `20261207_01`. Additive only.

**Contract**: `revision = "20261209_01"`, `down_revision = "20261207_01"`. No `env.py` change (it already targets `RefreshBase.metadata`). Constraint names in the migration must match the model exactly, so `alembic check` reports no drift.

#### 3. Test cleanup

**File**: `tests/conftest.py`

**Intent**: Add `refresh_sources` to the `TRUNCATE` list in `clean_test_database`.

**Contract**: The TRUNCATE statement also names `refresh_sources`.

#### 4. Boundary and migration tests

**File**: `tests/test_refresh_boundary.py`, `tests/test_refresh_sources_migration.py` (new)

**Intent**: Keep the metadata-ownership assertion exact, and prove the revision round-trips and has no drift.

**Contract**:
- `test_refresh_metadata_owns_only_refresh_tables` asserts `{"refresh_runs", "refresh_sources"}`.
- The new migration test upgrades to head and checks that `refresh_sources` exists with `uq_refresh_sources_url` and the three check constraints. It downgrades to `20261207_01`, checks that `refresh_sources` is gone and `refresh_runs` is still there, and re-upgrades to head in a `finally` block (pattern: `tests/test_refresh_runs_migration.py:34-49`). It reuses that file's `_alembic` helper pattern.
- The existing `test_full_metadata_has_no_autogenerate_drift` (`tests/test_refresh_runs_migration.py:66-68`) covers drift for the new table. No new drift test is needed, but it must pass.

### Success Criteria:

#### Automated Verification:

- `uv run ruff check .` and `uv run ruff format --check .` pass
- `uv run mypy .` passes (strict override applies to `refresh.*`)
- `uv run pytest tests/test_refresh_boundary.py -v` passes without `TEST_DATABASE_URL`, and asserts the refresh metadata is exactly `{"refresh_runs", "refresh_sources"}`
- `uv run pytest tests/test_refresh_sources_migration.py tests/test_refresh_runs_migration.py -v` passes against `TEST_DATABASE_URL` (round trip to `20261207_01` and back; full-metadata drift test reports no diff)
- `DATABASE_URL="$TEST_DATABASE_URL" uv run alembic upgrade head && DATABASE_URL="$TEST_DATABASE_URL" uv run alembic check` reports no pending changes (disposable DB only)
- `uv run alembic heads` lists exactly one head, `20261209_01`

---

## Phase 2: Source-list operations

### Overview

Add `refresh/sources.py` with the static POC list and the four operations, all tested against PostgreSQL, including a runtime write-boundary test.

### Changes Required:

#### 1. POC source list (machine-readable)

**File**: `refresh/sources.py`

**Intent**: Turn POC report §6 into data the seed can insert. Item 10 ("Product GitHub repo issues") expands to the 6 issues it names, which are the pages the existing records cite.

**Contract**: `@dataclass(frozen=True) class SourceSpec: url: str; title: str; source_type: str`. `POC_SOURCES: tuple[SourceSpec, ...]` with exactly these 15 entries (titles and types as in `concept/azure_limitations_db.csv`):

| # | URL | source_type |
|---|---|---|
| 1 | `https://learn.microsoft.com/en-us/azure/azure-resource-manager/management/azure-subscription-service-limits` | learn_docs |
| 2 | `https://learn.microsoft.com/en-us/troubleshoot/azure/firewall/firewall-known-issues` | learn_troubleshoot |
| 3 | `https://learn.microsoft.com/en-us/azure/storage/blobs/secure-file-transfer-protocol-known-issues` | learn_docs |
| 4 | `https://learn.microsoft.com/en-us/azure/azure-resource-manager/troubleshooting/common-deployment-errors` | learn_troubleshoot |
| 5 | `https://learn.microsoft.com/en-us/troubleshoot/azure/virtual-machines/windows/move-resources-resource-type-not-supported` | learn_troubleshoot |
| 6 | `https://learn.microsoft.com/en-us/troubleshoot/azure/site-recovery/getting-started/unsupported-features-and-platforms-post-upgrade` | learn_troubleshoot |
| 7 | `https://learn.microsoft.com/en-us/azure/aks/quotas-skus-regions` | learn_docs |
| 8 | `https://learn.microsoft.com/en-us/azure/azure-functions/functions-scale` | learn_docs |
| 9 | `https://github.com/MicrosoftDocs/azure-stack-docs/blob/main/azure-local/known-issues.md` | github_docs_repo |
| 10a–f | `https://github.com/Azure/acr/issues/790`, `…/acr/issues/381`, `https://github.com/microsoft/azure-container-apps/issues/801`, `…/611`, `…/488`, `…/1151` | github_repo_issue |

#### 2. URL validation

**File**: `refresh/sources.py`

**Intent**: Reject entries the fetcher could never use, and stop near-duplicates caused by whitespace or fragments.

**Contract**: `class SourceListError(ValueError)` (messages name the problem and the URL, never env or DB values). `normalize_url(raw: str) -> str` trims whitespace, requires scheme `https` and a non-empty host (`urllib.parse.urlsplit`), and drops the fragment. Everything else is kept verbatim. Otherwise it raises `SourceListError`. `validate_source_type(value: str) -> str` raises unless `value in SOURCE_TYPES`.

#### 3. Operations

**File**: `refresh/sources.py`

**Intent**: The four operator actions, each in one transaction on a caller-provided session (pattern: `refresh/runs.py:30-57`).

**Contract**:
- `list_sources(session: Session) -> list[RefreshSource]`: all entries ordered by `url`.
- `seed_sources(session: Session, poc: Sequence[SourceSpec] = POC_SOURCES) -> SeedResult`. In one transaction it inserts every POC spec (origin `poc_report`), then every `models.Source` row not yet listed (origin `existing_record`, title and source_type copied). Every insert uses `ON CONFLICT (url) DO NOTHING`. A `Source` row whose URL fails `normalize_url` or whose `source_type` is not allowed is skipped and reported, not inserted. `@dataclass(frozen=True) class SeedResult: added: int; already_listed: int; skipped: tuple[str, ...]` (reasons with URL). Counting is over the *union of candidate URLs, deduplicated by normalized URL* (a URL in both `POC_SOURCES` and `sources` is one candidate): `added` = candidates inserted by this call, `already_listed` = candidates already in `refresh_sources` before the call, `skipped` = invalid `sources` rows; `added + already_listed + len(skipped)` equals the number of distinct candidates. Use `INSERT … ON CONFLICT DO NOTHING RETURNING url` to count inserts.
- `add_source(session: Session, url: str, title: str, source_type: str) -> bool`: validates, inserts with origin `operator`, and returns `False` when the URL was already listed (no change).
- `remove_source(session: Session, url: str) -> bool`: deletes the entry by normalized URL and returns `False` when none matched. It never touches `sources` or `limitations`.

Imports allowed: `from models import Source` only (AGENTS.md boundary).

#### 4. Tests

**File**: `tests/test_refresh_sources.py` (new)

**Intent**: Cover validation without a database, and operations and the write boundary against PostgreSQL.

**Contract**: Unit tests (no DB) for `normalize_url` (trims, drops fragment, rejects `http://`, `ftp://`, relative, empty host, blank) and `validate_source_type`. Also a static check that `POC_SOURCES` has 15 unique URLs that all pass `normalize_url` and have allowed types. DB tests (`clean_test_database`) listed under Success Criteria. The write-boundary test reuses the `captured_sql` / `WRITE_TARGET` approach from `tests/test_refresh_workflow.py:256-288`. Move that fixture and regex into `tests/conftest.py` (or a shared helper module) instead of duplicating it, and update `test_refresh_workflow.py` to use the shared copy.

### Success Criteria:

#### Automated Verification:

- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` pass
- `uv run pytest tests/test_refresh_boundary.py -v` passes (`refresh/sources.py` imports only `Source` from `models`)
- Validation unit tests in `tests/test_refresh_sources.py` pass without `TEST_DATABASE_URL`
- DB test: on an empty database, `seed_sources` adds 15 entries, all with origin `poc_report`; a second call returns `added == 0, already_listed == 15`
- DB test: with `sources` holding the 15 POC URLs plus one extra URL, `seed_sources` adds 16. The extra one has origin `existing_record` with its title and type copied, and the `sources`/`limitations` row counts and values are unchanged
- DB test: a `Source` row with a non-https URL or an unknown `source_type` is skipped and listed in `SeedResult.skipped`, not inserted
- DB test: an operator-renamed entry (title changed via `add_source`/direct update) keeps its title after `seed_sources`
- DB test: `add_source` inserts with origin `operator`, returns `False` for a duplicate (including the same URL with a `#fragment` or surrounding whitespace), and raises `SourceListError` for an invalid URL or source type
- DB test: `remove_source` deletes the entry and returns `False` for an unknown URL; seeded `sources`/`limitations` rows remain
- Runtime write-boundary DB test: across seed, add, list, and remove, captured SQL writes only `refresh_sources` and never mentions any of `users, licenses, tokens, lifecycle_events, auth_grants, oauth_states`. `sources` appears only in `SELECT` statements
- `uv run pytest tests/test_refresh_workflow.py -v` still passes after moving the shared SQL-capture helper
- DB test: with `sources` holding the 15 POC URLs plus one extra URL and `refresh_sources` empty, `seed_sources` returns `added == 16, already_listed == 0, skipped == ()` (POC/`sources` overlap counted once); a second call returns `added == 0, already_listed == 16`

---

## Phase 3: Operator CLI and documentation

### Overview

Expose the operations as `python -m refresh sources …` without changing the existing run command, and document them.

### Changes Required:

#### 1. CLI subcommands

**File**: `refresh/cli.py`

**Intent**: Give the operator a way to maintain the list (roadmap S-02 Unknown) through the existing entry point.

**Contract**:
- `build_parser()` adds `add_subparsers(dest="command", required=False)` with one `sources` parser, which has its own required sub-subparsers: `list`, `seed`, `add <url> --title TEXT --source-type {SOURCE_TYPES}` (both required), and `remove <url>`. Top-level `--llm-backend`/`--min-interval-hours` stay as they are.
- `main(...)`: after parsing, if `args.command == "sources"`, it calls `_run_sources(args, session_factory_builder)` and returns, **before** `resolve_min_interval`. Otherwise the S-01 path is unchanged.
- Output and exit codes:
  - `list`: one line per entry, `<source_type>\t<origin>\t<url>\t<title>`, then `<N> source(s).`; exit 0.
  - `seed`: `Seeded source list: added <a>, already listed <b>, skipped <c>.`, plus one indented line per skip reason; exit 0.
  - `add`: `Added <url>.` or `Already listed: <url>.`; exit 0.
  - `remove`: `Removed <url>.` exits 0; `Not in the source list: <url>.` exits 1.
  - `SourceListError` → `Invalid source: <message>` on stderr, exit 2.
  - `DatabaseConfigurationError`/`SQLAlchemyError` → `Database unavailable (<ClassName>).` on stderr, exit 1. Same rule as `refresh/cli.py:116-118`; never the URL or message.
- Source commands never create a `refresh_runs` row.

#### 2. CLI tests

**File**: `tests/test_refresh_cli.py`

**Intent**: Prove the new subcommands and that the old path did not change.

**Contract**: Existing tests stay unchanged and pass. New tests are listed under Success Criteria.

#### 3. Operator documentation

**File**: `README.md`

**Intent**: Document the source list in the `## Refresh Workflow` section: the table's purpose, the four commands with examples, that `seed` is idempotent and never overwrites, the origins, and that removing a source does not delete its limitation records (S-04 decides that).

**Contract**: New `### Source list` subsection under `## Refresh Workflow`. Update the sentence "writes only limitation data plus its own `refresh_runs` table" to name `refresh_sources` too.

### Success Criteria:

#### Automated Verification:

- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` pass
- All pre-existing tests in `tests/test_refresh_cli.py` pass unmodified
- CLI unit test (no DB, monkeypatched operations): `sources seed` prints `Seeded source list: added 15, already listed 0, skipped 0.` and exits 0
- CLI unit test: `sources remove <unknown>` exits 1 with `Not in the source list:`; `sources add ftp://x --title t --source-type learn_docs` exits 2 with `Invalid source:`; `sources add` with an unknown `--source-type` exits 2 (argparse choice)
- CLI unit test: `sources list` with `REFRESH_MIN_INTERVAL_HOURS=soon` in `env` exits 0 (source commands skip interval resolution)
- CLI unit test: a session-factory builder that raises `OperationalError` containing `postgresql://user:s3cret@host/db` makes every source subcommand exit 1 with `Database unavailable (OperationalError).`, and `s3cret` appears in neither stdout nor stderr
- CLI DB test (`clean_test_database`): `sources seed`, then `sources list`, prints 15 entries; `sources seed` again prints `added 0, already listed 15`; afterwards `SELECT count(*) FROM refresh_runs` is 0
- `uv run python -m refresh sources --help` exits 0 and lists `list`, `seed`, `add`, `remove`; `uv run python -m refresh --help` still lists `--llm-backend` and `--min-interval-hours`
- Full CI command set from AGENTS.md passes (ruff, format, mypy, pytest with branch coverage ≥ 88, `alembic check`, `pip-audit`; no new dependencies expected)

#### Manual Verification:

- Operator smoke run against a **disposable local Postgres**. Do not use Railway or Neon production.
  1. Set `DATABASE_URL` to the disposable database and run `uv run alembic upgrade head`. Expect the upgrade to finish at `20261209_01` (check with `uv run alembic current`).
  2. Optional, to exercise the `existing_record` path: insert one row into `sources` with `psql`, e.g. `INSERT INTO sources (id, url, title, source_type) VALUES (gen_random_uuid(), 'https://learn.microsoft.com/en-us/azure/container-apps/quotas', 'Container Apps quotas', 'learn_docs');`.
  3. Run `uv run python -m refresh sources seed`. Expect `Seeded source list: added 15, already listed 0, skipped 0.` (16 if you did step 2).
  4. Run it again. Expect `added 0` and `already listed` equal to the previous `added`.
  5. Run `uv run python -m refresh sources list`. Expect the 15 POC URLs from the plan's Phase 2 table (origin `poc_report`), plus the step 2 row as `existing_record`, then `<N> source(s).`
  6. Run `uv run python -m refresh sources add "https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans#limits" --title "App Service plans" --source-type learn_docs`. Expect `Added https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans.` (fragment dropped). Run it again and expect `Already listed: …`.
  7. Run `uv run python -m refresh sources remove https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans`. Expect `Removed …`. Run it again: expect `Not in the source list: …` and exit code 1 (`echo $?` / `$LASTEXITCODE`).
  8. In `psql`, run `SELECT count(*) FROM refresh_runs;` and expect it unchanged by steps 3–7. Run `SELECT count(*) FROM sources;` and expect it unchanged since step 2.
  9. Confirm the terminal output never shows the database URL or password.

---

## Testing Strategy

### Unit Tests:

- `normalize_url` / `validate_source_type` edge cases; `POC_SOURCES` integrity (15 unique, valid).
- CLI parsing, output, and exit codes for every subcommand; no-subcommand path unchanged; interval env ignored for source commands; no secret echo.
- Static import boundary and metadata ownership.

### Integration Tests:

- Migration round trip `20261209_01` ⇄ `20261207_01`; full-metadata drift is empty.
- Seed idempotence, `existing_record` union, skip of invalid `Source` rows, no overwrite of operator edits.
- Add/remove semantics, including fragment/whitespace duplicates.
- Runtime write boundary: only `refresh_sources` written; `sources` only read; no auth tables mentioned.
- CLI end-to-end seed → list → seed, with no `refresh_runs` row created.

### Manual Testing Steps:

1. Follow the Phase 3 Manual Verification checklist (disposable database only).

## Performance Considerations

The list holds tens of rows. Seed is one transaction with at most ~20 single-row inserts plus one `SELECT` on `sources`. It takes no lock beyond row-level inserts on `refresh_sources`, so API search (< 800 ms p95) is unaffected. The `url` unique index serves conflict detection and removal.

## Migration Notes

Revision `20261209_01` is additive (one new table). Downgrade drops it. No existing table changes. Production gets the empty table through the existing `alembic upgrade head` in `railway.json` at the next API deploy, which is harmless because the API never reads it. The list stays empty until the operator runs `python -m refresh sources seed` against the target database. Doing that in production is an explicit operator step, not part of this plan's verification.

## References

- Roadmap item: `S-02` in `context/foundation/roadmap.md`
- PRD: `context/foundation/prd.md` (FR-004; Constraints "Storage", "Privilege"; Open Question 1)
- POC sources: `concept/azure_limitations_POC_report.md` §6; existing record URLs: `concept/azure_limitations_db.csv`
- Previous slice: `context/archive/2026-12-07-refresh-run-guard/plan.md`
- Model / metadata pattern: `refresh/models.py:17-51`, `migrations/env.py:16`
- Migration style: `migrations/versions/20261207_01_create_refresh_runs.py`
- Transaction-per-operation pattern: `refresh/runs.py:30-57`
- CLI error pattern: `refresh/cli.py:114-118`
- Write-boundary test pattern: `tests/test_refresh_workflow.py:256-288`

## Addenda

- 2026-12-09 (impl-review F1): `normalize_url` turns a `ValueError` from `urlsplit` (e.g. `https://[::1`) into `SourceListError("URL is malformed: …")`, so `seed` skips such `sources` rows and `add`/`remove` exit 2 with `Invalid source:`.
- 2026-12-09 (impl-review F2): `normalize_url` rejects URLs with a username or password (`URL must not contain credentials.`, URL not echoed), so no credential is stored in or printed from the source list.
- 2026-12-09 (impl-review F3): rebuilding the URL with `urlunsplit` also lowercases the scheme and drops an empty `?`. This narrows "no … case, or query rewriting" under What We're NOT Doing; the README states it.

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Source-list storage

#### Automated

- [x] 1.1 `uv run ruff check .` and `uv run ruff format --check .` pass — 8e6ef84
- [x] 1.2 `uv run mypy .` passes (strict override applies to `refresh.*`) — 8e6ef84
- [x] 1.3 `uv run pytest tests/test_refresh_boundary.py -v` passes without `TEST_DATABASE_URL`, and asserts the refresh metadata is exactly `{"refresh_runs", "refresh_sources"}` — 8e6ef84
- [x] 1.4 `uv run pytest tests/test_refresh_sources_migration.py tests/test_refresh_runs_migration.py -v` passes against `TEST_DATABASE_URL` (round trip to `20261207_01` and back; full-metadata drift test reports no diff) — 8e6ef84
- [x] 1.5 `DATABASE_URL="$TEST_DATABASE_URL" uv run alembic upgrade head && DATABASE_URL="$TEST_DATABASE_URL" uv run alembic check` reports no pending changes (disposable DB only) — 8e6ef84
- [x] 1.6 `uv run alembic heads` lists exactly one head, `20261209_01` — 8e6ef84

### Phase 2: Source-list operations

#### Automated

- [x] 2.1 `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` pass — 665271a
- [x] 2.2 `uv run pytest tests/test_refresh_boundary.py -v` passes (`refresh/sources.py` imports only `Source` from `models`) — 665271a
- [x] 2.3 Validation unit tests in `tests/test_refresh_sources.py` pass without `TEST_DATABASE_URL` — 665271a
- [x] 2.4 DB test: on an empty database, `seed_sources` adds 15 entries, all with origin `poc_report`; a second call returns `added == 0, already_listed == 15` — 665271a
- [x] 2.5 DB test: with `sources` holding the 15 POC URLs plus one extra URL, `seed_sources` adds 16. The extra one has origin `existing_record` with its title and type copied, and the `sources`/`limitations` row counts and values are unchanged — 665271a
- [x] 2.6 DB test: a `Source` row with a non-https URL or an unknown `source_type` is skipped and listed in `SeedResult.skipped`, not inserted — 665271a
- [x] 2.7 DB test: an operator-renamed entry (title changed via `add_source`/direct update) keeps its title after `seed_sources` — 665271a
- [x] 2.8 DB test: `add_source` inserts with origin `operator`, returns `False` for a duplicate (including the same URL with a `#fragment` or surrounding whitespace), and raises `SourceListError` for an invalid URL or source type — 665271a
- [x] 2.9 DB test: `remove_source` deletes the entry and returns `False` for an unknown URL; seeded `sources`/`limitations` rows remain — 665271a
- [x] 2.10 Runtime write-boundary DB test: across seed, add, list, and remove, captured SQL writes only `refresh_sources` and never mentions any of `users, licenses, tokens, lifecycle_events, auth_grants, oauth_states`. `sources` appears only in `SELECT` statements — 665271a
- [x] 2.11 `uv run pytest tests/test_refresh_workflow.py -v` still passes after moving the shared SQL-capture helper — 665271a
- [x] 2.12 DB test: with `sources` holding the 15 POC URLs plus one extra URL and `refresh_sources` empty, `seed_sources` returns `added == 16, already_listed == 0, skipped == ()` (POC/`sources` overlap counted once); a second call returns `added == 0, already_listed == 16` — 665271a

### Phase 3: Operator CLI and documentation

#### Automated

- [x] 3.1 `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` pass — 7cc7330
- [x] 3.2 All pre-existing tests in `tests/test_refresh_cli.py` pass unmodified — 7cc7330
- [x] 3.3 CLI unit test (no DB, monkeypatched operations): `sources seed` prints `Seeded source list: added 15, already listed 0, skipped 0.` and exits 0 — 7cc7330
- [x] 3.4 CLI unit test: `sources remove <unknown>` exits 1 with `Not in the source list:`; `sources add ftp://x --title t --source-type learn_docs` exits 2 with `Invalid source:`; `sources add` with an unknown `--source-type` exits 2 (argparse choice) — 7cc7330
- [x] 3.5 CLI unit test: `sources list` with `REFRESH_MIN_INTERVAL_HOURS=soon` in `env` exits 0 (source commands skip interval resolution) — 7cc7330
- [x] 3.6 CLI unit test: a session-factory builder that raises `OperationalError` containing `postgresql://user:s3cret@host/db` makes every source subcommand exit 1 with `Database unavailable (OperationalError).`, and `s3cret` appears in neither stdout nor stderr — 7cc7330
- [x] 3.7 CLI DB test (`clean_test_database`): `sources seed`, then `sources list`, prints 15 entries; `sources seed` again prints `added 0, already listed 15`; afterwards `SELECT count(*) FROM refresh_runs` is 0 — 7cc7330
- [x] 3.8 `uv run python -m refresh sources --help` exits 0 and lists `list`, `seed`, `add`, `remove`; `uv run python -m refresh --help` still lists `--llm-backend` and `--min-interval-hours` — 7cc7330
- [x] 3.9 Full CI command set from AGENTS.md passes (ruff, format, mypy, pytest with branch coverage ≥ 88, `alembic check`, `pip-audit`; no new dependencies expected) — 7cc7330

#### Manual

- [ ] 3.10 Operator smoke run against a **disposable local Postgres**. Do not use Railway or Neon production.
