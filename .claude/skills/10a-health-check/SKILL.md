---
name: 10a-health-check
description: >
  Health-check an existing project: dependency audit, security scan, test
  runner detection, CI/CD and missing-config analysis. Writes
  context/foundation/health-check.md with prioritized fixes and an
  agent-readiness verdict. Non-interactive: never prompts, never runs the test
  suite or installs anything; missing tools and failed checks are recorded as
  warnings, an existing report is archived and replaced, and every run ends
  with a machine-readable result line. Use AFTER /10m-stack-assess (brownfield
  chain), BEFORE /10a-roadmap.
---

# /10a-health-check — Audit an existing project for agent-readiness (autonomous)

This skill is the brownfield counterpart to `/10a-bootstrapper`. Where the bootstrapper scaffolds a new project and verifies the scaffold, health-check runs the same three gates (pre-check, in-check, post-check) as an assessment of an existing codebase.

It sits in the brownfield chain: `/10m-shape → /10a-prd → /10m-stack-assess → /10a-health-check → /10a-roadmap`. Its single job: audit the project's dependency health, test infrastructure, CI/CD configuration and configuration completeness, then write a structured report with prioritized fixes and an agent-readiness verdict.

When `context/foundation/stack-assessment.md` exists (from `/10m-stack-assess`), health-check links its findings to the quality-gate gaps found there. Stack assessment evaluates the *stack choice*; health-check evaluates the *project state*.

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Decisions the interactive version delegated to the user or left to judgment are fixed:

| Situation | Fixed behavior |
|---|---|
| No project markers in cwd | Error; nothing written. |
| Explicit stack-assessment path does not exist | Error; nothing written. |
| No `stack-assessment.md` (default path) | Run without it; record a warning. |
| Audit / outdated / test tool missing, network failure, timeout | Skip that check; record it in `checks_skipped` and as a warning. |
| Tests | Only list or collect them; never run the suite, never install dependencies. |
| `health-check.md` already exists | Archive the old file to `context/foundation/archive/`, write the new report at `health-check.md`, raise `version`. |
| `health-check.md` has uncommitted changes | Block; nothing written. |
| A check modified a tracked file | Block; nothing written. |
| A check created new untracked files | Remove exactly those files; record a warning. |
| Course chain vs standalone framing | Always the workflow framing: Category A (fix now) and Category B (handled by later workflow steps). No course lesson links. |

Every run ends with a result line (see "Result line") so the calling orchestrator can branch on the outcome.

The report format lives at `references/health-check-schema.md` (relative to this SKILL.md). Read it before writing the report.

## Result line

The last lines of output are always one of:

```
RESULT: written context/foundation/health-check.md (health: <healthy|needs-attention|critical-issues>, critical: <C>, high: <H>, test-runner: <yes|no>, fixes: <N>, skipped-checks: <S>, warnings: <W>)
NEXT: /10a-roadmap
```

```
RESULT: blocked <reason-code>
RESULT: error <reason-code>
```

`health` is informational: even `critical-issues` does not stop the workflow. An orchestrator that wants a human to look first should use `skipped-checks` and `warnings` (for example with `--strict`). On `blocked` / `error` nothing is written.

## Relationship to other skills

- `/10m-stack-assess` — upstream. Produces `context/foundation/stack-assessment.md`. Optional input — health-check runs without it, but the report is richer when gaps are linked.
- `/10a-bootstrapper` — greenfield parallel. Same three gates, different application (scaffold verification vs existing project audit).
- `/10m-shape`, `/10a-prd` — earlier in the brownfield chain. The PRD's `## Scope of Change` is used to rank findings that matter for the planned work.
- `/10a-roadmap` — downstream. Next step in the brownfield foundation.
- `/10m-infra-research`, `/10x-agents-md` — the later steps that Category B findings point to.

## Inputs

Required:

1. An existing codebase in cwd with at least one recognizable project marker.

Optional:

1. `context/foundation/stack-assessment.md` — cross-referenced with the quality-gate gaps.
2. `context/foundation/prd.md` — if present with `context_type: brownfield`, its `## Scope of Change` ranks findings relevant to the planned work first.

Argument: an optional path to the stack assessment (e.g. `/10a-health-check @context/foundation/stack-assessment.md`). Strip a leading `@`. An explicit path that does not exist is an error (the caller named a file it expected), unlike the default path, whose absence is only a warning.

