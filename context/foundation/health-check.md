---
project: azure-oracle
version: 1
checked_at: 2026-12-06T14:54:04Z
health_status: needs-attention
context_type: brownfield
language_family: python
stack_assessment_available: true
checks_run:
  - lockfile
  - outdated_deps
  - test_runner
  - ci_cd
  - configuration
checks_skipped: [dependency_audit]
audit_findings:
  critical: 0
  high: 0
  moderate: 0
  low: 0
test_runner_detected: true
ci_provider: github-actions
recommended_fixes: 7
warnings: 4
---

## Dependency Health

### Lockfile

Status: present (`uv.lock`)
Package manager: uv

CI installs with `uv sync --locked --group dev`, so builds are reproducible from the lockfile.

A stray `package-lock.json` sits at the repository root. It is an empty npm lockfile (`"packages": {}`) with no `package.json`, added in `d0e696e`. It is harmless but misleading (see Configuration).

### Security Audit

Tool: skipped — pip-audit not installed (no tool was downloaded)
Summary: not checked. The zero counts in the frontmatter mean "not audited", not "no vulnerabilities".
Direct vs transitive: not available
Recommended external tool: `pip-audit` run against the locked dependencies (see Recommended Fixes), or GitHub Dependabot alerts.

CI also has no security stage (no pip-audit, CodeQL or Dependabot configuration), so dependencies are not audited anywhere today.

### Outdated Dependencies

Packages with major version gaps: 1

- **cryptography**: 50.0.0 → 51.0.1 (1 major version behind; transitive, pulled in via the auth/OAuth stack)

45 packages have newer releases in total, most of them minor or patch updates. This reflects the project's `.venv` (`uv pip list --outdated` against `.venv/bin/python`), which matches `uv.lock` as synced locally. No direct dependency is 2+ major versions behind.

## Test Suite

Test runner: pytest
Tests found: 271 tests
Enumeration: collected (with a placeholder database URL; see below)

Configuration: `pyproject.toml` `[tool.pytest.ini_options]` (`pythonpath = ["."]`), `tests/conftest.py`
Framework: pytest 9.1.1, pytest-cov (branch coverage, `fail_under = 88`), respx for HTTP mocks
Command used: `.venv/bin/python -m pytest --collect-only -q -p no:cacheprovider`

Collection fails without a database URL. Plain collection stops with `DatabaseConfigurationError: A PostgreSQL database URL is required.` The trace is `auth.py:20` (`SessionFactory = create_session_factory()` at import time) → `database.py:18`. `tests/conftest.py` copies `TEST_DATABASE_URL` into `DATABASE_URL`, so without that variable **no** test can even be collected, including tests that never touch the database. With a placeholder URL (`postgresql://placeholder@127.0.0.1:1/none`; nothing connects during collection), all 271 tests collect. CI sets `TEST_DATABASE_URL` and runs against a `postgres:16` service, so CI is unaffected.

## CI/CD

Provider: GitHub Actions
Configuration: `.github/workflows/pr-quality.yml`, `.github/workflows/deploy-production.yml`, `.github/workflows/pr-ai-review.yml`

| Stage      | Status | Notes |
|------------|--------|-------|
| Lint       | ✓      | `uv run ruff check .` (pr-quality) |
| Test       | ✓      | `uv run pytest tests/ -v --cov --cov-branch` against a `postgres:16` service (pr-quality); matches the detected runner |
| Build      | ✓      | No separate build step in PR checks (pure Python). The production pipeline deploys the exact-SHA release to Railway (deploy-production) |
| Type check | ✓      | `uv run mypy .` (pr-quality) |
| Security   | ✗      | not configured: no pip-audit, CodeQL or Dependabot |

## Configuration

### High severity

None.

### Medium severity

