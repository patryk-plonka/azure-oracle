# Implementation log: refresh-run-guard

## Run 2026-12-07 13:31 — phases 1–3

- Result: RESULT: implemented refresh-run-guard (phases: 3/3, commits: 3, adaptations: 1, manual-pending: 1, warnings: 2)

### Adaptations
- Phase 1: Expected: the `pr-quality.yml` drift step sets `env: DATABASE_URL: ${{ env.TEST_DATABASE_URL }}`, and its test asserts `env.DATABASE_URL`. Found: the existing guard `tests/test_pr_workflows.py::test_quality_workflow_uses_isolated_postgresql_without_provider_secrets` forbids any `DATABASE_URL:` key in the workflow, so that no provider database reaches CI. Why this matters: weakening that guard is not allowed. Action: adapted. The step sets `DATABASE_URL="$TEST_DATABASE_URL"` inline in `run:` (same isolated service URL, PR-only `if` unchanged). `tests/test_refresh_runs_migration.py` asserts the inline form and that the step has no `env` key. AGENTS.md documents the same inline form.

### Manual verification pending (human checklist)
- 3.6 Operator smoke run against a disposable local Postgres
  - Agent observation (row stays `[ ]`): ran steps 2–5 against a disposable Docker `postgres:16` container. Output was `completed` (summary of zeros), then `Skipped: last run started at 2026-12-07T12:39:51…+00:00; next run allowed at 2026-12-08T12:39:51…+00:00.`, then `completed` with `--min-interval-hours 0`. `refresh_runs` held `succeeded/86400`, `skipped/86400`, `succeeded/0`. With an unreachable URL that contains a password, the output was only `Database unavailable (OperationalError).` (exit 1, no URL or password shown).

### Warnings
- 14 unrelated dirty path(s) left unstaged: `.claude/skills/*` (12 symlinks), `.codex/skills/azlimits`, `.github/skills/azlimits`, plus `context/dispatch-log.md` (owned by the dispatcher).
- A transient git object-store error on the mounted filesystem (`invalid object … refresh/summary.py`, "Error building trees") failed the first phase-2 commit attempt. Re-staging and retrying succeeded, and `git fsck` was clean. If it recurs, check the host filesystem mount.
