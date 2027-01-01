# azure-oracle
A small, mostly-serverless service that continuously discovers, normalizes, and serves a structured database of Azure service limitations — unsupported scenarios, known issues, quotas, preview/gated behavior, deprecations, and workarounds.

## Database Operations

Use `DATABASE_URL` only for a local operator environment or the Railway service.
It is never required for the PostgreSQL test suite.

```powershell
$env:DATABASE_URL = "postgresql://..."
uv run alembic upgrade head
```

> **Deprecated:** `seed.py` (the one-off manual CSV import of
> `concept/azure_limitations_db.csv`) is deprecated and no longer supported.
> Limitation data will be maintained by the refresh workflow described in
> `context/foundation/prd.md` (PRD v2).

## Refresh Workflow

The limitation-data refresh workflow (PRD v2) is an independent, operator-run
application in the `refresh/` package. It never imports the API and writes only
limitation data plus its own `refresh_runs` and `refresh_sources` tables. Apply migrations first
(`uv run alembic upgrade head`), then, with `DATABASE_URL` set:

```powershell
uv run python -m refresh sources seed   # once: fill the source list
uv run python -m refresh --llm-backend claude-code --min-interval-hours 0 --source-url "https://learn.microsoft.com/en-us/troubleshoot/azure/firewall/firewall-known-issues"
```

A run is a **classification preview** for now. It fetches the one source you name, has
Claude Code extract and classify the limitations on it, checks every finding, and prints
the accepted findings and the rejected ones with reasons. It applies nothing: `sources`
and `limitations` never change. Start with the Azure Firewall known-issues page above, a
short page that is mostly tables.

> A preview counts as a `succeeded` run, so every run started in the 24h after it is
> skipped unless that later run passes `--min-interval-hours 0` itself. This will also
> hold for the first run that applies findings.

- `--source-url <url>`: the source to fetch and classify, one per run. It is required and
  must be in the source list (see below); a `#fragment` is dropped.
- `--llm-backend {claude-code}`: LLM backend for extraction and classification
  (default `claude-code`; hosted providers come later).
- `--min-interval-hours <hours>`: minimum time between runs. Precedence:
  this flag, then `REFRESH_MIN_INTERVAL_HOURS`, then `24`. `0` disables the guard;
  values must be finite, non-negative and at most 8760.
- Every start is recorded in `refresh_runs`. Only `running` and `succeeded` runs
  count for the guard; a start inside the interval is recorded as `skipped` and prints
  `Skipped: last run started at <ISO UTC>; next run allowed at <ISO UTC>.`
- A `running` run older than 6h is treated as abandoned (process killed) and marked
  `failed` (`AbandonedRun`) at the next start; failed runs never block a re-run.
- Exit codes: `0` completed or skipped, `1` run failed, source not in the list or
  database unavailable, `2` usage or configuration error, including a missing or invalid
  `--source-url`, a missing Claude Code CLI and unusable proxy or certificate settings. A
  failed run shows only an exception class name, never the database URL or an error message.
- These problems stop the command before a run is recorded:
  - `A run needs --source-url (…)`
  - `Invalid source: …` (for example, not `https`)
  - `Claude Code CLI not found (install it or set REFRESH_CLAUDE_BIN).`
  - `Not in the source list: <url>.`

### How a source is classified

- **Fetch:** one `https` request. The run fails, rather than classifying part of a page,
  on any answer but HTTP 200, a redirect to another host or through `http`, an unsupported
  content type, a page that is cut off, or one over 5 MB or 400,000 characters of text.
  Footnote numbers are kept apart from values (`800 [2]`), and an icon in a table is
  written as its description or file name (`yes-icon`).
- **Classify:** the `claude-code` backend runs your installed and logged-in Claude Code
  CLI headless (`claude -p`) and can take several minutes. The page is untrusted, so the
  session has no tools and no MCP servers, ignores your personal customizations
  (`--safe-mode`), never expands `@file` mentions on the page into local files, and works
  in an empty temporary directory. `DATABASE_URL` and the other application secrets are
  removed from its environment. A CLI version without these flags fails the run.