## Process

Keep a `WARNINGS` list for the whole run. Every warning goes into the report's `## Run Notes`, the closing summary and the result line count.

### Step 0 — Preconditions

1. **Stack-assessment argument.** If a path was passed and `test -f "<path>"` fails, print `error: no stack assessment at <path>.` then `RESULT: error stack-assessment-not-found` and STOP.

2. **Project markers.** Detect them:

   ```bash
   find . -maxdepth 1 \( -name "package.json" -o -name "Cargo.toml" -o -name "pyproject.toml" -o -name "setup.py" -o -name "requirements.txt" -o -name "go.mod" -o -name "Gemfile" -o -name "composer.json" -o -name "*.csproj" -o -name "*.sln" -o -name "pubspec.yaml" -o -name "pom.xml" -o -name "build.gradle*" \) 2>/dev/null
   ```

   If none are found, print `error: no project markers in <cwd>. /10a-health-check needs an existing codebase; for a new project use /10m-tech-stack-selector and /10a-bootstrapper.` then `RESULT: error no-project-markers` and STOP.

3. **Language family.** Map markers to a family: `package.json` → js; `pyproject.toml`/`setup.py`/`requirements.txt` → python; `Cargo.toml` → rust; `go.mod` → go; `Gemfile` → ruby; `composer.json` → php; `*.csproj`/`*.sln` → dotnet; `pubspec.yaml` → dart; `pom.xml`/`build.gradle*` → java. More than one family → `multi`: run the checks for each family and queue the warning `Several language families detected (<list>); checks run for each.`

4. **Dirty report.** If git is available and `git status --porcelain -- context/foundation/health-check.md` is non-empty, a person is editing the report. Print `blocked: context/foundation/health-check.md has uncommitted changes; commit or discard them, then re-run.` then `RESULT: blocked dirty-health-check` and STOP.

5. **Snapshot.** If cwd is a git repository, record `git status --porcelain --untracked-files=all` as **BEFORE**. If not, queue the warning `Not a git repository — files created by the checks cannot be detected.` and skip Step 3.5 later.

6. **Optional inputs.** Load the stack assessment (argument path, else `context/foundation/stack-assessment.md`). If absent, queue `No stack-assessment.md — cross-reference skipped; run /10m-stack-assess for quality-gate analysis.` Load `context/foundation/prd.md` if it exists with `context_type: brownfield` and read its `## Scope of Change`.

### Command rules (all checks)

- **Read-only.** Never run fix or install commands: no `npm audit fix`, `npm install`/`ci`, `pip install`, `bundle install`, `cargo update`, `dotnet restore`, no auto-patch. Recommending them in the report is fine.
- **No downloads of tools.** Use `npx --no-install …` so a missing tool is reported as missing, not fetched.
- **Time limit.** Run each command with a 5-minute limit (for example `timeout 300 <command>`). On timeout, record the check as skipped with reason `timed out after 5 min`.
- **Exit codes are data.** Audit tools exit non-zero when they find vulnerabilities; that is a result, not a failure.
- Capture stdout, stderr and exit code of every command; keep only what the report needs.

### Step 1 — Pre-check (lockfile, dependency audit, outdated)

#### 1a. Lockfile presence

| Language family | Expected lockfiles |
|---|---|
| JS/TS | `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`, `bun.lockb`, `bun.lock` |
| Python | `poetry.lock`, `uv.lock`, `Pipfile.lock`, `requirements.txt` (weak — not a true lock) |
| Rust | `Cargo.lock` |
| Go | `go.sum` |
| Ruby | `Gemfile.lock` |
| PHP | `composer.lock` |
| .NET | `packages.lock.json` (NuGet) |
| Dart | `pubspec.lock` |

No lockfile → finding (Category A, high): builds are not reproducible and the agent cannot reason about exact dependency versions. Fix: the package manager's lock command.

#### 1b. Dependency audit

