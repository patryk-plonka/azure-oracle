# Health check schema

The shape of `context/foundation/health-check.md`. `/10a-health-check` writes one of these per run, at Step 5, after the pre-check, in-check and post-check have completed. The file is human-readable; `/10m-stack-assess`'s output (`stack-assessment.md`) is the companion artifact. Together they describe the project's agent-readiness before agent onboarding and roadmap work.

## File path

```
context/foundation/health-check.md
```

If `context/foundation/` does not exist, the skill creates it. If `health-check.md` already exists, the old file is moved to `context/foundation/archive/<YYYY-MM-DD>-health-check.md` (with `-2`, `-3`, … when that name is taken; an archived file is never overwritten) and the new report is written at the original path with `version` raised by one.

## Frontmatter

YAML frontmatter at the top of the file:

```yaml
---
project: <project name — from package.json name, Cargo.toml [package].name, directory name, etc.>
version: <N — 1 for the first report; previous version + 1 when a report is replaced>
checked_at: <ISO 8601 timestamp, e.g. 2026-05-08T14:23:11Z>
health_status: <healthy | needs-attention | critical-issues>
context_type: brownfield
language_family: <js | python | rust | go | ruby | php | dotnet | dart | java | multi>
stack_assessment_available: <true | false>
checks_run:
  - lockfile
  - dependency_audit
  - outdated_deps
  - test_runner
  - ci_cd
  - configuration
checks_skipped: [<check names that could not run, e.g. dependency_audit>]
audit_findings:
  critical: <N>
  high: <N>
  moderate: <N>
  low: <N>
test_runner_detected: <true | false>
ci_provider: <provider name or null>
recommended_fixes: <N>
warnings: <N>
---
```

`checks_run` lists the checks that produced a result. A check that was skipped (tool not installed, timeout, network failure) goes into `checks_skipped` instead, so a reader can tell "no findings" from "not checked".

`health_status` values:

- `healthy` — no CRITICAL/HIGH audit findings, test runner detected and its tests could be enumerated, no high-severity Category A configuration gaps. Category B items (missing CI, AGENTS.md, deployment config) do not affect this verdict.
- `needs-attention` — some Category A findings, all addressable. Typical: a few HIGH advisories, missing formatter, missing type strictness.
- `critical-issues` — CRITICAL audit findings, no test runner, or compounding high-severity Category A gaps.

A skipped dependency audit never counts as "no findings": with the audit skipped, the verdict can be at best `needs-attention`.

## Body sections

In this exact order:

### `## Dependency Health`

Findings from the pre-check. Three subsections:

#### `### Lockfile`

```
Status: <present (lockfile name) | missing>
Package manager: <npm | yarn | pnpm | bun | pip | poetry | uv | cargo | go | bundler | composer | dotnet | pub>
```

If missing, include the fix recommendation inline.

#### `### Security Audit`

```
Tool: <audit command used, or "skipped — <reason>">
Summary: <C> CRITICAL, <H> HIGH, <M> MODERATE, <L> LOW
Direct vs transitive: <breakdown if available, or "not distinguished by this tool">
```

If findings exist, list them grouped by severity:

```
#### CRITICAL findings

- **<package>** <version> — <advisory id>: <brief description>. Fix: update to <version>.

#### HIGH findings

- **<package>** <version> — <advisory id>: <brief description>. Fix: update to <version>.
```

MODERATE and LOW findings are listed without detail headers — count and one-line summary per finding.

If the audit was skipped (tool not installed or unsupported language):

```
Tool: skipped — <reason, e.g. "no built-in audit tool for <language_family>" or "pip-audit not installed">
Recommended external tool: <ecosystem-specific recommendation>
```

If the audit failed to run (network failure, timeout, error):

```
Tool: <command>
Status: failed to run
Reason: <captured error, first lines>
```

#### `### Outdated Dependencies`

```
Packages with major version gaps: <N>
```

If any, list the most impactful (direct dependencies with 2+ major versions behind):

```
- **<package>**: <current> → <latest> (<N> major versions behind)
```

If the check was skipped or failed, note it. For Python, note that `pip list --outdated` reflects the active environment, which may not be the project's.

### `## Test Suite`

Findings from the in-check test-runner step. Tests are **listed or collected, never run**.

```
Test runner: <runner name | not detected>
Tests found: <N tests | unable to enumerate | not applicable>
Enumeration: <collected | collection failed | not attempted>
```

If a test runner was detected, include details:

```
Configuration: <config file path>
Framework: <framework name and version if available>
Command used: <the list/collect command>
```

If collection failed, include the first lines of the error and the likely cause (for example "dependencies not installed — run `npm ci`").

