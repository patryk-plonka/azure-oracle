<!-- PLAN-REVIEW-REPORT -->
# Plan Review: Refresh Run Guard Implementation Plan

- **Plan**: context/changes/refresh-run-guard/plan.md
- **Mode**: Deep
- **Date**: 2026-12-07
- **Reviewer**: /10a-plan-review (autonomous triage)
- **Verdict**: REVISE
- **Verdict after fixes**: SOUND
- **Findings**: 1 critical, 2 warnings, 3 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| End-State Alignment | PASS |
| Lean Execution | PASS |
| Architectural Fitness | PASS |
| Blind Spots | WARNING |
| Plan Completeness | FAIL |

## Grounding
9/9 paths ✓ (models.py, database.py, schemas.py, migrations/env.py, 20260807_01 revision, tests/conftest.py, README.md, .env.example, pyproject.toml); symbols ✓ (create_session_factory, DatabaseConfigurationError, OnboardingCliError, refresh.* mypy override, py-modules list, Base, TRUNCATE list); 2 stale line refs (seed.py main, models.py metadata_json, see F5); brief↔plan ✓. Codebase verification was done inline: alembic 1.18.5 is locked (supports `alembic check` and a list `target_metadata`); CI provides a Postgres 16 `TEST_DATABASE_URL`; coverage source "." includes `refresh/`. `alembic upgrade head` and then `alembic check` were run against a disposable Postgres 16 container, and `alembic check` FAILED (see F1).

## Findings

### F1 — `alembic check` success criterion cannot pass on the current baseline

- **Severity**: ❌ CRITICAL
- **Impact**: 🔎 MEDIUM — non-trivial edit
- **Dimension**: Plan Completeness
- **Location**: Phase 1 — Success Criteria (Progress 1.5)
- **Detail**: Verified on a disposable Postgres 16, migrated to `20260807_01`: `uv run alembic check` fails today with `New upgrade operations detected: [('remove_index', Index('uq_licenses_active_user' ...))]`. That partial unique index is created in `20260806_01` but is not declared on `License` in `models.py`. Criterion 1.5 would fail whatever this slice does. Fixing it would mean editing API models, which "What We're NOT Doing" excludes, so the implementer would be blocked or pushed out of scope.
- **Fix**: Replace the bare `alembic check` with a drift test filtered to `refresh_runs`: `compare_metadata` against `[Base.metadata, RefreshBase.metadata]`, asserting no diff references `refresh_runs`, plus a static assertion that `env.py` targets `RefreshBase.metadata`. Record the pre-existing drift in Current State Analysis.
  - Strength: still proves both metadatas are wired and the migration matches the model, without touching API models.
  - Tradeoff: does not exercise the `alembic check` CLI path itself.
  - Confidence: HIGH — the failure was reproduced locally against the pinned alembic version.
  - Blind spot: the pre-existing `uq_licenses_active_user` drift stays unfixed (it belongs in a separate change).
- **Decision**: FIXED (auto)
- **Applied edit**: Current State Analysis gained a bullet documenting the pre-existing drift. In Phase 1 Success Criteria, the `alembic check` bullet was replaced by the filtered `compare_metadata` drift test plus the env.py assertion. Progress row 1.5 was removed (index gap left) and row 1.6 added.

### F2 — Contradiction: body failure is "re-raised" vs "returned as failed, not re-raised"

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Critical Implementation Details (State sequencing) vs Phase 2 §5 Orchestrator
- **Detail**: State sequencing says to record `failed` "then re-raise". The Orchestrator contract says a body exception is "returned as `failed`, not re-raised", and the CLI maps it to exit 1. The implementer would have to guess which one to follow.
- **Fix**: Align State sequencing with the Orchestrator contract: an `Exception` returns a `failed` outcome, and only non-`Exception` interrupts are re-raised (see F3).
- **Decision**: FIXED (auto)
- **Applied edit**: State sequencing: replaced "then re-raise." with "returns a `failed` outcome and does not re-raise … Only non-`Exception` interrupts are re-raised after recording (see Phase 2 §5)."

### F3 — Ctrl-C during a run leaves a `running` row that blocks for the whole interval

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 2 §5 Orchestrator
- **Detail**: Only `running`/`succeeded` rows count for the guard. If the handler catches only `Exception`, a `KeyboardInterrupt` (likely during long S-03 coding-agent runs) skips `fail_run`. The leftover `running` row then locks the operator out for 24h unless they pass `--min-interval-hours 0`. `fail_run` already accepts `BaseException`, but the orchestrator never says what it catches.
- **Fix**: Catch `BaseException` in `run_refresh`, record `fail_run`, re-raise non-`Exception` errors, and add a lifecycle test for `KeyboardInterrupt`.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §5 gained a bullet on `BaseException` handling (record, then re-raise non-`Exception`). The Phase 2 lifecycle test list (part of 2.3) gained a `KeyboardInterrupt` case.

### F4 — Interval validation misses non-finite and oversized values

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 2 §1 Settings
- **Detail**: `float("nan")` passes a "negative" check, and `timedelta(hours=nan)` raises `ValueError`. Very large values overflow `timedelta` or the `Integer` column `min_interval_seconds`, so the failure surfaces as "Database unavailable" (exit 1) instead of a config error (exit 2).
- **Fix**: Reject non-finite values and values above `MAX_MIN_INTERVAL_HOURS = 8760` with `RefreshConfigError`, and extend the settings unit tests.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §1 `resolve_min_interval` contract and the 2.2 test list were extended.

### F5 — Stale line references

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Key Discoveries, References
- **Detail**: `seed.py:203-216` points at the limitation-values dict; `main()` is at `seed.py:251`. `LifecycleEvent.metadata_json` is at `models.py:127`, not 117.
- **Fix**: Update the line references.
- **Decision**: FIXED (auto)
- **Applied edit**: `seed.py:203-216` → `seed.py:251` (twice); `models.py:117` → `models.py:127`.

### F6 — Database tests can poison the shared session-scoped test database

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 1 migration test; Phase 3 CLI database test
- **Detail**: `test_engine` is session-scoped and `clean_test_database` will TRUNCATE `refresh_runs`. If the round-trip test fails between downgrade and re-upgrade, every later database test fails on a missing table. Also, the CLI database test does not name `clean_test_database`. A leftover `succeeded` row, or an ambient `REFRESH_MIN_INTERVAL_HOURS`, would make its first call print "Skipped".
- **Fix**: Re-upgrade in a `finally` block (following `tests/test_seed_import.py:27`). The CLI database test uses `clean_test_database` and an explicit `env` without the interval variable.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 1 migration-test bullet gained the `finally` requirement. The Phase 3 CLI database test bullet now names the fixture and the explicit `env`.

## Warnings

- None.