| Language family | Audit command | Notes |
|---|---|---|
| JS/TS | `npm audit --json` (npm) · `pnpm audit --json` (pnpm) · `yarn npm audit --json` (Yarn 2+) or `yarn audit --json` (Yarn 1) | Pick by lockfile. Needs a lockfile. |
| Python | `pip-audit --format json` (add `-r requirements.txt` when that file exists) | Skip if pip-audit is not installed. |
| Rust | `cargo audit --json` | Skip if cargo-audit is not installed. |
| Go | `govulncheck -json ./...` | Skip if govulncheck is not installed. |
| Ruby | `bundle audit check --update` | Human-readable output; parse line by line. Skip if bundler-audit is not installed. |
| PHP | `composer audit --format json` | Requires Composer 2.4+. |
| .NET | `dotnet list package --vulnerable --include-transitive` | Needs restored packages; if it reports that a restore is required, skip (do not restore). |
| Java, Dart | (skip) | No built-in audit tool; note the skip and recommend an external tool (OWASP Dependency-Check, `dart pub outdated` + advisories). |

Severity tiers: CRITICAL (CVSS ≥ 9.0) and HIGH (7.0–8.9) are listed in detail; MODERATE (4.0–6.9) and LOW (< 4.0) are counted with one line each. Use the tool's own severity label when it has one; otherwise default to MODERATE unless the advisory names CRITICAL or HIGH. Report direct vs transitive when the tool distinguishes them.

A skipped or failed audit goes into `checks_skipped` and WARNINGS (`Dependency audit skipped: <reason>.`). It never counts as "no vulnerabilities".

#### 1c. Outdated dependencies

| Language family | Command |
|---|---|
| JS/TS | `npm outdated --json` (or `pnpm outdated --format json` / `yarn outdated --json`) |
| Python | `pip list --outdated --format json` — reflects the active environment; say so in the report |
| Rust | `cargo outdated --root-deps-only` (if installed) |
| Ruby | `bundle outdated --only-explicit` |

Informational: report packages with major version gaps, and list direct dependencies 2+ majors behind. Skip quietly (with a Run Notes entry) for other families.

Echo after the pre-check:

```
Pre-check: <lockfile status>. Audit: <C> CRITICAL, <H> HIGH, <M> MODERATE, <L> LOW (<tool | skipped: reason>).
Outdated: <N> packages with major version gaps.
```

### Step 2 — In-check (test runner, CI/CD, configuration)

Read-only analysis of the test infrastructure, CI/CD pipeline and configuration completeness.

#### 2a. Test runner detection and enumeration

| Language family | Detection sources | Runner → list/collect command (never run tests) |
|---|---|---|
| JS/TS | `package.json` scripts/devDeps, `vitest.config.*`, `jest.config.*`, `playwright.config.*`, `cypress.config.*` | Vitest → `npx --no-install vitest list` · Jest → `npx --no-install jest --listTests` · Playwright → `npx --no-install playwright test --list` · Cypress, Mocha → detect only, `Enumeration: not attempted` |
| Python | `pyproject.toml [tool.pytest*]`, `setup.cfg [tool:pytest]`, `tox.ini`, `pytest.ini` | pytest → `python -m pytest --collect-only -q` · unittest → detect only |
| Rust | `Cargo.toml` | `cargo test --no-run` |
| Go | `go.mod` | `go test -list '.*' ./...` |
| Ruby | `Gemfile` deps, `.rspec`, `Rakefile` | RSpec → `bundle exec rspec --dry-run` · Minitest → detect only |
| PHP | `phpunit.xml*`, `composer.json` deps | PHPUnit → `vendor/bin/phpunit --list-tests` · Pest → `vendor/bin/pest --list-tests` |
| .NET | `*.csproj` test SDK / xUnit / NUnit / MSTest references | `dotnet test --list-tests` |

Outcomes:

- **Runner detected, tests enumerated** → report the count and the runner.
- **Runner detected, enumeration failed** → finding with the first lines of the error. If the cause is missing dependencies (`node_modules` absent, module not found), say so and recommend the install command; don't install.
- **No runner detected** → significant finding (Category A): the agent cannot verify its own changes.

#### 2b. CI/CD configuration

```bash
find . -maxdepth 2 \( -name ".github" -o -name ".gitlab-ci.yml" -o -name "azure-pipelines*.yml" -o -name "Jenkinsfile" -o -name ".circleci" -o -name "cloudbuild.yaml" -o -name "bitbucket-pipelines.yml" -o -name ".travis.yml" \) 2>/dev/null
```