If no test runner was detected:

```
⚠ No test runner detected. The agent cannot verify its own changes.
Recommended: <ecosystem-appropriate test runner recommendation with setup command>
```

### `## CI/CD`

Findings from the in-check CI step.

```
Provider: <GitHub Actions | GitLab CI | Azure Pipelines | Jenkins | CircleCI | Cloud Build | Bitbucket Pipelines | Travis CI | not detected>
Configuration: <file path | not found>
```

Stage coverage table:

```
| Stage      | Status | Notes                                      |
|------------|--------|--------------------------------------------|
| Lint       | ✓/✗    | <tool name or "not configured">             |
| Test       | ✓/✗    | <runner name or "not configured">           |
| Build      | ✓/✗    | <build command or "not configured">         |
| Type check | ✓/✗    | <tool name or "not configured">             |
| Security   | ✓/✗    | <tool name or "not configured">             |
```

If no CI detected:

```
ℹ No CI/CD configuration detected. This is handled by a later workflow step (infrastructure research and the roadmap).
For now, a local test runner is what matters for agent collaboration.
```

### `## Configuration`

Findings from the in-check configuration step. List missing or incomplete configuration grouped by severity:

```
### High severity

- **<file>** — <why it matters>. Fix: <action>.

### Medium severity

- **<file>** — <why it matters>. Fix: <action>.

### Low severity

- **<file>** — <why it matters>. Fix: <action>.
```

If all expected configuration is present:

```
All expected configuration files present. No gaps detected.
```

### `## Stack Assessment Cross-Reference`

Present only when `context/foundation/stack-assessment.md` was loaded.

```
Stack assessment: context/foundation/stack-assessment.md
Agent readiness (from stack assessment): <ready | ready-with-compensation | significant-friction>
```

For each quality-gate gap identified in the stack assessment, note whether health-check findings reinforce or mitigate it:

```
| Quality Gate Gap      | Health-Check Finding                              | Status       |
|-----------------------|---------------------------------------------------|--------------|
| typed: fail           | No type-check in CI, tsconfig strict: false        | Reinforced   |
| convention_based: fail| CLAUDE.md present with routing conventions         | Mitigated    |
```

If no stack assessment was available:

```
No stack-assessment.md found. Run /10m-stack-assess for quality-gate analysis.
```

### `## Recommended Fixes`

Two subsections:

#### `### Fix before agent work (Category A)`

Prioritized list of findings to address now. Each entry:

```
### <N>. <Finding title>

**Impact**: <why this matters for agent workflows>
**Severity**: <critical | high | medium | low>
**Effort**: <quick (< 5 min) | moderate (15–30 min) | significant (> 1 hour)>
**In change scope**: <yes | no | unknown — only when a brownfield PRD was loaded>
**Fix**:

<concrete command or action — copy-pasteable where possible>
```

Ordering: security vulnerabilities > test runner > lockfile > audit findings > type strictness > formatter/linter > outdated deps > convenience config. Within the same rank, findings in the PRD's scope of change come first.

#### `### Handled by later workflow steps (Category B)`

Findings that are real but belong to a later step of the workflow. Each entry names what is missing, why it matters, and which step covers it. No urgency framing.

```
### <finding title>

**Covered by**: <step, e.g. `/10m-infra-research` + roadmap | `/10x-agents-md`>
**What happens there**: <one sentence>
```

Typical Category B items: missing CI/CD pipeline and deployment configuration (`/10m-infra-research`, then a roadmap slice), missing AGENTS.md / CLAUDE.md (`/10x-agents-md`). If an instruction file exists but lacks the compensation entries the stack assessment recommended, that is a **Category A** gap, not B.

### `## Summary`

One-paragraph verdict synthesizing all findings:

```
Health status: <healthy | needs-attention | critical-issues>

<2-3 sentence summary: key strengths, key gaps, and the overall picture for agent-assisted development.>

Next step: <typically "address the Category A fixes, then continue with /10a-roadmap"; for a clean report, "your project is healthy — continue with /10a-roadmap">
```

### `## Run Notes`

Every warning from the run, one bullet each: skipped or failed checks with their reason, timeouts, values that had to be inferred (language family for a multi-language repo, which manifest was treated as the main one), files the checks created and that were removed, and the archived previous report. Write `None.` when the run had no warnings.

## What this schema does NOT specify

- **Machine-readable interchange format.** The report is markdown for human consumption. No JSON sidecar. Readers parse the frontmatter; the section headings above are stable enough for anything more.
- **Cross-run history.** One live file. Earlier reports live in `context/foundation/archive/`.
- **Auto-fix execution.** The schema documents what to fix and how. The skill never runs fixes.