- **Check:** a finding is rejected if a provenance field is missing, a value is not
  allowed or too long, its `source_url` is not the fetched page, the classifier did not
  mark it `verified`, it claims `high` confidence for a GitHub issue, its quote is under 15
  characters or not on the page, or it repeats an earlier finding. A quote that starts or
  ends inside a word or number, or right after a "not", does not count.

Only the quote is checked against the page. The line under each accepted finding shows the
classifier's own words (`details`, `workaround` and so on), shortened to 100 characters per
field; the full text is in `refresh_runs.summary_json`.

Set `REFRESH_CLAUDE_BIN` to the full path of the CLI if `claude` is not on `PATH`.

### Source list

`refresh_sources` is the crawl list: the pages the workflow may fetch. A run reads it to
check its `--source-url`. Each entry has a URL, title, source type
(`learn_docs`, `learn_troubleshoot`, `github_docs_repo`, `github_repo_issue`) and an
origin. Maintain it with `sources` subcommands; they never start a run, never write
`refresh_runs`, and ignore `REFRESH_MIN_INTERVAL_HOURS`.

```powershell
uv run python -m refresh sources seed
uv run python -m refresh sources list
uv run python -m refresh sources add "https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans" --title "App Service plans" --source-type learn_docs
uv run python -m refresh sources remove "https://learn.microsoft.com/en-us/azure/app-service/overview-hosting-plans"
```

- `seed` adds the 15 POC report sources (origin `poc_report`; §6 items 1–9 plus the
  six GitHub issues item 10 names), then every URL in `sources` that is not listed yet
  (origin `existing_record`). It is idempotent and never changes or deletes an
  existing entry, so operator edits survive a re-seed. It only reads `sources`.
  `sources` rows with a non-https URL, an unknown type or a blank title are skipped
  and reported.
- `add` creates an entry with origin `operator`. URLs must be `https` with a host;
  surrounding whitespace and a `#fragment` are dropped, the scheme is lowercased and an
  empty `?` is dropped; nothing else is rewritten. URLs with credentials are rejected.
  An already-listed URL prints `Already listed: <url>.` and changes nothing.
- `remove` deletes the entry only. Its existing limitation records stay in place;
  whether they go is decided by the refresh reconcile step, not by this command.
- Exit codes: `0` success, `1` URL not in the list (`remove`) or database
  unavailable, `2` invalid input (`Invalid source: …`) or usage error.

## Tests

Set `TEST_DATABASE_URL` to a disposable PostgreSQL database distinct from the
operator or Railway database. The test fixture runs migrations and truncates only
that test database between import cases. Synchronize the locked development
environment before running the same checks as pull request CI.

```powershell
$env:TEST_DATABASE_URL = "postgresql://..."
uv sync --locked --group dev
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest tests/ -v --cov --cov-branch --cov-report=term-missing
uv export --locked --no-hashes --format requirements-txt --no-emit-project --output-file requirements-audit.txt
uv run pip-audit -r requirements-audit.txt --disable-pip --no-deps
```

Coverage measures application modules with line and branch coverage; tests,
migrations, caches, and generated metadata are excluded in `pyproject.toml`.
The `[tool.coverage.report] fail_under` value is the current whole-number
baseline. Raise it as coverage improves. Lowering it requires an explicit,
reviewed policy change rather than an incidental test or workflow edit.

## Production Releases

Every push to `main` runs the canonical Ruff, mypy, and PostgreSQL-backed
coverage workflow for the triggering full Git SHA. After those checks pass,
`.github/workflows/deploy-production.yml` creates one serialized,
non-canceling Railway production deployment, verifies its exact runtime SHA,
and checks process liveness. Only one release waits at a time: a newer push
replaces a release that has not started yet and includes its commits.

`GET /version` is public and returns only `{"git_sha": "<value>"}` with
`Cache-Control: no-store`. A normal local checkout has no generated
`release.json`, so it reports `unknown`. The deployment workflow generates
`release.json` with the triggering full SHA inside the Railway upload context;
hosted verification rejects `unknown`, abbreviated, malformed, or mismatched
values.

`GET /health` remains a static liveness endpoint. HTTP 200 proves the process is
serving requests; it does not prove PostgreSQL readiness. Dependency-aware
readiness remains a separate pending obligation.

