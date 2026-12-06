---
project: azure-oracle
assessed_at: 2026-12-06T14:48:46Z
agent_readiness: ready-with-compensation
context_type: brownfield
stack_components:
  language: Python 3.12+
  framework: FastAPI 0.139 + SQLAlchemy 2 + Alembic (+ MCP SDK 2.0)
  build_tool: uv (setuptools build backend)
  test_runner: pytest 9 + pytest-cov
  package_manager: uv
  ci_provider: github-actions
  deployment_target: railway
gates_passed: 8
gates_failed: 1
---

## Stack Components

**Language: Python ≥ 3.12** (`pyproject.toml` `requires-python = ">=3.12"`). Type checking is configured: `[tool.mypy]` in `pyproject.toml` (`files = ["."]`, `explicit_package_bases = true`, not strict) and `uv run mypy .` runs in `.github/workflows/pr-quality.yml`. Pydantic v2 models (`schemas.py`) type the API boundary.

**Framework: FastAPI 0.139.2** (from `uv.lock`) for the HTTP API, **SQLAlchemy 2** for ORM access (`models.py`, `database.py`), **Alembic** for schema changes (`migrations/`, run on deploy from `railway.json`), and **MCP SDK 2.0.0** (`mcp_server.py`) for the agent surface. httpx is already a runtime dependency.

**Build tool / package manager: uv** (`uv.lock`; uv 0.13 locally). It uses the setuptools build backend, and only `onboarding_cli` and `schemas` are packaged as `py-modules`. CI runs `uv sync --locked --group dev`.

**Test runner: pytest 9.1** with pytest-cov (branch coverage, `fail_under = 88`) and respx for HTTP mocking. There are 17 test modules in `tests/`, and PostgreSQL-backed tests use `TEST_DATABASE_URL`.

**Lint:** ruff, with defaults only (no `[tool.ruff]` section), run in CI. **Git hooks:** `lefthook.yml` defines pre-commit ruff and mypy on staged `*.py` files, but lefthook isn't installed, so the hook prints "Can't find lefthook in PATH" and passes. That one is for the health check.

**CI/CD:** GitHub Actions: `pr-quality.yml` (ruff, mypy, pytest), `deploy-production.yml` (exact-SHA Railway release), `pr-ai-review.yml`. **Deployment:** Railway (`railway.json`: `alembic upgrade head` then uvicorn, health check `/health`).

**Layout:** flat repository root with 13 top-level modules (`main.py`, `query.py`, `auth.py`, `mcp_server.py`, `seed.py`, …) and no package. AGENTS.md says to keep code in the root "until a package layout is introduced deliberately".

**Instruction files:** `AGENTS.md` holds the project rules. `.github/copilot-instructions.md` contains toolkit lesson notes, not project rules. Skills are under `.claude/`, `.codex/`, `.github/`.

**Scope note (from PRD v2):** the refresh workflow adds components the stack does not have yet: an LLM adapter (Claude Code first, a hosted API provider such as OpenRouter later) and a source fetcher/extractor. They are not scored here because nothing exists on disk. They are covered by the compensation rules below.

## Quality Gate Assessment

| Component   | Typed | Convention | Training Data | Documented | Verdict |
|-------------|-------|------------|---------------|------------|---------|
| Language (Python + mypy) | ✓ | — | — | — | pass |
| Framework (FastAPI + SQLAlchemy 2 + Alembic) | — | ~ | ✓ | ✓ | pass with gap |
| Build tool (uv) | — | ✓ | ✓ | ✓ | pass |
| Test runner (pytest) | — | — | ✓ | ✓ | pass |

Legend: ✓ = pass, ✗ = fail, ~ = partial (counted as the one gap), — = not applicable

Supporting library note: **MCP SDK 2.0.0** is mainstream within Python agent tooling but recent, so fewer of its 2.x idioms are in training data than for 1.x. It is not in the refresh workflow's scope; it is listed for awareness.

### Gate Details

- **Typed: pass.** Evidence: `[tool.mypy]` in `pyproject.toml`, and `uv run mypy .` in `pr-quality.yml`. Pydantic models in `schemas.py`. Function signatures are annotated; a grep of root modules shows return annotations throughout, with multi-line signatures carrying them on later lines. Note: mypy is not strict (no `disallow_untyped_defs`), so a new unannotated function would pass CI silently.
- **Convention: partial.** FastAPI is minimal by design: it doesn't dictate folder layout, router placement, or where background jobs live. The project compensates only partly: AGENTS.md has one layout rule ("keep application code in the repository root"), with nothing on where a new independent module goes, how modules depend on each other, or how DB sessions are obtained outside a request. The refresh workflow is a separate application (PRD v2, FR-001), and without a convention an agent will guess its location and whether it may import API modules.
- **Training data: pass.** FastAPI, SQLAlchemy 2, Alembic and pytest are the mainstream choices in the Python ecosystem. uv is newer (2024) but is now the dominant Python project manager and widely represented.
- **Documented: pass.** FastAPI (fastapi.tiangolo.com), SQLAlchemy 2.0 (docs.sqlalchemy.org/en/20), Alembic, pytest and uv (docs.astral.sh/uv) all have current, versioned official docs.

