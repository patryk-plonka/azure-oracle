<!-- PLAN-REVIEW-REPORT -->
# Plan Review: Refresh Source List Implementation Plan

- **Plan**: context/changes/refresh-source-list/plan.md
- **Mode**: Deep (claims verified inline against the code; no sub-agent needed for a 3-phase additive change)
- **Date**: 2026-12-09
- **Reviewer**: /10a-plan-review (autonomous triage)
- **Verdict**: SOUND
- **Verdict after fixes**: SOUND
- **Findings**: 0 critical, 1 warning, 0 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| End-State Alignment | PASS |
| Lean Execution | PASS |
| Architectural Fitness | PASS |
| Blind Spots | PASS |
| Plan Completeness | WARNING |

## Grounding
Grounding: 7/7 paths ✓ (2 new files explicitly created), 6/6 symbols ✓ (`RefreshBase`, `target_metadata`, `resolve_min_interval`, `begin_run`, `captured_sql`, `WRITE_TARGET`, `test_refresh_metadata_owns_only_refresh_tables`), brief↔plan ✓

Riskiest claims verified:
- `migrations/env.py:16` already targets `RefreshBase.metadata`, so no `env.py` change is needed ✓
- Alembic head is `20261207_01`, so `20261209_01` keeps one head ✓
- The S-01 round-trip test downgrades to `20260807_01`, which now also drops `refresh_sources`; its `finally` re-upgrade restores both tables ✓
- The "`sources` only in SELECT" check is safe with `\bsources\b`: `_` is a word character, so `refresh_sources` does not match ✓
- argparse `add_subparsers(required=False)` leaves the no-subcommand path and the existing `--llm-backend` choice test intact ✓
- `from models import Source` is within the static boundary allowlist (`tests/test_refresh_boundary.py:19-20`) ✓

## Findings

### F1 — `SeedResult` counting is ambiguous when POC and `sources` URLs overlap

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Phase 2 §3 Operations (`seed_sources`), criteria 2.4/2.5, Phase 3 seed output
- **Detail**: Seed inserts POC specs, then `sources` rows, each with `ON CONFLICT DO NOTHING`. In production all 15 `sources` URLs equal the POC URLs. Whether those 15 count as `already_listed` on a first seed (giving `added 15, already listed 15`) or are deduplicated first (`added 15, already listed 0`) is not defined. The CLI output, manual step 4 ("already listed equal to the previous added") and the tests depend on this, so the implementer would have to guess.
- **Fix**: Define counting over the union of candidate URLs deduplicated by normalized URL (`added + already_listed + len(skipped)` = distinct candidates, count inserts via `RETURNING`), and add a DB criterion for the overlap case.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §3 `seed_sources` contract gained the counting definition (union deduplicated by normalized URL; `INSERT … ON CONFLICT DO NOTHING RETURNING url`). New Success Criterion and Progress row 2.12: overlap case returns `added == 16, already_listed == 0, skipped == ()`, then `added == 0, already_listed == 16`. Existing rows were not renamed.

## Warnings

- None.