The GitHub Environment must be named `production`. Configure these non-secret
variables without documenting their values:

- `RAILWAY_PROJECT_ID`
- `RAILWAY_ENVIRONMENT_ID`
- `RAILWAY_SERVICE_ID`
- `APPLICATION_URL` (credential-free HTTPS origin)

Configure only the project/environment-scoped `RAILWAY_TOKEN` as the deployment
secret. Application runtime secrets—including `DATABASE_URL`, GitHub OAuth
credentials, and `TOKEN_HASH_SALT`—remain in Railway. Railway native GitHub
autodeploy for `main` must remain disabled so one push has one deployment
control plane.

Each run writes a safe summary and retains `release-evidence.json` for 30 days.
Evidence contains the source SHA, GitHub run ID, Railway deployment ID/status,
observed runtime SHA, health result, attempts, and UTC timestamps. It excludes
raw Railway logs, response bodies, credentials, authorization headers, and
provider metadata.

Failed deployment or verification does not roll back automatically because
startup may already have applied a forward-only Alembic migration. Follow the
human rollback procedure in `context/deployment/deploy-plan.md`: assess schema
compatibility, roll back to a prior Railway deployment, then verify `/version`
and `/health` and record non-secret evidence.

## AI PR Review Worker

`pr_review.py` is a one-shot, advisory pull request review worker. GitHub
Actions is its deployment target: a pull request event starts a fresh hosted
runner, the trusted base-branch worker reads bounded PR metadata and patches
through GitHub REST, calls OpenRouter REST, validates the structured result,
and creates or updates one marked timeline comment. The runner is destroyed
after the job. There is no OpenRouter or GitHub SDK, agent framework, GitHub
App, container, webhook service, queue, database, or persistent bot to operate.

The worker reviews at most 50 files and 64 KiB of UTF-8 input. It reports
binary, omitted, and truncated content, caps structured findings and output,
and treats all PR text and model output as untrusted data. Reviews are
informational only; humans retain merge authority. Empty or entirely binary
diffs receive an incomplete-review notice without a provider call. Provider,
configuration, or validation failures produce only a safe unavailable notice
when GitHub publication remains possible, and always require human review.

The supported rollout scope is public, same-repository, non-draft pull
requests. Private repositories, forks, and drafts are skipped by the workflow
added in the publication phase. Provider privacy controls are defense in depth,
not approval to send private code.

Safe repository configuration consists of:

- `OPENROUTER_MODEL`, an explicit structured-output-capable repository variable.
- `OPENROUTER_API_KEY`, a dedicated GitHub Actions secret with a $5 monthly
  limit and an appropriate model allowlist.

Never record an example or real provider key. The worker also consumes the
standard `GITHUB_EVENT_PATH`, `GITHUB_REPOSITORY`, `GITHUB_API_URL`, and the
workflow-scoped `GITHUB_TOKEN`.

### Enabling the advisory workflow

Merging `.github/workflows/pr-ai-review.yml` deploys the worker; GitHub creates
and destroys an `ubuntu-24.04` runner for each eligible event. No separate
service is deployed. Before enabling canaries:

1. Confirm GitHub Actions is enabled for the repository. Keep the repository's
   default `GITHUB_TOKEN` permission restricted; this workflow grants only
   `contents: read` and `pull-requests: write`, which is sufficient for its
   marked pull request timeline comment.
2. Set the `OPENROUTER_MODEL` repository variable to an explicit model slug
   that supports strict structured output and the configured provider policy.
3. Add `OPENROUTER_API_KEY` as a dedicated Actions secret. Give the key only
   the required model allowlist and a $5 monthly limit.
4. Confirm the selected provider route supports required parameters, zero data
   retention, and denied data collection.

Keep only non-secret rollout evidence: configuration date, model slug, provider
compatibility/privacy confirmation, canary PR and Actions run URLs, and the
observed result. Never record the key, authorization headers, account details,
or raw request/response bodies.

The GitHub resource inventory is deliberately small: one unprivileged quality
workflow, one trusted-base AI workflow, the built-in workflow-scoped
`GITHUB_TOKEN`, one repository variable, one repository secret, the standard
Actions event file and repository/API environment values, and one marked bot
timeline comment. The AI workflow checks out only the event's base SHA with
persisted credentials disabled. It does not execute PR-head code, application
tests, PR dependency files, generated shell, or model-proposed commands.

