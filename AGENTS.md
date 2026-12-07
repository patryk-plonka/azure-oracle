# Repository Guidelines

Azure Oracle (AzLimits) is a Python 3.12 FastAPI scaffold for a source-backed Azure limitations API and MCP surface. Treat the current application as intentionally minimal; the MVP product contract is defined in @context/foundation/archive/2026-12-06-prd.md (PRD v1, read-only API + MCP), the active change (limitation data refresh workflow) in @context/foundation/prd.md (PRD v2, delta), and the selected stack in @context/foundation/tech-stack.md.

## Hard Rules

- Return no public limitation record without its source URL, quote or excerpt, confidence, and verification state. A record without provenance is a defect.
- Never log, return, commit, or hard-code raw API tokens, OAuth credentials, or other secrets. Tokens must be stored only as hashes.
- Check token validity and the Demo license state before a protected response reaches limitation data.
- Keep the MVP API and MCP-first. Do not add a web dashboard, automatic IaC remediation, other cloud providers, or advanced billing without an explicit scope change in a PRD under @context/foundation/.

## Project Structure

- `main.py` is the current executable entry point; keep application code in the repository root until a package layout is introduced deliberately.
- `concept.md` and `concept/` contain product research and the seed Azure-limitation material. Preserve source and verification metadata when evolving that dataset.
- `context/foundation/` is the project handoff: consult `archive/2026-12-06-prd.md` (PRD v1) for the MVP requirements and guardrails, `prd.md` (PRD v2) for the active refresh-workflow change, and `tech-stack.md` for the chosen tooling and deployment direction.
- `context/archive/` is immutable. Do not edit archived material; create a new change instead.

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

## Development Commands

- Run `uv sync` to create or update the local environment from `pyproject.toml` and `uv.lock`.
- Run the API locally with `uv run uvicorn main:app --reload` (needs `DATABASE_URL`); production on Railway runs `alembic upgrade head` then uvicorn (see `railway.json`).
- Apply schema changes with `uv run alembic upgrade head`.
- Use `uv` for dependency changes; update both `pyproject.toml` and `uv.lock` through its normal workflow.

## Code and Tests

Use Python 3.12 or later, as declared in `pyproject.toml`. Add focused tests alongside any new behavior in `tests/`.

Run the same checks as pull request CI (`.github/workflows/pr-quality.yml`):

```bash
uv sync --locked --group dev
DATABASE_URL="$TEST_DATABASE_URL" uv run alembic upgrade head && DATABASE_URL="$TEST_DATABASE_URL" uv run alembic check  # disposable DB only
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest tests/ -v --cov --cov-branch --cov-report=term-missing
uv export --locked --no-hashes --format requirements-txt --no-emit-project --output-file requirements-audit.txt
uv run pip-audit -r requirements-audit.txt --disable-pip --no-deps
```

- PostgreSQL-backed tests need `TEST_DATABASE_URL` pointing at a disposable database, never the operator or Railway database.
- Coverage is branch coverage with `fail_under = 88` in `pyproject.toml`; do not lower it without an explicit, reviewed policy change.
- Mock outbound HTTP with respx; tests must not reach real external services.
- Format with `uv run ruff format .` (line length 100, LF endings; `context/`, `concept/` and Markdown are excluded).
- Tests collect without a database; only PostgreSQL-backed tests need `TEST_DATABASE_URL`. Open sessions through `database.get_session_factory()`, never at import time.
- New dependencies must pass the dependency audit; CI runs it on every pull request and before every production deploy.
- Copy `.env.example` to `.env` for local settings; never commit real values.

## Commits

Use Conventional Commits, as the history does: `type(scope): subject` with types `feat`, `fix`, `chore`, `docs`, `test` (e.g. `docs(skill): record implementation review and triage`). Keep subjects concise and imperative. Before opening a pull request, run the CI checks above.
### Branches and `main`

- Never commit directly to `main` or push to it. Work on a branch (`git checkout -b <type>/<topic>`) and merge through a pull request.
- Why: `main` has no GitHub branch protection, so nothing enforces this rule except this instruction. The PR-only gates (the `alembic check` schema-drift step in `pr-quality.yml` and the advisory AI review) run only on pull requests. A direct push to `main` also starts a production deploy (`deploy-production.yml`) without them.
- If you find yourself on `main` with changes, create a branch before committing. Do not use `git push origin main`, force pushes, or `--no-verify` to get around this.
