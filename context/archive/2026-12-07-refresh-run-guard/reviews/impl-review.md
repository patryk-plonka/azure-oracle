<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Refresh Run Guard Implementation Plan

- **Plan**: context/changes/refresh-run-guard/plan.md
- **Scope**: Full plan
- **Date**: 2026-12-09
- **Reviewer**: /10a-impl-review (autonomous triage)
- **Verdict**: APPROVED
- **Verdict after fixes**: APPROVED
- **Findings**: 0 critical, 0 warnings, 1 observation

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | PASS |
| Safety & Quality | PASS |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

Plan drift: every planned item MATCHes. The single DRIFT is the adaptation logged in `implementation-log.md`: the CI drift step sets `DATABASE_URL` inline because `tests/test_pr_workflows.py` forbids a `DATABASE_URL:` key. It is justified, and both the test and AGENTS.md follow it. The EXTRA items are benign:
- `error_type` is cut to 128 characters;
- the interval check constraint has a name;
- there are additional tests.

No changed file falls outside the plan.

## Success criteria

- `uv sync --locked --group dev`: pass
- `DATABASE_URL=$TEST_DATABASE_URL uv run alembic upgrade head && uv run alembic check`: pass ("No new upgrade operations detected.")
- `uv run ruff check .` and `uv run ruff format --check .`: pass
- `uv run mypy .`: pass (53 files)
- Boundary, guard and settings tests without `TEST_DATABASE_URL`: pass (36)
- `uv run pytest tests/ --cov --cov-branch` against a disposable Postgres 16: pass (338 passed, coverage 90.24% ≥ 88%)
- `uv run python -m refresh --help`: pass
- `uv export … && uv run pip-audit …`: pass (no known vulnerabilities)
- Manual (pending human verification): 3.6 Operator smoke run against a disposable local Postgres. Its row is `[ ]`; the agent's partial observation is in `implementation-log.md`.

## Findings

### F1 — Database error while recording an interrupt replaces the interrupt

- **Severity**: OBSERVATION
- **Impact**: 🏃 LOW — quick decision, narrow fix
- **Dimension**: Safety & Quality
- **Location**: refresh/workflow.py:66
- **Detail**: When the body raises `KeyboardInterrupt`/`SystemExit` and `fail_run` then raises a `SQLAlchemyError` (for example, the database dropped), the database error replaces the interrupt. `cli.main` prints "Database unavailable" and returns 1, so the operator's Ctrl-C or exit code is lost. This contradicts the docstring's promise that interrupts are re-raised. For an ordinary `Exception` body error the current behavior is acceptable: exit 1, class name only, and the row is reclaimed as `AbandonedRun` after 6h.
- **Fix**: For non-`Exception` errors, make `fail_run` best-effort: catch `SQLAlchemyError` around it and always re-raise the original interrupt. Keep propagating the database error for `Exception` bodies. Add a database test in which the factory raises `OperationalError` on the `fail_run` session after a `KeyboardInterrupt` body, and assert that `KeyboardInterrupt` propagates.
- **Decision**: FIXED (auto)
- **Applied edit**: In refresh/workflow.py:66-77, `fail_run` is now wrapped in `try/except SQLAlchemyError`. The database error propagates only for `Exception` bodies; an interrupt is always re-raised with a bare `raise`. tests/test_refresh_workflow.py adds `test_interrupt_survives_database_error_while_recording` and `test_database_error_while_recording_body_exception_propagates`. Re-verification: ruff, format, mypy and `alembic check` pass; pytest gives 340 passed with coverage 90.27%.

## Lesson candidates

- None.

## Warnings

- None.