- **Formatter** — ruff runs only as a linter (`ruff check`). There is no `ruff format` (or black) in CI or the hooks, and no `[tool.ruff]` section, so formatting is whatever each agent session produces. Fix: add `[tool.ruff]` with `line-length` and a rule selection to `pyproject.toml`, then add `uv run ruff format --check .` to `pr-quality.yml`.
- **`lefthook.yml` (pre-commit hooks not active)** — the hook defines ruff and mypy on staged files, but lefthook is not installed. Every commit prints "Can't find lefthook in PATH" and passes unchecked. The hook's `uv run` also re-syncs the environment, which slows commits (~2 min observed). Fix: add lefthook to the dev tooling (e.g. `uv tool install lefthook`, or the npm/binary install) and run `lefthook install`; or remove `lefthook.yml` and the hook if CI is the intended gate.
- **Tracked build metadata (`azure_oracle.egg-info/`)** — generated setuptools metadata is committed, and every `uv run` / `uv sync` rewrites `PKG-INFO` and `SOURCES.txt`. This leaves the working tree dirty and invites accidental commits. Fix: `git rm -r --cached azure_oracle.egg-info` and add `*.egg-info/` to `.gitignore`.
- **Test collection needs a database URL** — see Test Suite. Fix: build the session factory lazily in `auth.py` (create it on first use instead of at import), or make `tests/conftest.py` set a placeholder `DATABASE_URL` when `TEST_DATABASE_URL` is absent, so non-database tests can run without PostgreSQL.

### Low severity

- **`.env.example`** — the code reads `DATABASE_URL`, `TOKEN_HASH_SALT`, `APP_URL`, `ALLOWED_HOSTS`, `GITHUB_OAUTH_CLIENT_ID` and `GITHUB_OAUTH_CLIENT_SECRET`, and `.gitignore` already whitelists `.env.example`, but the file does not exist. The refresh workflow will add at least an LLM-provider setting. Fix: add `.env.example` listing each variable with a placeholder value and a one-line comment.
- **`.editorconfig`** — missing. Fix: add a minimal `.editorconfig` (`root = true`, `indent_style = space`, `indent_size = 4` for `*.py`, `end_of_line = lf`, `insert_final_newline = true`).
- **Stray `package-lock.json`** — an empty npm lockfile in a Python-only repository can make tools and agents assume a JS project. Fix: `git rm package-lock.json`.

## Stack Assessment Cross-Reference

Stack assessment: context/foundation/stack-assessment.md
Agent readiness (from stack assessment): ready-with-compensation

| Quality Gate Gap | Health-Check Finding | Status |
|------------------|----------------------|--------|
| Convention: partial (no rules for where the refresh workflow lives or what it may touch) | AGENTS.md now contains "Refresh Workflow (PRD v2) — Module Layout" with the package location, allowed imports, session rule and write boundary | Mitigated |
| Typed: non-strict mypy (note) | mypy runs in CI but non-strict; AGENTS.md "Types and LLM Boundary" requires full annotations in the refresh package; the optional per-package strict override is not in `pyproject.toml` | Partly mitigated |
| New low-training-data surfaces (LLM backends) | AGENTS.md requires a single `Classifier` interface, a fake in tests, and no real LLM or page fetches in tests | Mitigated |
| Default ruff/mypy settings and an inactive lefthook (noted in the assessment for this check) | Confirmed: no formatter, no `[tool.ruff]`, lefthook not installed | Reinforced |

All compensation entries recommended by the stack assessment are present in AGENTS.md.

## Recommended Fixes

### Fix before agent work (Category A)

### 1. No dependency audit anywhere

**Impact**: vulnerable dependencies (for example in the auth/crypto stack, or the new HTTP fetching path) go unnoticed, and an agent adding packages for the refresh workflow gets no signal.
**Severity**: high
**Effort**: moderate (15–30 min)
**In change scope**: yes (the refresh workflow adds dependencies: HTTP fetching, LLM client)
**Fix**:

```bash
uv add --group dev pip-audit
uv export --locked --no-hashes --format requirements-txt > /tmp/req.txt && uv run pip-audit -r /tmp/req.txt
```

Then add a `pip-audit` job to `.github/workflows/pr-quality.yml` with the same two commands, or enable Dependabot alerts with a `.github/dependabot.yml` for `uv`.

### 2. Test collection needs a database URL

**Impact**: an agent without a PostgreSQL database cannot collect or run even the pure unit tests, so it can't verify the classifier, validation and summary logic of the refresh workflow without a database.
**Severity**: medium
**Effort**: moderate (15–30 min)
**In change scope**: yes (new refresh-workflow unit tests should run without a database)
**Fix**: in `auth.py`, replace the import-time `SessionFactory = create_session_factory()` with a lazily created factory (e.g. an `functools.lru_cache`-wrapped `get_session_factory()`), or in `tests/conftest.py` set `os.environ.setdefault("DATABASE_URL", "postgresql://placeholder@127.0.0.1:1/none")` when `TEST_DATABASE_URL` is unset and mark database tests to skip.