For `.github`, look at `.github/workflows/*.yml`. If configuration is found, read it and evaluate stage coverage: lint, test (does it match the detected runner?), build, type check, security scan (npm audit, Snyk, CodeQL, Dependabot, …). Summarize:

```
CI/CD: <provider> detected. Stages: lint <✓/✗>, test <✓/✗>, build <✓/✗>, type-check <✓/✗>, security <✓/✗>.
```

No CI configuration → Category B item (handled by `/10m-infra-research` and a roadmap slice), not an urgent finding.

#### 2c. Missing configuration files

| File | Purpose | Severity if missing |
|---|---|---|
| `.gitignore` | Tracked file exclusions | high |
| `tsconfig.json` with `strict: true` (TS) | Type strictness | high (TS project without strict) |
| `.prettierrc*` / `biome.json` (JS/TS) | Code formatting | medium (no formatter configured) |
| `.eslintrc*` / `eslint.config.*` (JS/TS) | Linting | medium |
| Formatter/linter for other families (`ruff`/`black`, `rustfmt`/`clippy` config, `.rubocop.yml`, `phpstan.neon`, `.editorconfig` + analyzers in .NET) | Consistent style | medium |
| `.editorconfig` | Consistent formatting across editors | low |
| `.env.example` / `.env.template` | Environment variable documentation (only when the code reads env vars) | low |
| `CLAUDE.md` / `AGENTS.md` | Agent instruction files | Category B (`/10x-agents-md`) |

Echo after the in-check:

```
In-check: test runner <name | not detected> (<N tests | enumeration failed | not attempted>), CI <provider | not detected>,
<N> configuration gaps (<H> high, <M> medium, <L> low).
```

### Step 3 — Post-check (assessment and recommendations)

#### 3a. Cross-reference with the stack assessment

If a stack assessment was loaded:

- A quality-gate failure (e.g. typed: fail) plus a matching health finding (no type check in CI) → mark **Reinforced**: the compensation is doubly important.
- Compensation entries recommended by the assessment → check whether `CLAUDE.md` / `AGENTS.md` exist and contain them. A verdict of `ready-with-compensation` with the entries missing → Category A gap.
- A health finding that removes a gap (e.g. conventions documented in an instruction file) → mark **Mitigated**.

Don't repeat the gate analysis; reference it.

#### 3b. Overall health status

- **healthy** — no CRITICAL/HIGH audit findings, the dependency audit actually ran, a test runner is detected and its tests could be enumerated, no high-severity Category A configuration gaps.
- **needs-attention** — some Category A findings, all addressable; also the best possible verdict when the dependency audit or test enumeration was skipped.
- **critical-issues** — CRITICAL audit findings, no test runner, or several high-severity Category A gaps compounding.

Category B findings never affect the verdict. The verdict is informational: even `critical-issues` means "invest in Category A fixes before expecting smooth agent collaboration", not "stop".

#### 3c. Prioritized fix list

