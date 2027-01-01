<!-- PLAN-REVIEW-REPORT -->
# Plan Review: Refresh Run Guard Implementation Plan (re-review)

- **Plan**: context/changes/refresh-run-guard/plan.md
- **Mode**: Deep
- **Date**: 2026-12-07
- **Reviewer**: /10a-plan-review (autonomous triage)
- **Verdict**: SOUND
- **Verdict after fixes**: SOUND
- **Findings**: 0 critical, 1 warning, 2 observations

Scope of this pass: the plan as revised after `plan-review-v2.md`. That covers the six fixes from that review plus the operator's additions on 2026-12-07: the scope exception for the `uq_licenses_active_user` declaration with the CI `alembic check` step, S-02 sequenced after S-01, the 6h stale-run cutoff, and the README local-testing note. Failure backoff is deferred to roadmap Open Question 4.

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| End-State Alignment | PASS |
| Lean Execution | PASS |
| Architectural Fitness | WARNING |
| Blind Spots | PASS |
| Plan Completeness | PASS |

## Grounding
7/7 paths ✓ (models.py `License`, migrations/env.py, 20260806_01 index at lines 64-70, tests/conftest.py, tests/test_seed_import.py:27, .github/workflows/pr-quality.yml, deploy-production.yml); symbols ✓ (`workflow_call`, `uq_licenses_active_user`, `postgresql_where=sa.text("is_active")`); brief↔plan ✓ (Key Decisions rows for scope and guard counting updated, Open Risks list S-02 sequencing, the 6h assumption and roadmap Q4). Verified this session: with the proposed `__table_args__` applied to `License`, `alembic check` against a migrated Postgres 16 reports "No new upgrade operations detected" (models.py then restored). Progress↔Phase consistency ✓ (1.5 index gap is intentional).

## Findings

### F1 — New CI drift gate would also gate production deploys

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Architectural Fitness
- **Location**: Phase 1 §5 (pr-quality.yml step)
- **Detail**: `pr-quality.yml` declares `workflow_call`, and `deploy-production.yml:16` runs it as the `quality` job before every production deploy. A new unconditional step in its `tests` job therefore changes the production pipeline. That conflicts with PRD v2 "API deployment unaffected: adding the workflow must not change how or when the API is deployed", and the operator's scope exception covered the model declaration, not the deploy pipeline.
- **Fix A ⭐ Recommended**: Run the step only for pull requests (`if: github.event_name == 'pull_request'`; the caller's event is `push` in the deploy pipeline). The YAML test asserts the `if`.
  - Strength: keeps the PRD constraint literally true. Drift is still caught on every PR, and deploys only ship SHAs that passed PR checks.
  - Tradeoff: a direct push to `main` that skips PRs would not be drift-checked.
  - Confidence: HIGH — the `workflow_call` reuse and the `push` trigger were read from the workflow files.
  - Blind spot: checked 2026-12-07. `main` has no branch protection (`GET /repos/.../branches/main` → `"protected": false`), and its first-parent history includes direct commits. The operator accepted the gap. It is covered by the AGENTS.md rule "Branches and `main`" (no direct commits or pushes to `main`), which is documentation, not enforcement.
- **Fix B**: Let the gate run in the deploy pipeline too, and record it as an explicit operator-approved deviation from the PRD constraint.
  - Strength: drift is caught on every path to production.
  - Tradeoff: changes when the API can deploy, which needs a PRD-level decision this review cannot make.
  - Confidence: MEDIUM — the operator approved going beyond scope for the index, not for deploy gating.
  - Blind spot: none significant.
- **Decision**: FIXED (Fix A ⭐, auto)
- **Applied edit**: Phase 1 §5 CI bullet gains `if: github.event_name == 'pull_request'` with the rationale. The Phase 1 YAML-test criterion also asserts the `if`.

### F2 — Outcome of a late-finishing run after abandonment is unspecified

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 2 §4 Database run lifecycle
- **Detail**: With the 6h cutoff, a run that really does last longer than 6h can have its row marked `failed/AbandonedRun` by a later start and then call `finish_run`. The plan doesn't say whether that update is conditional on `status='running'` or overwrites the marker, or what happens to `error_type`. The implementer would have to guess.
- **Fix**: `finish_run`/`fail_run` update by `id` unconditionally, so the true outcome wins, and `finish_run` clears `error_type`. Add a lifecycle test case.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §4 gained a bullet on unconditional update by id, and `finish_run` now sets `error_type=NULL`. Test list 2.3 gained a "`finish_run` on an `AbandonedRun` row" case.

### F3 — AGENTS.md CI command list would drift from CI

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Phase 1 §5; Phase 3 criterion "Full CI command set from AGENTS.md passes"
- **Detail**: AGENTS.md says "Run the same checks as pull request CI" and lists them. The new CI step would be missing from that list, so local pre-PR checks would no longer match CI.
- **Fix**: Phase 1 §5 also adds `uv run alembic upgrade head && uv run alembic check` (against the disposable test database) to the AGENTS.md CI command block.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 1 §5 file list gained `AGENTS.md`, and a contract bullet was added for the command-block entry.

## Warnings

- Previous review kept as plan-review-v2.md.
