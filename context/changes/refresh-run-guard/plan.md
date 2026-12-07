# Refresh Run Guard Implementation Plan

## Overview

Roadmap slice S-01. We add the refresh workflow as its own application: a new `refresh/` package started with `uv run python -m refresh`. It has an LLM-backend switch (only `claude-code` for now) and a configurable minimum interval between runs (default 24h). It also gets a `refresh_runs` table. Every start is recorded. A start inside the interval is skipped with a message that gives the last run time and the next allowed time. The run body is an empty seam in this slice; S-03 and S-04 fill it with fetch, classify and apply. This slice also sets up the module boundary and the write-boundary test that every later slice depends on.

## Current State Analysis

- No `refresh/` package exists. Data only got into the database through `seed.py`, which is deprecated (`README.md:14`).
- `models.py` holds a single `Base` (`models.py:20`) used by both API and limitation tables. Alembic autogenerate targets only `models.Base.metadata` (`migrations/env.py:13`).
- `database.py` gives a URL validator that never puts the URL in its error messages (`database.py:14-31`) and gives `create_session_factory()` (`database.py:42`). Neither imports anything from the API.
- Alembic head is `20260807_01` (`migrations/versions/20260807_01_split_oauth_state_from_auth_grants.py:13`). Migrations are hand-written with `op.create_table` and named indexes and constraints.
- `uv run alembic check` already fails on the current head: autogenerate proposes `remove_index('uq_licenses_active_user')` because that partial unique index (created in `20260806_01`) is not declared on `License` in `models.py` (verified against a disposable Postgres 16 on 2026-12-07). This drift is pre-existing and belongs to the API models. Left alone, any future `alembic revision --autogenerate` would propose dropping the one-active-license-per-user index. The operator explicitly allowed fixing it in this slice (2026-12-07); see Phase 1 §5.
- `pyproject.toml` already turns on strict mypy (`disallow_untyped_defs`, `disallow_incomplete_defs`) for `refresh.*`. The setuptools `py-modules` list does not include a `refresh` package, so `python -m refresh` run from the repo root is the zero-config entry point.
- Tests: the PostgreSQL fixtures `test_engine` / `clean_test_database` in `tests/conftest.py:36-55` run migrations to head and `TRUNCATE` a fixed table list. Tests that use no database fixture collect and run without `TEST_DATABASE_URL`.
- AGENTS.md allows the workflow to import only `models` (`Source`, `Limitation`), `database` and `schemas`. It must never touch `User`/`License`/`Token`/`LifecycleEvent`/`AuthGrant`/`OAuthState`, and a test must assert this.

## Desired End State

- `uv run python -m refresh --llm-backend claude-code` (with `DATABASE_URL` set):
  - with no prior run, or when the last counted run started more than the interval ago: records a `running` row, runs the (empty) body, marks the row `succeeded`, prints a run summary (all counts zero), and exits 0;
  - when a counted run started inside the interval: records a `skipped` row and prints `Skipped: last run started at <ISO UTC>; next run allowed at <ISO UTC>.`, then exits 0;
  - when the body raises: marks the row `failed`, stores only the exception class name, prints a generic failure line, and exits 1.
- The interval can be set with `--min-interval-hours` (CLI) > `REFRESH_MIN_INTERVAL_HOURS` (env) > `24`. `0` turns the guard off.
- No database URL or password appears in stdout, stderr or the `refresh_runs` row.
- Verify with `uv run pytest tests/ -v --cov --cov-branch` (with `TEST_DATABASE_URL`) and the CI checks listed in AGENTS.md.

### Key Discoveries:

- `models.Base` is the API's declarative base. Importing it from `refresh/` breaks the "Source and Limitation only" import rule, so the run table gets its own declarative base (`refresh/models.py`). `migrations/env.py` then passes both metadatas, as a list, to `target_metadata` (`migrations/env.py:13`).
- `seed.py:251` (`main()` with argparse and print) is the existing operator-CLI pattern. `onboarding_cli.py:28` (`OnboardingCliError`, "never includes sensitive request data") is the pattern for safe error messages.
- `LifecycleEvent.metadata_json: Text` (`models.py:127`) is the existing pattern for JSON payloads, so the run summary is stored as `summary_json: Text`.
- Roadmap S-02 (`refresh-source-list`) is queued after S-01 finishes (operator decision, 2026-12-07; recorded in the roadmap). S-02's revision therefore builds on `20261207_01`, and there is no two-heads risk.