## Gaps & Compensation

### 1. Convention: where the new workflow lives, and what it may touch (partial)

**Why it matters:** PRD v2 makes the refresh workflow an independent application that shares the data store but not the API process. With a flat root layout and no module rules, an agent is likely to (a) drop new files beside `main.py`, (b) import FastAPI dependencies or request-scoped sessions into a batch job, or (c) write to user/license/token tables. (c) breaks the PRD's "limitation data only" constraint.

**Compensation:** document the workflow's home, its allowed imports, how it gets a DB session, and its write boundary (rules below).

### 2. Typed: strictness is optional (note, not a failed gate)

**Why it matters:** non-strict mypy accepts unannotated new functions. LLM-facing code (prompt in, JSON out) is where shapes drift most.

**Compensation:** require annotations and Pydantic validation for every LLM output, at least in the new module. Optionally turn on strict mypy for the new package only.

### 3. New, low-training-data surfaces (scope note)

**Why it matters:** headless Claude Code invocation, and OpenRouter's API later, are recent and change often. An agent may invent flags or response shapes.

**Compensation:** keep the LLM behind one interface, and pin how it is invoked in the instruction file.

### Recommended Instruction File Additions

Paste into `AGENTS.md`:

```markdown
## Refresh Workflow (PRD v2) — Module Layout

- The limitation-data refresh workflow is an independent application. Put it in its own
  package (e.g. `refresh/`), not in the repository root beside `main.py`. This is the
  deliberate package-layout exception to the root-layout rule above.
- The workflow must not import from `main.py`, `auth.py`, or FastAPI dependencies. It may
  import `models.py` (`Source` and `Limitation` only), `database.py`
  (`create_session_factory` / `create_database_engine`), and `schemas.py`.
- Open DB sessions explicitly from `create_session_factory()` in a `with` block; never use
  the request-scoped `get_db` dependency.
- Write boundary: the workflow writes only limitation data (`Source`, `Limitation`) plus its own
  run-record and source-list tables. Never read or write `User`, `License`, `Token`,
  `LifecycleEvent`, `AuthGrant` or `OAuthState`. A test must assert this.
- Schema changes for run records and the source list go through a new Alembic revision in
  `migrations/versions/`. Do not alter existing limitation columns that the API reads.
```

```markdown
## Refresh Workflow — Types and LLM Boundary

- Every function in the refresh package has full parameter and return annotations.
- Every LLM response is parsed into a Pydantic model before use. Reject (do not coerce) any
  finding missing source_url, quote, confidence, or verification_state, and record the
  rejection reason for the run summary.
- The LLM sits behind one interface (e.g. `class Classifier(Protocol)`) with one
  implementation per backend. The Claude Code backend is selected by a CLI switch; a hosted
  API backend (e.g. OpenRouter) is added later as another implementation without changing
  callers.
- Tests never call a real LLM or fetch real pages: use a fake Classifier and respx-mocked
  HTTP. The quote check (the quote must appear in the fetched page text) is unit-tested.
- No LLM provider key, database URL or token may appear in logs, run summaries, or stored
  run records.
```

Optional `pyproject.toml` addition (stricter typing only for the new package):

```toml
[[tool.mypy.overrides]]
module = ["refresh.*"]
disallow_untyped_defs = true
disallow_incomplete_defs = true
```

## Summary

**Overall agent-readiness: ready with compensation.** The stack meets 8 of 9 criteria. Python is type-checked in CI, FastAPI, SQLAlchemy 2, Alembic, pytest and uv are mainstream and well documented, and CI already enforces ruff, mypy and 88% branch coverage.

**Key strengths:** typed boundaries (Pydantic), a strong test suite with HTTP mocking already in place (respx), and a CI quality gate that will catch the new module too.

**Key gap:** conventions. FastAPI and the flat root layout give an agent no guidance on where an independent workflow lives or what it may touch. That matters for this change, because the PRD's write boundary is "limitation data only". Paste the two AGENTS.md blocks above before planning.

**Also seen (for the health check):** lefthook is configured but not installed, so pre-commit checks are silently skipped. mypy and ruff use mostly default settings.

**Next step:** `/10a-health-check`.
