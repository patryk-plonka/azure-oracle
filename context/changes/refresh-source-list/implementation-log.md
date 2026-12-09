# Implementation log: refresh-source-list

## Run 2026-12-09 14:00 — phases 1–3

- Result: `RESULT: implemented refresh-source-list (phases: 3/3, commits: 3, adaptations: 2, manual-pending: 1, warnings: 2)`

### Adaptations
- Phase 2: Expected: `seed_sources` skips `sources` rows with an invalid URL or source type. Found: `refresh_sources` also has `ck_refresh_sources_title_not_blank`, so a `sources` row with a blank title would abort the whole seed transaction. Why this matters: one bad record would block seeding. Action: adapted — such rows are skipped and reported in `SeedResult.skipped` like the other invalid rows (tested).
- Phase 3: Expected: `_run_sources` opens a session and calls the operation, which validates. Found: with a session opened first, invalid `add`/`remove` input on an unreachable database would print `Database unavailable` instead of `Invalid source:`. Why this matters: the plan's exit-2 contract for invalid input. Action: adapted — the URL is normalized before the session factory is built; `add_source`/`remove_source` still validate as well.

### Manual verification pending (human checklist)
- 3.10 Operator smoke run against a disposable local Postgres
  - Agent observation (row stays `[ ]`): ran steps 1–9 against a disposable Docker `postgres:16` database. Upgrade ended at `20261209_01`; with one extra `sources` row, seed printed `added 16, already listed 0, skipped 0.`, then `added 0, already listed 16, skipped 0.`; `list` ended with `16 source(s).`; `add …#limits` printed `Added https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans.` then `Already listed: …`; `remove` printed `Removed …` then `Not in the source list: …` with exit 1; `refresh_runs` count 0 and `sources` count 1 afterwards; an unreachable URL containing a password printed only `Database unavailable (OperationalError).` (exit 1).

### Warnings
- `git commit` intermittently failed with `cannot update ref … nonexistent object` (the object was present on disk afterwards — write-visibility lag on the host-mounted `.git`). Each phase commit succeeded on retry; dangling objects from failed attempts are harmless.
- Commits landed on the current branch `docs/refresh-run-guard-plan` (not `main`); 14 unrelated dirty paths (`.claude/skills/*`, `.codex/skills/azlimits`, `.github/skills/azlimits`) left unstaged.
