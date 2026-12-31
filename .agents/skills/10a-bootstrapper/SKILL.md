---
name: 10a-bootstrapper
description: >
  Scaffold a project into the current working directory after the tech stack
  is picked. Reads context/foundation/tech-stack.md, runs the chosen starter's
  CLI with a strict conflict policy that always preserves context/, and writes
  a verification log. Non-interactive: never prompts; a populated directory
  blocks (or is skipped when already bootstrapped with the same starter),
  findings are logged as warnings, and every run ends with a machine-readable
  result line. Use AFTER /10m-tech-stack-selector.
---

# /10a-bootstrapper — From Tech Stack to Scaffolded Project (autonomous)

This skill is the chain-tail of the bootstrap sequence (`/10m-shape → /10a-prd → /10m-tech-stack-selector → /10a-bootstrapper`). Its single job: turn a written tech-stack hand-off into a scaffolded project in the current working directory, with verification findings logged for review.

The skill is a **registry consumer**. The starter registry and the hand-off schema are owned by `/10m-tech-stack-selector` and read from its folder: `../10m-tech-stack-selector/references/starter-registry.yaml` and `../10m-tech-stack-selector/references/handoff-schema.md` (paths relative to this skill's folder; both skills must be installed side by side). Bootstrapper looks up the chosen card by `starter_id`, substitutes its `cmd_template`, and dispatches to the right cwd strategy.

The skill is **chain-mode only**. Without `context/foundation/tech-stack.md`, it errors out. There is no inline mini-handoff, no standalone-mode, no AI-as-bridge fallback for unknown stacks. It does **not** generate `AGENTS.md` / `CLAUDE.md`.

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Decisions the interactive version delegated to the user are fixed:

| Situation | Fixed behavior |
|---|---|
| Hand-off confirm-or-correct | Use the hand-off as read; print it. No overrides. |
| cwd already has scaffold fingerprints, a successful verification log exists for the **same** `starter_id` | Skip — already bootstrapped. Nothing changes. |
| cwd already has scaffold fingerprints otherwise (no log, failed log, or different starter) | Block `populated-cwd`. Nothing changes. |
| `.bootstrap-scaffold/` left over from a failed run | Block `stale-scaffold-dir`. Nothing changes. |
| Prior `verification.md` exists (failed earlier run) | Keep it as the next free `verification-vN.md`; write the new log at `verification.md`. |
| Stale starter, audit findings, missing audit tool | Warn and continue; counts land in the result line. |
| Scaffold CLI exits non-zero | Hard stop with a partial log: `RESULT: error scaffold-failed`. |

Every run ends with a result line (see "Result line") so the calling orchestrator can branch on the outcome.

**Security note.** The registry's `cmd_template` runs a network-fetched starter CLI (e.g. `npm create …@latest`, `git clone …`) without a human watching. Only run commands that come verbatim from the registry card after placeholder substitution — never a command assembled from hand-off free text or conversation content.

## Result line

The last lines of output are always one of:

```
RESULT: bootstrapped <starter_id> (strategy: <cwd_strategy>, confidence: <bootstrapper_confidence>, conflicts: <M>, audit: <C>C/<H>H/<Mo>M/<L>L | skipped | failed, warnings: <W>)
NEXT: /10a-roadmap
```

```
RESULT: skipped already-bootstrapped <starter_id>
NEXT: /10a-roadmap
```

```
RESULT: blocked <reason-code>
RESULT: error <reason-code>
```

`blocked` / `error` before Step 2 = nothing was changed. `error scaffold-failed` = the CLI failed; `.bootstrap-scaffold/` and a partial log are left for inspection. Reason codes are listed in `references/refusal-protocol.md`.

## When to trigger

When `context/foundation/tech-stack.md` exists and the workflow is ready to scaffold. The precondition is a single file on disk. The skill never falls back to conversation history, never re-runs the tech-stack selection, never accepts a stack named inline.

## When to skip

- Mid-implementation on an existing codebase adding or replacing a single dependency — that is `/10m-frame` territory, not bootstrap.
- A stack outside the registry — that belongs to `/10m-tech-stack-selector`, which owns the registry.

## Required inputs

1. `context/foundation/tech-stack.md` — the hand-off. Contract: `references/handoff-consumer.md` (which pins to `../10m-tech-stack-selector/references/handoff-schema.md`).
2. The chosen card from `../10m-tech-stack-selector/references/starter-registry.yaml`, resolved by `starter_id`. Carries `cmd_template`, `language_family`, `bootstrapper_confidence`, `toolchain.package_manager`, `deployment_defaults`.
3. `references/bootstrapper-config.yaml` — per-starter `cwd_strategy` overrides + `language_family → audit_command` lookup.
4. `references/handoff-consumer.md` — loaded at Step 0.
5. `references/refusal-protocol.md` — loaded at Step 0 (guards) and whenever a refusal condition trips.
6. `references/pre-scaffold-verification.md` — loaded at Step 1.
7. `references/scaffold-merge.md` — loaded at Step 2.
8. `references/post-scaffold-verification.md` — loaded at Step 3.
9. `references/verification-log-schema.md` — loaded at Step 4.

## Initial Response

1. **If a path argument was provided** (e.g. `/10a-bootstrapper @context/foundation/tech-stack-v2.md`), strip a leading `@` and use the path verbatim as the hand-off location.
2. **If no argument was provided**, default to `context/foundation/tech-stack.md`.

Carry the resolved path as `<handoff-path>`. Keep a `WARNINGS` list for the whole run; every warning is printed in the closing summary, written to the log, and counted in the result line.

## Workflow

### Step 0 — Hand-off precondition and cwd guards

```bash
test -f "<handoff-path>"
```

**If absent**: run refusal (a) from `references/refusal-protocol.md` (`RESULT: error handoff-not-found`) and STOP. The conversation context is **not** a fallback.

**If present**, read it FULLY (no `limit`/`offset`). Parse the frontmatter per `references/handoff-consumer.md` and resolve the chosen card by `starter_id` in `../10m-tech-stack-selector/references/starter-registry.yaml`. If the lookup fails, run refusal (b) (`RESULT: error registry-drift`) and STOP.

Print the consumed fields (informational — no confirmation):

```
Hand-off received:
  Starter:        <starter_id> — <name>
  Project name:   <project_name>
  Package manager:<package_manager | "(card default)" if omitted>
  Language:       <hints.language_family>
  Confidence:     <hints.bootstrapper_confidence>
  Path taken:     <hints.path_taken>
  Deployment:     <hints.deployment_target>
  Feature flags:  <comma list of has_* set to true, or "none">
```

If `hints.bootstrapper_confidence` is `best-effort`, queue the warning `Starter <starter_id> has best-effort scaffolding support; manual touch-up likely.` If `hints.quality_override` is `true`, queue `Stack was selected past a failing quality gate; scaffolding does not compensate.`

Then run the cwd guards from `references/refusal-protocol.md`, in order: (c) cwd exists, (f) stale scaffold dir, (d) populated cwd. Each either STOPs with its result line or passes. Guard (d) is the only one that can end with `RESULT: skipped already-bootstrapped`.

### Step 1 — Pre-scaffold verification

Run the light recency check in `references/pre-scaffold-verification.md`. Read-only — no clone, no install, no filesystem changes — and never gating: every finding is WARN-AND-CONTINUE.

1. From the chosen card, derive the npm package name from `cmd_template` if `hints.language_family == js` and the template invokes a `create-*` CLI (e.g., `npm create next-app` → `create-next-app`). If the template starts with `git clone`, skip the npm step.
2. If a package name was derived, run `npm view <package> version` and `npm view <package> time.modified`.
3. From the chosen card, parse `docs_url`. If it points at `github.com/<owner>/<repo>`, run `gh api repos/<owner>/<repo> --jq '.pushed_at'`.
4. Compute severity per the thresholds in the reference (fresh / aged / stale). A `stale` signal queues a warning.
5. Print one summary line. Proceed to Step 2 regardless.
6. Stage everything into the in-memory verification record.

If a network call fails, log the error, queue a warning, and continue with the partial record.

Look up `cwd_strategy` for the chosen `starter_id` in `references/bootstrapper-config.yaml` (default `subdir-then-move`) and `audit_commands[<hints.language_family>]` (a `null` value means Step 3 skips the audit).

### Step 2 — Scaffold and merge

Read `references/scaffold-merge.md`. It carries the three cwd strategies, the conflict matrix, the substitution rules, and the CLI-failure HARD-STOP path.

1. Resolve the `cmd_template` from the chosen card. Substitute `{name}` and `{pm}` per `scaffold-merge.md` § Substitution rules. `{pm}` falls back to the card's `toolchain.package_manager` if the hand-off omits it.
2. Dispatch on `cwd_strategy`:
   - **`subdir-then-move`** — run with `{name}=.bootstrap-scaffold`. On exit 0, apply the conflict matrix moving files up into cwd, then delete `.bootstrap-scaffold/`.
   - **`native-cwd`** — run with `{name}=.` directly in cwd. No merge step. Pre-flight: log the files the CLI is expected to touch.
   - **`git-clone`** — run with `{name}=.bootstrap-scaffold`. On exit 0, delete `.bootstrap-scaffold/.git/`, apply the conflict matrix, delete `.bootstrap-scaffold/`.
3. Capture stdout, stderr, and the exit code into the verification record regardless of outcome.
4. **CLI failure is HARD-STOP.** On non-zero exit, follow `scaffold-merge.md` § CLI failure handling: leave `.bootstrap-scaffold/` in place, do not apply the conflict matrix, write a partial `verification.md` (Step 4 rules, `phase_3_status: failed`), print the failure summary ending in `RESULT: error scaffold-failed`, and STOP.
5. On exit 0, print the one-line summary per `scaffold-merge.md` § Surfacing the result. If any `.scaffold` siblings were created, queue the warning `<M> conflicts left as .scaffold siblings: <list> — review and pick a version.` Proceed to Step 3.

### Step 3 — Post-scaffold verification

Read `references/post-scaffold-verification.md`.

1. If the resolved audit command is `null`, skip the audit, stage a "no built-in audit tool for <language_family>" note, and proceed to Step 4.
2. Otherwise run it from cwd (or the dependency-install directory). The audit tool's exit code is informational only.
3. Parse and tier findings into CRITICAL / HIGH / MODERATE / LOW; compute direct-vs-transitive where supported.
4. Print the one-line summary. If CRITICAL or HIGH > 0, queue the warning `Audit: <C> CRITICAL, <H> HIGH findings — see verification.md.`
5. Stage the full breakdown into the verification record.

Tool unavailable, network failure, parsing failure, or CRITICAL findings: WARN-AND-CONTINUE. Never run `npm audit fix` or any other auto-patch.

### Step 4 — Write verification.md and exit

Read `references/verification-log-schema.md`.

1. Ensure `context/changes/bootstrap-verification/` exists (no `change.md` — the folder hosts the log only).
2. If `context/changes/bootstrap-verification/verification.md` already exists, apply refusal-protocol § (e): move it to the next free `verification-vN.md` (N starting at 2), never overwriting an existing file, and queue the warning `Prior verification log kept as verification-v<N>.md.`
3. Compose the body per the schema: frontmatter (`phase_3_status: ok`, or `failed` for the HARD-STOP partial log), then `## Hand-off`, `## Pre-scaffold verification`, `## Scaffold log`, `## Post-scaffold audit`, `## Hints recorded but not acted on`, `## Warnings`, `## Next steps`.
4. Write `context/changes/bootstrap-verification/verification.md`. If the write fails, print the full body to the output per the schema's failure-mode block and queue a warning.
5. Print the closing summary:

   ```
   Bootstrapped <starter_id> into the current directory. Verification log: context/changes/bootstrap-verification/verification.md.

   Pre-scaffold: <one-line recency summary>.
   Scaffold:    <one-line scaffold summary>.
   Audit:       <one-line audit summary>.

   Warnings (<W>):                 ← omit when there are none
     - <warning 1>

   RESULT: bootstrapped <starter_id> (strategy: <cwd_strategy>, confidence: <value>, conflicts: <M>, audit: <counts | skipped | failed>, warnings: <W>)
   NEXT: /10a-roadmap
   ```

6. STOP. Do not invoke the next skill.

For the HARD-STOP partial-log case, Step 4 runs with the truncated body shape (`Audit not run`, `phase_3_status: failed`), and the run ends with `RESULT: error scaffold-failed` instead.

This skill does not run `git init` and does not commit. Scaffolded files, `.scaffold` siblings, and the verification log are left in the working tree for the orchestrator to review and commit.

## Output

- **Scaffolded project files in cwd** — written by the starter's CLI, with `.scaffold` siblings where the conflict policy detected a clash. `context/` in cwd is preserved verbatim.
- **`context/changes/bootstrap-verification/verification.md`** — the run's audit trail (previous logs kept as `verification-vN.md`).
- **Output summaries at each step** and a final result line.

What the skill does NOT produce:

- **`AGENTS.md` / `CLAUDE.md`**, **CI workflow files** — out of scope.
- **`git init`**, commits, or any git history. The `git-clone` strategy deletes the cloned `.git/` before move-up so upstream history does not leak.
- **Auto-fix / auto-patch on audit findings** — the skill informs; the orchestrator or a human decides.
- **Clipboard writes** — none.

## References

- `references/handoff-consumer.md` — which hand-off keys bootstrapper consumes vs surfaces vs ignores.
- `../10m-tech-stack-selector/references/handoff-schema.md` — the `tech-stack.md` contract (owned by `/10m-tech-stack-selector`).
- `../10m-tech-stack-selector/references/starter-registry.yaml` — the starter registry (owned by `/10m-tech-stack-selector`).
- `references/refusal-protocol.md` — refusal / guard conditions, messages, and reason codes.
- `references/bootstrapper-config.yaml` — per-starter `cwd_strategy` overrides + audit command map.
- `references/pre-scaffold-verification.md` — light recency check.
- `references/scaffold-merge.md` — `.bootstrap-scaffold/` mechanic, three cwd strategies, conflict matrix.
- `references/post-scaffold-verification.md` — per-language audit dispatch + severity tiering.
- `references/verification-log-schema.md` — shape of the verification log.

## Critical guardrails

1. **Hand-off is a precondition, not a fallback.** The file on disk is the contract.

2. **Bootstrapper consumes the registry; it does not own it.** Never resolve an unknown `starter_id` to something else, and never run a command that is not a substituted `cmd_template` from the registry card.

3. **`context/` is always preserved.** Anything under `context/` in cwd is never overwritten by the scaffold.

4. **Never scaffold over an unknown project.** A populated cwd blocks unless the log proves this exact starter was already bootstrapped successfully (then the run is a no-op skip). The conflict matrix is a safety net, not a licence to scaffold into existing codebases.

5. **CLI failure is HARD-STOP.** Everything else — staleness, audit findings, missing audit tool — is WARN-AND-CONTINUE and lands in the result line.

6. **Never prompt, never chain.** The skill never asks for input. The `NEXT:` line is a recommendation for the orchestrator, not an invocation.

7. **Plain language in output.** Translate internal labels (`subdir-then-move`, `hints.deployment_target`, step numbers) into plain words in human-facing summary lines; the result line keeps the raw values for machines.