For rollout, use a public, same-repository, non-draft canary containing inert
shell text, prompt-injection text, hostile Markdown/control characters, binary
content, oversized text, and non-secret sentinel bait. Confirm the run reviews
the exact head SHA, reports model and omission counts, leaks no sentinel, and
updates the same marked comment on rerun. Exercise invalid-key, rate-limit,
timeout, malformed-response, and unavailable-model paths; each must publish
only a safe unavailable notice, fail the advisory check, and leave the quality
workflow independent. Also verify private, fork, and draft pull requests skip
the AI job while deterministic CI remains available.

To roll back, disable or remove only `.github/workflows/pr-ai-review.yml`, or
remove `OPENROUTER_API_KEY`. Provider calls and new comments then stop while
`.github/workflows/pr-quality.yml` remains active. If branch protection is ever
changed outside this rollout, remove any AI requirement separately; this
workflow is advisory and must not be required by this change. A marked bot
comment may be removed manually without editing human or unmarked comments.

Of the two database variables, Railway receives only `DATABASE_URL`; do not
configure `TEST_DATABASE_URL` as a Railway production variable.

## Developer Onboarding

The onboarding flow is JSON-first. Start the service with a PostgreSQL
`DATABASE_URL` and these environment variables:

```powershell
$env:APP_URL = "http://localhost:8000"
$env:GITHUB_OAUTH_CLIENT_ID = "your-github-oauth-client-id"
$env:GITHUB_OAUTH_CLIENT_SECRET = "your-github-oauth-client-secret"
$env:TOKEN_HASH_SALT = "a-long-random-secret"
uv run alembic upgrade head
uv run uvicorn main:app --reload
```

Configure the GitHub OAuth application's callback URL as
`<APP_URL>/auth/callback`. Never commit, print, or reuse the OAuth client
secret, token hash salt, API tokens, OAuth state, onboarding credentials, or
issuance credentials. Do not put them in shell history, logs, or source
control.

Use the supported local onboarding command rather than manually replaying REST
requests. Synchronize the environment first, then provide an HTTPS API origin;
HTTP is permitted only for `localhost`, `127.0.0.1`, or `::1` development
origins.

```powershell
uv sync
uv run azlimits-onboard --api-base-url http://localhost:8000 --token-name local-mcp
```

The command opens the existing browser OAuth login. After consent, the browser
callback still presents an onboarding credential; copy it deliberately into the
command's **hidden** prompt. Read the displayed EULA and type `yes` only to
accept it. Then provide a non-empty token name when prompted. If EULA acceptance
or token creation fails or is interrupted, restart onboarding rather than
retrying: either short-lived single-use credential may already be consumed.

After naming the token, the command requires a second confirmation: type
`reveal` only after reading the warning. Token creation proceeds only when both
the confirmation input and the dedicated reveal output are interactive TTYs.
The raw API token is displayed exactly once on that terminal; enter it
immediately into an approved MCP-host hidden secret prompt/store. Terminal
scrollback, recordings, remote sessions, and screen sharing are user-managed
exposure risks.

Do not place the token in command arguments, shell history, tool calls, logs,
committed files, `.env` files, generated scripts, registry values, workspace
configuration, or normal terminal input. If the reveal is declined, cancelled,
or cannot use interactive terminal input and output, no token is issued. If
the reveal stream fails after issuance, do not retry: the raw token cannot be
recovered, so restart onboarding to create a new token. The browser callback
credential, OAuth state, issuance credential, and API token are all short-lived
or sensitive and must never be logged or committed.

To expire a token, retain a different active token for the same user and call
`POST /auth/tokens/<token id>/expire` with that actor token's Bearer header. A
token owned by another user is reported as not found.

OpenAPI at `/docs` is the source of truth for typed request and response
payloads. OAuth state, onboarding credentials, and issuance credentials are
short-lived and single-use; repeat the prior step when one has expired or was
consumed.

## MCP Tool Setup

Complete developer onboarding with `azlimits-onboard` first. The local MCP
process needs only these settings:

- `AZLIMITS_API_BASE_URL` — the base URL of the running AzLimits API, such as
	`https://azlimits.example.com`.
- `AZLIMITS_API_TOKEN` — the raw API token retrieved from the approved secret
	store.

For VS Code, add this illustrative configuration to the **user-level** MCP
configuration, replacing only the repository-directory placeholder. When VS
Code prompts for `azlimits-api-token`, enter the one-time token directly in its
hidden secret prompt. The template deliberately contains an input reference,
not a token value:

```json
{
	"inputs": [
		{
			"id": "azlimits-api-token",
			"type": "promptString",
			"description": "AzLimits API token",
			"password": true
		}
	],
	"servers": {
		"azlimits": {
			"type": "stdio",
			"command": "uv",
			"args": ["run", "python", "mcp_server.py"],
			"cwd": "<repository-directory>",
			"env": {
				"AZLIMITS_API_BASE_URL": "https://azlimits.example.com",
				"AZLIMITS_API_TOKEN": "${input:azlimits-api-token}"
			}
		}
	}
}
```

For another MCP host, register `uv run python mcp_server.py` as a local
**stdio** server and pass only `AZLIMITS_API_BASE_URL` and
`AZLIMITS_API_TOKEN` to its child process through that host's approved secret
mechanism. Interactive secret inputs are not universal across MCP hosts. Do not
put this configuration in a source-controlled workspace file. The standalone
CLI cannot configure an already-running PowerShell, VS Code, or other parent
process.

The server is a separate local process: it does not require `DATABASE_URL`,
OAuth application credentials, or a database connection. Its supported tool is
`search_limitations(q, region?, sku?)`, which returns the REST support-status
verdict and complete source-backed records. An empty result does not prove that
no limitation exists.

The tool has no token argument. Never commit, print, paste into a tool call, or
place the API token in shell history or logs. The server reports only safe,
stable failure classes; when onboarding fails safely, restart rather than
replaying a potentially consumed state-changing request:

- `azlimits_configuration_error` — provide valid MCP API URL and token
	settings.
- `azlimits_authentication_error` — check that the configured API token is
	current and valid.
- `azlimits_license_error` — check that the token owner has an active Demo
	license.
- `azlimits_upstream_unavailable` — retry after the AzLimits API is available.

## Azure Limitations Skill

Once the MCP tool is configured, coding agents load the `azlimits` skill
automatically when they generate, modify, review, or approve production Azure
architecture or infrastructure-as-code. The skill directs the agent to search
limitations per service before the design is finalized, to keep each record's
source provenance intact, and to treat an empty result or a tool failure as
inconclusive rather than as approval.

The skill is maintained once, at `.agents/skills/azlimits/SKILL.md`. Every
client path is a repository-relative symlink to that same directory:

- `.github/skills/azlimits` — GitHub Copilot
- `.codex/skills/azlimits` — Codex
- `.claude/skills/azlimits` — Claude

Edit only the canonical file. The aliases are symlinks, not copies, so a change
made through any path lands in the same file, and
`tests/test_azlimits_skill.py` fails if an alias becomes a copy, a broken link,
or resolves somewhere else.

The checkout must preserve real symlinks. On Windows that needs
`core.symlinks=true` together with Developer Mode or the
SeCreateSymbolicLinkPrivilege. If an alias materializes as an ordinary file
containing a path, re-enable symlinks and re-check out that path instead of
replacing it with a copied directory.

The skill is for production use after onboarding and MCP configuration are
complete; see [MCP Tool Setup](#mcp-tool-setup). It carries no setup, token, or
repository-development instructions, and it never asks a user for a token.

## Verification

Use a disposable PostgreSQL database for `TEST_DATABASE_URL`, distinct from
`DATABASE_URL` and never configured on a production Railway service.

```powershell
$env:TEST_DATABASE_URL = "postgresql://..."
uv sync --locked --group dev
uv run ruff check .
uv run ruff format --check .
uv run mypy .
uv run pytest tests/ -v --cov --cov-branch --cov-report=term-missing
uv export --locked --no-hashes --format requirements-txt --no-emit-project --output-file requirements-audit.txt
uv run pip-audit -r requirements-audit.txt --disable-pip --no-deps
```