## What We're NOT Doing

- No source list, fetching, `Classifier` protocol, LLM calls, reconcile or apply. Those are S-02 to S-04. The run body is an empty seam.
- No `--force` flag. `--min-interval-hours 0` is the explicit bypass, which is FR-002 configuration.
- No scheduler, CI job or Railway service for the workflow. The unattended runner is an open roadmap question and does not block this slice. The API deployment (`railway.json`) stays untouched.
- No console-script entry or setuptools packaging change. `python -m refresh` is enough.
- No change to `Source`/`Limitation` columns or to any API module, **with one explicit, operator-approved exception (2026-12-07):** declaring the existing `uq_licenses_active_user` partial index on `License` in `models.py` (Phase 1 §5). It is a metadata-only declaration: no migration and no database or behavior change.

## Implementation Approach

We use a separate package with its own declarative base, plus one hand-written Alembic revision. Guard logic is a pure function (time is injected) so it can be unit-tested without a database. A thin `runs` module does the database work: an advisory-locked guard-and-insert, then finish or fail. `workflow.run_refresh()` orchestrates and takes the body as a parameter. The CLI only parses arguments, resolves settings, renders output and maps outcomes to exit codes.

Runner-up: put `RefreshRun` in `models.py` on the shared `Base`. This would make autogenerate work with no `env.py` change, but it breaks AGENTS.md's import whitelist for `refresh/` and mixes workflow tables into the API model module. It was rejected because the boundary is the slice's main risk.

## Critical Implementation Details

**State sequencing.** Guard check and `running` insert happen in one transaction, after `SELECT pg_advisory_xact_lock(<constant key>)`. This stops two concurrent starts from both passing the guard. The body runs outside that transaction. The final status update is a second short transaction. On body failure, the update to `failed` must still run, so do it in an `except` block with a fresh session from the same factory. For an `Exception`, `run_refresh` then returns a `failed` outcome and does not re-raise; the CLI maps it to exit 1. Only non-`Exception` interrupts are re-raised after recording (see Phase 2 §5).

**Which runs count for the guard.** Only rows with `status IN ('running', 'succeeded')` count, ordered by `started_at DESC`. `skipped` rows never count, so retries cannot push the window forward. `failed` rows never count, so the operator can re-run after a fix. A `running` row older than the stale cutoff (`STALE_RUN_AFTER`, 6h) is treated as abandoned. That covers a process killed in a way Python cannot catch (`kill -9`, out-of-memory, lost connection during `finish_run`). Inside the same locked transaction, before the guard query, `begin_run` marks such rows `failed` with `error_type = "AbandonedRun"`. They then stop counting, so a crash blocks for at most `min(STALE_RUN_AFTER, interval)` instead of the full interval.

## Phase 1: Package skeleton and run-record storage

### Overview

Create the `refresh` package with its own metadata and the `refresh_runs` table. Wire Alembic and test cleanup, and add the static import-boundary test.

### Changes Required:

#### 1. Run-record model

**File**: `refresh/__init__.py`, `refresh/models.py`

**Intent**: Declare the workflow's own tables on a dedicated declarative base, so `refresh/` never imports the API's `Base`.

**Contract**: `class RefreshBase(DeclarativeBase)`; `class RefreshRun(RefreshBase)`, `__tablename__ = "refresh_runs"`, with columns:
- `id` UUID PK (default `uuid4`)
- `started_at` timestamptz not null, indexed (`ix_refresh_runs_started_at`)
- `finished_at` timestamptz null
- `status` `String(16)` not null, with check `ck_refresh_runs_status_allowed`: `status IN ('running','succeeded','failed','skipped')`
- `llm_backend` `String(32)` not null
- `min_interval_seconds` Integer not null, with check `>= 0`
- `summary_json` Text null
- `error_type` `String(128)` null (exception class name only, never a message)