**Category A — Fix before agent work**, in this order (within a rank, findings in the PRD's scope of change first):

1. Critical security vulnerabilities
2. No test runner / tests cannot be enumerated
3. Missing lockfile
4. High audit findings
5. Missing type strictness (TS without strict, Python without mypy/pyright)
6. Missing formatter/linter
7. Outdated dependencies with major gaps
8. Missing `.editorconfig` / `.env.example`

**Category B — Handled by later workflow steps** (acknowledge, don't alarm):

- No CI pipeline, missing deployment configuration → `/10m-infra-research`, then a roadmap slice.
- Missing `AGENTS.md` / `CLAUDE.md` → `/10x-agents-md`. Don't recommend writing a stub now.

Every entry states what is wrong, why it matters for agent workflows, the concrete fix (command or action), and an effort estimate: quick (< 5 min), moderate (15–30 min), significant (> 1 hour).

#### 3.5. Side-effect check

Some list/collect commands compile or cache (`cargo test --no-run`, `dotnet test --list-tests`, pytest caches). Ignored files don't matter. If cwd is a git repository, take **AFTER** = `git status --porcelain --untracked-files=all` and compare with BEFORE:

- **Tracked file newly modified or deleted** (in AFTER, not in BEFORE, status other than `??`): a check changed project files. Don't restore anything. Print the paths and `blocked: health checks modified tracked files (<paths>); inspect and restore them, then re-run.` then `RESULT: blocked check-side-effects` and STOP. Nothing is written.
- **New untracked paths** (`??` in AFTER, not in BEFORE, outside `context/foundation/`): they were created by this run's checks moments ago. Delete exactly those paths, queue the warning `Checks created untracked files (<paths>); removed. Consider adding them to .gitignore.`, and add a Category A configuration finding (medium) to extend `.gitignore` for the build/cache output.

This keeps the run from leaving build output for an orchestrator to commit.

### Step 4 — Choose the version and archive (on collision)

`test -f context/foundation/health-check.md`.

- **Absent** → `version: 1`. Create `context/foundation/` if needed.
- **Present** → follow the foundation archive convention:
  1. Read the old frontmatter `version` (missing → treat as 1).
  2. `ARCHIVED="context/foundation/archive/$(date +%Y-%m-%d)-health-check.md"`. If that path exists, append `-2`, `-3`, … before `.md` until it is free. Never overwrite an archived file.
  3. Create `context/foundation/archive/` if needed and move the old file: `git mv` when it is tracked, otherwise `mv`. Confirm the old content is at `$ARCHIVED`; if not, print a diagnostic, then `RESULT: error archive-failed` and STOP.
  4. New `version` = old + 1. Queue the warning `Existing health-check.md (version <old>) archived to <ARCHIVED>; new report written as version <new>.`

### Step 5 — Write health-check.md

Build the report per `references/health-check-schema.md`, including `## Run Notes` with every entry of WARNINGS (or `None.`). Write it to `context/foundation/health-check.md`. If the write fails, print a diagnostic, then `RESULT: error write-failed` and STOP.

This skill does not commit. The written (and archived) files are left in the working tree for the orchestrator to commit.

Print the summary, then the result lines:

```
═══════════════════════════════════════════════════════════
  HEALTH CHECK COMPLETE
═══════════════════════════════════════════════════════════

  Project:        <project name>
  Health:         <healthy | needs-attention | critical-issues>
  Audit findings: <C> CRITICAL, <H> HIGH  (<tool | skipped>)
  Test runner:    <name (N tests) | not detected>
  CI/CD:          <provider | not detected>
  Fixes:          <N> recommended (<Q> quick, <M> moderate, <S> significant)
  Skipped checks: <list | none>

  ► Report:       context/foundation/health-check.md (version <V>)
  Warnings:
    - <warning 1>
═══════════════════════════════════════════════════════════

RESULT: written context/foundation/health-check.md (health: <status>, critical: <C>, high: <H>, test-runner: <yes|no>, fixes: <N>, skipped-checks: <S>, warnings: <W>)
NEXT: /10a-roadmap
```

Omit the `Warnings` block when WARNINGS is empty. Do not invoke `/10a-roadmap`; the `NEXT:` line only suggests it.

## Output

`context/foundation/health-check.md`, plus `context/foundation/archive/<date>-health-check.md` when a previous report existed.

## References

- `references/health-check-schema.md` — the shape of `context/foundation/health-check.md`.

## Critical guardrails

1. **Never prompt, never chain.** The skill never asks for input. The next step is reported on the `NEXT:` line, not invoked.
2. **Cwd is a precondition.** No assessment from conversation context alone.
3. **Read-only toward the project.** No fixes, no installs, no restores, no tool downloads, no test runs. Files the checks create are removed; tracked files the checks change stop the run.
4. **Warn and continue.** No finding halts the skill. CRITICAL vulnerabilities, missing test runners and absent CI are findings with recommendations. Blocks are only for unsafe states (dirty report, modified tracked files).
5. **Skipped is not clean.** A check that could not run is recorded in `checks_skipped`, the warnings and the result line, and caps the verdict as described in Step 3b. Never fill a skipped check with assumed results.
6. **Prioritize by agent impact.** A missing test runner outranks a LOW advisory, because the agent cannot verify its own changes without tests.
7. **Concrete fixes, not generic advice.** "Add tests" is not a fix; "Run `npm init vitest@latest`, then add a `test` script to package.json" is.
8. **Cross-reference the stack assessment when available.** Link, don't duplicate.
9. **Collisions preserve history.** An existing report is archived before replacement; an archived file is never overwritten.
10. **Plain language in the report.** No step numbers or internal field names in prose; say "dependency audit", "test infrastructure", "overall health".