### 3. No formatter configured

**Impact**: agent sessions produce inconsistent formatting, and diffs fill with whitespace churn.
**Severity**: medium
**Effort**: quick (< 5 min) to configure; moderate if the first `ruff format` touches many files
**In change scope**: no
**Fix**:

```toml
# pyproject.toml
[tool.ruff]
line-length = 100
```

```bash
uv run ruff format .
```

Then add `uv run ruff format --check .` to the Ruff job in `pr-quality.yml`.

### 4. Pre-commit hooks are inactive

**Impact**: lint and type errors reach commits and are only caught in CI. Every commit also pays a slow `uv run` environment sync.
**Severity**: medium
**Effort**: quick (< 5 min)
**In change scope**: no
**Fix**: `uv tool install lefthook && lefthook install` (or install the lefthook binary), then confirm a commit with a staged `.py` file runs ruff and mypy. If CI alone is the intended gate, delete `lefthook.yml` and `.git/hooks/pre-commit` instead.

### 5. Generated `azure_oracle.egg-info/` is tracked

**Impact**: every `uv` command dirties the tree. Agents and orchestrators that commit "what changed" will sweep in generated files.
**Severity**: medium
**Effort**: quick (< 5 min)
**In change scope**: no
**Fix**:

```bash
git rm -r --cached azure_oracle.egg-info
echo "*.egg-info/" >> .gitignore
```

### 6. Optional strict typing for the refresh package

**Impact**: without it, an unannotated function in the new package passes CI. The AGENTS.md rule covers it, but nothing enforces it.
**Severity**: low
**Effort**: quick (< 5 min)
**In change scope**: yes
**Fix**: add the override from the stack assessment to `pyproject.toml` once the package exists:

```toml
[[tool.mypy.overrides]]
module = ["refresh.*"]
disallow_untyped_defs = true
disallow_incomplete_defs = true
```

### 7. Missing `.env.example` and `.editorconfig`; stray `package-lock.json`

**Impact**: agents guess environment variable names (the refresh workflow will add new ones), and the npm lockfile suggests a JS project that doesn't exist.
**Severity**: low
**Effort**: quick (< 5 min)
**In change scope**: partly (`.env.example` will gain the refresh workflow's settings)
**Fix**: create `.env.example` with `DATABASE_URL`, `TOKEN_HASH_SALT`, `APP_URL`, `ALLOWED_HOSTS`, `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET` (placeholder values); add a minimal `.editorconfig`; run `git rm package-lock.json`.

Minor note: `cryptography` is one major version behind (50 → 51, transitive). Re-check it once the dependency audit runs; no action is needed before then.

### Handled by later workflow steps (Category B)

### Runtime and hosting for the refresh workflow

**Covered by**: `/10m-infra-research` + roadmap
**What happens there**: the existing `infrastructure.md` (2026-07-19) covers hosting the API on Railway. The refresh workflow is a separate application that may run as a GitHub Actions workflow "or similar", with Claude Code as its first LLM backend and a hosted provider later. Where it runs, how it gets data-store credentials, and how the LLM backend authenticates in an unattended run are not yet researched.

## Summary

Health status: needs-attention

The project is in good shape for agent work: a locked uv environment, 271 collectable pytest tests with an 88% branch-coverage floor, and a CI pipeline that lints, type-checks and tests against real PostgreSQL. AGENTS.md already carries every compensation rule from the stack assessment. The gaps are hygiene, not structure. Dependencies are never audited (and the audit could not run here), the test suite can't be collected without a database URL, there is no formatter, pre-commit hooks are inactive, and generated metadata is tracked.

Next step: address Category A fixes 1–2 (they matter most for the refresh workflow), optionally 3–7, then continue with `/10a-roadmap`.

## Run Notes

- Dependency audit skipped: pip-audit is not installed in the environment, and no tool was downloaded. The overall verdict is therefore capped at needs-attention.
- Test enumeration needed a placeholder `DATABASE_URL` (`postgresql://placeholder@127.0.0.1:1/none`) because `auth.py` builds a session factory at import time. Plain collection fails; with the placeholder, 271 tests collected. No test was run and nothing connected.
- Outdated-package results come from the local `.venv` (`uv pip list --outdated`), not from a fresh resolve of `uv.lock`.
- `package-lock.json` was found but no `package.json`, so the project was treated as Python-only rather than multi-language.