`RunStatus` is a `StrEnum` holding the four values.

#### 2. Alembic revision and metadata

**File**: `migrations/versions/20261207_01_create_refresh_runs.py`, `migrations/env.py`

**Intent**: Create and drop `refresh_runs` (table, index, check constraints), following the style of `20260807_01`. Make autogenerate aware of the refresh metadata so it never proposes dropping the table.

**Contract**: `revision = "20261207_01"`, `down_revision = "20260807_01"`. `env.py`: `target_metadata = [Base.metadata, RefreshBase.metadata]`.

#### 3. Test cleanup

**File**: `tests/conftest.py`

**Intent**: Add `refresh_runs` to the `TRUNCATE` list in `clean_test_database`, so each database test starts empty.

**Contract**: TRUNCATE statement now also names `refresh_runs`.

#### 4. Import-boundary test

**File**: `tests/test_refresh_boundary.py`

**Intent**: Statically enforce the AGENTS.md module boundary for every `refresh/**/*.py` file by walking its imports with `ast`.

**Contract**: It fails if any module imports `main`, `auth`, `mcp_server`, `query`, `logging_middleware`, `seed`, or anything starting with `fastapi`/`starlette`. It also fails if a `from models import` names anything other than `Source`/`Limitation`, or if a top-level import names any first-party module outside `{models, database, schemas, refresh}`. A second check asserts `RefreshBase.metadata.tables.keys() == {"refresh_runs"}`.

#### 5. Scope exception: declare the existing active-license index (operator-approved)

**File**: `models.py`, `.github/workflows/pr-quality.yml`, `AGENTS.md`

**Intent**: Make the API metadata match the database so `alembic check` passes. Add the check to CI so this kind of drift is caught from now on. This goes beyond the slice's scope; the operator explicitly allowed it on 2026-12-07.

**Contract**:
- `License` gains `__table_args__ = (Index("uq_licenses_active_user", "user_id", unique=True, postgresql_where=text("is_active")),)`. This matches `migrations/versions/20260806_01_create_onboarding_lifecycle_state.py:64-70` exactly. There is no new migration (the index already exists in every migrated database) and no other change to `models.py`. Import `Index` and `text` from `sqlalchemy`.
- In `pr-quality.yml`, the `tests` job gains a step after `uv sync` and before pytest: `uv run alembic upgrade head && uv run alembic check`, with `env: DATABASE_URL: ${{ env.TEST_DATABASE_URL }}` and `if: github.event_name == 'pull_request'`. `pr-quality.yml` is also called via `workflow_call` from `deploy-production.yml` (push to `main`), and the `if` keeps that production pipeline exactly as it is (PRD v2: "API deployment unaffected"). The drift gate runs on every PR; the exact SHA deployed has already passed it.
- `AGENTS.md` "Code and Tests" CI command block gains `uv run alembic upgrade head && uv run alembic check` (against the disposable `TEST_DATABASE_URL` database, exported as `DATABASE_URL`), so the documented local checks keep matching CI.

### Success Criteria:

#### Automated Verification:

- `uv run ruff check .` and `uv run ruff format --check .` pass
- `uv run mypy .` passes (strict override applies to `refresh.*`)
- `uv run pytest tests/test_refresh_boundary.py -v` passes without `TEST_DATABASE_URL`
- A migration test in `tests/test_refresh_runs_migration.py` passes against `TEST_DATABASE_URL`. It upgrades to head, checks that `refresh_runs` exists with the status check constraint, downgrades to `20260807_01`, checks the table is gone, then upgrades to head again. The re-upgrade runs in a `finally` block, so a failed assertion never leaves the shared session-scoped test database without `refresh_runs` (otherwise every later `clean_test_database` TRUNCATE fails). Follow the downgrade helper pattern in `tests/test_seed_import.py:27`.
- A drift test in `tests/test_refresh_runs_migration.py` passes against `TEST_DATABASE_URL`: after upgrading to head it runs `alembic.autogenerate.compare_metadata(MigrationContext.configure(connection), [Base.metadata, RefreshBase.metadata])` (the same list `env.py` targets) and asserts that no diff entry references `refresh_runs`. A separate static assertion checks that `migrations/env.py` sets `target_metadata` to a list containing `RefreshBase.metadata`. (This test guards `refresh_runs` specifically. The full check is the next criterion.)
- `uv run alembic check` against a disposable database migrated to head reports no pending changes. That includes `uq_licenses_active_user`, now declared per §5.
- The `pr-quality.yml` `tests` job contains the `alembic upgrade head && alembic check` step with `DATABASE_URL` taken from `TEST_DATABASE_URL`. A test in `tests/test_refresh_runs_migration.py` (no database) loads the workflow with `yaml.safe_load` (pyyaml is already a dev dependency) and asserts that the `tests` job has a step whose `run` contains `alembic check`, whose `env.DATABASE_URL` references `TEST_DATABASE_URL`, and whose `if` is `github.event_name == 'pull_request'`.

---

## Phase 2: Run guard and run lifecycle

### Overview

Add the pure guard decision, settings, the database run lifecycle and the `run_refresh` orchestrator with an injectable body. Test them, including the runtime write-boundary test.

### Changes Required:

#### 1. Settings

**File**: `refresh/settings.py`

**Intent**: Hold the resolved run configuration and validate it.

**Contract**:
- `class LlmBackend(StrEnum)` with only `CLAUDE_CODE = "claude-code"`.
- `DEFAULT_MIN_INTERVAL = timedelta(hours=24)`.
- `STALE_RUN_AFTER = timedelta(hours=6)`: a module constant, not a CLI flag or env var (no use case yet).
- `@dataclass(frozen=True) class RunSettings(llm_backend: LlmBackend, min_interval: timedelta, stale_run_after: timedelta = STALE_RUN_AFTER)`.
- `resolve_min_interval(cli_hours: float | None, env: Mapping[str, str]) -> timedelta`: precedence is CLI, then `REFRESH_MIN_INTERVAL_HOURS`, then default. It raises `RefreshConfigError` when a value is negative, not numeric, not finite (`nan`/`inf`), or above `MAX_MIN_INTERVAL_HOURS = 8760` (one year; keeps `min_interval_seconds` well inside the `Integer` column and avoids `timedelta` overflow). The message names the setting, never another env value.

#### 2. Guard decision

**File**: `refresh/run_guard.py`

**Intent**: Decide, without I/O, whether a run may start.

**Contract**: `evaluate_guard(last_started_at: datetime | None, now: datetime, min_interval: timedelta) -> GuardDecision`. `GuardDecision` is a frozen dataclass: `allowed: bool`, `last_started_at: datetime | None`, `next_allowed_at: datetime | None`. A run is allowed when there is no last run, when `min_interval == 0`, or when `now >= last_started_at + min_interval` (the boundary is inclusive). Naive datetimes are rejected with `ValueError`.

#### 3. Run summary model

**File**: `refresh/summary.py`

**Intent**: Define the run-summary shape that later slices fill in (FR-009) and that is stored in `summary_json`.

**Contract**: `RunSummary(BaseModel)` with `added`, `changed`, `unchanged`, `deleted` (int, ≥ 0, default 0) and `rejected: list[RejectedFinding]` (default empty). `RejectedFinding` has `reason: str` and `source_url: str | None`. `RunSummary.empty()` returns all zeros. `render_summary(summary) -> str` gives the operator text.

#### 4. Database run lifecycle

**File**: `refresh/runs.py`

**Intent**: Run the guard and insert the run row atomically, record skips, and finish or fail runs. Only `refresh_runs` is touched.

**Contract**:
- `begin_run(session: Session, settings: RunSettings, now: datetime) -> RunStart`, inside `session.begin()`:
  1. `pg_advisory_xact_lock` with a module constant;
  2. `UPDATE refresh_runs SET status='failed', finished_at=now, error_type='AbandonedRun' WHERE status='running' AND started_at < now - settings.stale_run_after RETURNING id`;
  3. select the latest `started_at` where status is `running` or `succeeded`;
  4. `evaluate_guard`;
  5. insert a `running` row (allowed) or a `skipped` row with `finished_at=now` (denied).
