<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Refresh Source List

- **Plan**: context/changes/refresh-source-list/plan.md
- **Scope**: Full plan (phases 1–3)
- **Date**: 2026-12-09
- **Reviewer**: /10a-impl-review (autonomous triage)
- **Verdict**: APPROVED
- **Verdict after fixes**: APPROVED
- **Findings**: 0 critical, 1 warning, 2 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | PASS |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | PASS |

Changed product files (8e6ef84, 665271a, 7cc7330) match the plan's file list exactly: no EXTRA, no MISSING. Both logged adaptations (blank-title skip; normalize before building the session factory) are correct and tested. All 15 `POC_SOURCES` entries match the distinct sources in `concept/azure_limitations_db.csv`.

## Success criteria

Run against a disposable Docker `postgres:16` (`TEST_DATABASE_URL` on localhost:55433):

- Automated: `uv run ruff check .` — pass
- Automated: `uv run ruff format --check .` — pass
- Automated: `uv run mypy .` — pass (57 files)
- Automated: `DATABASE_URL=$TEST_DATABASE_URL uv run alembic upgrade head && … alembic check` — pass (no new upgrade operations)
- Automated: `uv run alembic heads` — pass (`20261209_01 (head)`, single)
- Automated: `uv run pytest tests/ --cov --cov-branch` — pass (374 passed, coverage 91.00% ≥ 88)
- Automated: `uv run python -m refresh sources --help` / `--help` — pass (lists list/seed/add/remove; `--llm-backend`, `--min-interval-hours`)
- Automated: `pip-audit` on exported requirements — pass (no known vulnerabilities)
- Manual (pending human verification): 3.10 Operator smoke run against a disposable local Postgres (agent observation recorded in implementation-log.md; row stays `[ ]`)

## Findings

### F1 — `normalize_url` lets `urlsplit`'s `ValueError` escape

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: refresh/sources.py:129
- **Detail**: `urlsplit` raises a plain `ValueError` for malformed URLs (verified: `normalize_url("https://[::1")` → `ValueError: Invalid IPv6 URL`). `seed_sources` only catches `SourceListError`, so one malformed `sources.url` row aborts and rolls back the whole seed instead of being skipped and reported. `cli._run_sources` doesn't catch it either, so `sources add "https://[x"` ends in a traceback instead of `Invalid source:` / exit 2 (the plan's contract).
- **Fix**: Wrap `urlsplit` and `.hostname` in `try/except ValueError` and raise `SourceListError("URL is malformed: …")`; add the case to the `normalize_url` rejection tests, a seed skip test, and a CLI exit-2 test.
- **Decision**: FIXED (auto)
- **Applied edit**: refresh/sources.py:129 — `urlsplit`/`.hostname` wrapped, `ValueError` → `SourceListError("URL is malformed: …")`; tests: `https://[::1` added to `test_normalize_url_rejects_unusable_urls` and `test_seed_skips_invalid_record_sources`, CLI `add "https://[x"` exits 2 in `test_sources_invalid_input_exits_two`; plan Addenda.

### F2 — URLs with embedded credentials are accepted and echoed

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — fix is obvious and narrowly scoped
- **Dimension**: Safety & Quality
- **Location**: refresh/sources.py:133
- **Detail**: `normalize_url("https://u:p@h/x")` returns it unchanged (verified). It would be stored in `refresh_sources` and printed by `list`, `add`, `remove` and seed skip reasons. That conflicts with AGENTS.md ("never log, return, commit … credentials"). No public crawl page needs userinfo.
- **Fix**: Reject URLs with `username`/`password` via `SourceListError("URL must not contain credentials.")`, without echoing the URL; add a test.
- **Decision**: FIXED (auto)
- **Applied edit**: refresh/sources.py — reject username/password with `SourceListError("URL must not contain credentials.")`; test `test_normalize_url_rejects_credentials_without_echoing_them`; README and plan Addenda.

### F3 — URL rebuild lowercases the scheme and drops an empty `?`, which the plan and README say does not happen

- **Severity**: 💡 OBSERVATION
- **Impact**: 🏃 LOW — fix is obvious and narrowly scoped
- **Dimension**: Plan Adherence
- **Location**: refresh/sources.py:134, README.md:70
- **Detail**: `urlunsplit(urlsplit(...))` normalises `HTTPS://` → `https://` and drops a bare trailing `?`. The plan ("no … case, or query rewriting") and README ("nothing else is rewritten") claim otherwise. Harmless (only makes dedupe stricter), but the documentation is inaccurate.
- **Fix**: Document the behaviour: plan addendum and a README wording fix ("the scheme is lowercased and an empty `?` dropped; nothing else is rewritten").
- **Decision**: FIXED (auto)
- **Applied edit**: README.md:70 wording, `normalize_url` docstring, plan Addenda entry.

## Re-verification

After the fixes: ruff check, ruff format --check, mypy, pytest (376 passed, coverage 91.03%), alembic upgrade head + check, alembic heads (single `20261209_01`), and `python -m refresh sources --help` all pass.

## Lesson candidates

- None.

## Warnings

- A disposable Docker container `azlimits-review-pg` (postgres:16, port 55433) was started for `TEST_DATABASE_URL` and is still running.