- `RunStart` holds `run_id: UUID`, `decision: GuardDecision` and `abandoned_run_ids: tuple[UUID, ...]` (the ids from step 2).
- `finish_run(session, run_id, summary: RunSummary, now) -> None` sets `succeeded`, `finished_at`, `summary_json` and `error_type=NULL`.
- `fail_run(session, run_id, error: BaseException, now) -> None` sets `failed`, `finished_at` and `error_type=type(error).__name__`.
- `finish_run` and `fail_run` update by `id` regardless of the row's current status. If a later run already marked this row `AbandonedRun`, the run's real outcome overwrites the marker (the record stays truthful). The possible overlap is the accepted 6h-assumption risk in the brief.

#### 5. Orchestrator

**File**: `refresh/workflow.py`

**Intent**: Tie the lifecycle together, with the pipeline body as a parameter. S-03/S-04 plug in fetch, classify and apply here without changing callers.

**Contract**:
- `class RunBody(Protocol): def __call__(self, settings: RunSettings) -> RunSummary: ...`
- `empty_body(settings: RunSettings) -> RunSummary` returns `RunSummary.empty()`.
- `run_refresh(session_factory: Callable[[], Session], settings: RunSettings, body: RunBody = empty_body, clock: Callable[[], datetime] = <utc now>) -> RunOutcome`.
- `RunOutcome`: `kind: Literal["completed", "skipped", "failed"]`, `run_id`, `decision`, `summary: RunSummary | None`, `error_type: str | None`, `abandoned_run_ids: tuple[UUID, ...]`.
- Each database step opens its own `with session_factory() as session:` block (AGENTS.md). A body exception is caught, recorded with `fail_run`, and returned as `failed`, not re-raised. The CLI turns it into exit 1.
- The handler catches `BaseException`, so `KeyboardInterrupt`/`SystemExit` during the body also mark the row `failed` (with `error_type` set to the class name). Without this, an operator's Ctrl-C during a long S-03 LLM run leaves a `running` row that blocks for the full interval. Non-`Exception` errors are re-raised after `fail_run`. An `Exception` is returned as `failed`.

### Success Criteria:

#### Automated Verification:

- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` pass
- Unit tests (no database) in `tests/test_refresh_run_guard.py` and `tests/test_refresh_settings.py` pass. They cover: no last run → allowed; inside interval → denied, with correct `next_allowed_at`; exactly at boundary → allowed; zero interval → allowed; naive datetime → `ValueError`; interval precedence CLI > env > default; negative, non-numeric, `nan`/`inf`, or > 8760 hours → `RefreshConfigError`.
- Database tests in `tests/test_refresh_workflow.py` pass against `TEST_DATABASE_URL`, with clock injected. They cover:
  - first run → `completed`, one `succeeded` row with `summary_json` parsing to `RunSummary.empty()`;
  - second run 1h later → `skipped`, `skipped` row added, decision carries the first run's `started_at` and `+24h`;
  - run 25h later → `completed`;
  - two skipped attempts do not move `next_allowed_at`;
  - body raising `RuntimeError("secret-ish detail")` → `failed` row with `error_type == "RuntimeError"`, the detail text not stored anywhere in the row, and the next run allowed immediately;
  - a `running` row younger than `STALE_RUN_AFTER` (e.g. 1h old) blocks the next run, and its status is unchanged;
  - a `running` row older than `STALE_RUN_AFTER` (e.g. 7h old, inside the 24h interval) is marked `failed` with `error_type == "AbandonedRun"`, the new run is `completed`, and `outcome.abandoned_run_ids` holds its id;
  - an abandoned row is reported only once: a second run after it does not list it again;
  - `finish_run` on a row already marked `AbandonedRun` sets `status='succeeded'`, `error_type=NULL`, and sets `finished_at` and `summary_json`;
  - body raising `KeyboardInterrupt` → the row is `failed` with `error_type == "KeyboardInterrupt"`, `KeyboardInterrupt` propagates out of `run_refresh`, and the next run is allowed immediately;
  - `min_interval=0` always runs.
- Runtime write-boundary test in `tests/test_refresh_workflow.py` passes. It attaches a SQLAlchemy `before_cursor_execute` listener to the test engine during a completed run and a skipped run, and asserts that no captured statement references `users`, `licenses`, `tokens`, `lifecycle_events`, `auth_grants` or `oauth_states`, and that every written table is `refresh_runs`.
- Full suite: `uv run pytest tests/ -v --cov --cov-branch --cov-report=term-missing` passes with coverage ≥ 88%

---

## Phase 3: Operator CLI and documentation

### Overview

Expose the workflow as an independent command with the backend switch and the interval flag, and document it for the operator.

### Changes Required:

#### 1. CLI

**File**: `refresh/cli.py`, `refresh/__main__.py`

**Intent**: Parse the switches, resolve settings, run, print the outcome, and return an exit code. Never echo database configuration or exception messages.

**Contract**:
- `main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None, session_factory_builder: Callable[[], Callable[[], Session]] = create_session_factory) -> int`.
- Flags: `--llm-backend {claude-code}` (default `claude-code`) and `--min-interval-hours FLOAT`.
- Exit codes: `0` completed or skipped, `1` run failed / database unreachable / `DatabaseConfigurationError`, `2` usage or config error (argparse convention).
- Output:
  - completed: `Refresh run <id> completed (backend: claude-code).` plus the rendered summary;
  - skipped: `Skipped: last run started at <ISO>; next run allowed at <ISO>.`;
  - failure: `Refresh run failed (<ExceptionClass>).` or `Database unavailable (<ExceptionClass>).`
  - when `abandoned_run_ids` is non-empty, first: `Marked <N> abandoned run(s) as failed (running longer than 6h).`
- `SQLAlchemyError` is caught around the whole run and reported by class name only.
- `__main__.py` calls `raise SystemExit(main())`.

#### 2. Operator documentation

**File**: `README.md`, `.env.example`

**Intent**: Tell the operator how to start the workflow and configure the interval. Add `REFRESH_MIN_INTERVAL_HOURS` to the example env file.

**Contract**: A new `## Refresh Workflow` section after `## Database Operations`. It covers the command, both flags, env precedence, exit codes, the skip message, the 6h abandoned-run cutoff, and the fact that `alembic upgrade head` is needed first. It also says explicitly: in S-01 a run does nothing but still counts as `succeeded`, so use `--min-interval-hours 0` for local or test runs, or a smoke test will block the first real run for 24h. `.env.example` gains `REFRESH_MIN_INTERVAL_HOURS=24` with a one-line comment.

### Success Criteria:

#### Automated Verification:

- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` pass
- CLI unit tests in `tests/test_refresh_cli.py` pass with no database (fake session-factory builder / monkeypatched `run_refresh`). They cover:
  - completed → exit 0 and summary printed;
  - skipped → exit 0 and both ISO timestamps printed;
  - outcome with `abandoned_run_ids` → `Marked <N> abandoned run(s) as failed (running longer than 6h).` printed before the outcome line;
  - failed → exit 1, class name printed, exception message not printed;
  - unknown `--llm-backend` → exit 2;
  - negative interval → exit 2;
  - builder raising `OperationalError` whose text contains `postgresql://user:s3cret@host/db` → exit 1, and neither `s3cret` nor the URL appears in captured stdout/stderr.
- A database CLI test, using the `clean_test_database` fixture and an `env` mapping without `REFRESH_MIN_INTERVAL_HOURS`, runs `main(["--llm-backend", "claude-code"])` against `TEST_DATABASE_URL` twice: the first call exits 0 with "completed", the second exits 0 with "Skipped".
- `uv run python -m refresh --help` exits 0 and lists `--llm-backend` and `--min-interval-hours`
- Full CI command set from AGENTS.md passes, including `pip-audit` (no new dependencies expected)

#### Manual Verification:

- Operator smoke run against a disposable local Postgres. Do not use Railway or Neon production.
  1. Set `DATABASE_URL` to the disposable database and run `uv run alembic upgrade head`.
  2. Run `uv run python -m refresh --llm-backend claude-code`. Expect `Refresh run <uuid> completed (backend: claude-code).` and a summary of zeros.
  3. Run the same command again. Expect `Skipped: last run started at …; next run allowed at …` with the next time ≈ 24h after the first.
  4. Run `uv run python -m refresh --min-interval-hours 0`. Expect "completed".
  5. In `psql`, run `SELECT status, llm_backend, min_interval_seconds, error_type FROM refresh_runs ORDER BY started_at;`. Expect `succeeded`, `skipped`, `succeeded`.
  6. Confirm the terminal output never shows the database URL or password.

---

## Testing Strategy

### Unit Tests:

- Guard boundaries (inside, equal, after, zero, no prior run, naive datetime).
- Settings precedence and validation.
- CLI exit codes and output, including no secret echo.
- Static import boundary over `refresh/**/*.py`.

### Integration Tests:

- Migration round trip for `refresh_runs`.
- Full `run_refresh` lifecycle against PostgreSQL with an injected clock: completed, skipped, failed, stale running, and zero interval.
- Runtime write boundary via SQL statement capture.
- CLI end-to-end, twice (completed then skipped).

### Manual Testing Steps:

1. Follow the Phase 3 Manual Verification checklist (disposable database only).

## Performance Considerations

A run does two short transactions on a tiny table, plus an advisory lock that only refresh runs take. It holds no locks on `sources`/`limitations`, so the API's < 800 ms p95 search is unaffected. The `started_at` index keeps the latest-run lookup constant-time as rows pile up.

## Migration Notes

The new revision is additive (one new table). Downgrade drops it. Existing tables are untouched. Production gets it via the existing `alembic upgrade head` in `railway.json` at the next API deploy, which is harmless because the API never reads the table.

## References

- Roadmap item: `S-01` in `context/foundation/roadmap.md`
- PRD: `context/foundation/prd.md` (US-01, FR-001, FR-002, FR-003)
- Operator CLI pattern: `seed.py:251`
- Safe error pattern: `onboarding_cli.py:28`
- Migration style: `migrations/versions/20260807_01_split_oauth_state_from_auth_grants.py`
- Test DB fixtures: `tests/conftest.py:36-55`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Package skeleton and run-record storage

#### Automated

- [x] 1.1 Ruff check and format check pass — 71d66f5
- [x] 1.2 mypy passes with the strict refresh override — 71d66f5
- [x] 1.3 Static import-boundary test passes without TEST_DATABASE_URL — 71d66f5
- [x] 1.4 refresh_runs migration round-trip test passes — 71d66f5
- [x] 1.6 refresh_runs drift test (compare_metadata filtered to refresh_runs) and env.py metadata assertion pass — 71d66f5
- [x] 1.7 Full alembic check passes after declaring uq_licenses_active_user on License — 71d66f5
- [x] 1.8 CI tests job runs alembic upgrade head and alembic check — 71d66f5

### Phase 2: Run guard and run lifecycle

#### Automated

- [x] 2.1 Ruff and mypy pass — 1df2053
- [x] 2.2 Guard and settings unit tests pass without a database — 1df2053
- [x] 2.3 run_refresh lifecycle database tests pass — 1df2053
- [x] 2.4 Runtime write-boundary SQL capture test passes — 1df2053
- [x] 2.5 Full suite passes with coverage at least 88% — 1df2053

### Phase 3: Operator CLI and documentation

#### Automated

- [x] 3.1 Ruff and mypy pass — 8ba2775
- [x] 3.2 CLI unit tests pass, including no secret echo — 8ba2775
- [x] 3.3 CLI database test shows completed then skipped — 8ba2775
- [x] 3.4 python -m refresh --help lists both flags — 8ba2775
- [x] 3.5 Full AGENTS.md CI command set passes — 8ba2775

#### Manual

- [ ] 3.6 Operator smoke run against a disposable local Postgres
