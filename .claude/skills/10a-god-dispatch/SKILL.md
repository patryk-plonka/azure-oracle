---
name: 10a-god-dispatch
description: >
  Sequential dispatcher for the autonomous 10a workflow. Asks /10a-god-status for the
  single next action, runs it if it is an autonomous /10a-* skill, commits what that step
  produced, logs the outcome, and repeats until the work waits for a human, a step blocks
  or errors, the roadmap is complete, or a safety limit is hit. One task at a time — never
  parallel. Non-interactive; ends with a machine-readable result line. Use when the user
  says "run the workflow", "dispatch", "continue autonomously", "do the next steps".
---

# /10a-god-dispatch — Sequential Workflow Dispatcher (autonomous)

Drives the 10a workflow forward, **one task at a time**, in the order the flow defines:

```
loop:
  status  = /10a-god-status            (read-only assessment → RESULT + NEXT + BLOCKS)
  if NEXT is not a runnable /10a-* command → stop (human, complete, …)
  human gate: if any human decision/work blocks NEXT → stop, dispatch nothing
  run NEXT                              (exactly one skill, inline, to completion)
  commit what the step produced         (when the step itself didn't)
  log the step                          (context/dispatch-log.md)
  check stop conditions → stop or loop
```

The flow itself — which step comes next, who owns it — is **not** decided here. It comes from `/10a-god-status` and its `../10a-god-status/references/flow-map.md`. The dispatcher only executes, commits, logs, and guards.

This skill **never asks anything and never waits for input.**

## Hard rules

1. **Sequential only.** Exactly one task runs at a time. Never start a second skill before the current one has printed its `RESULT:` line. Never fan out work to parallel agents. (Skills that internally use read-only research sub-agents may keep doing so — that is inside the one running task.)
2. **Only autonomous skills.** Run only these commands, with the arguments `/10a-god-status` gave:
   `/10a-init`, `/10a-prd`, `/10a-health-check`, `/10a-bootstrapper`, `/10a-roadmap`, `/10a-new`, `/10a-plan`, `/10a-plan-review`, `/10a-implement`, `/10a-impl-review`, `/10a-archive`.
   Never run `/10m-*` (interactive) or `/10x-*` skills, never run `/10a-god-dispatch` recursively, and never run a command that is not on this list — stop with `blocked unexpected-next` instead.
3. **Never push, merge, rebase, reset, stash, or delete branches.** Commits only, on the working branch (see Pre-flight).
4. **Never touch work you didn't produce.** Paths that were dirty before a step are never staged by the dispatcher.
5. **Don't second-guess the flow.** If `NEXT` looks wrong, stop and report it. Don't pick a different step yourself.
6. **Never dispatch past a human.** If a human decision or human work blocks the next task according to the flow, nothing runs. That includes 👤 items from `/10a-god-status`, a step that previously stopped `blocked`, and uncommitted human edits in the files the task would touch. The dispatcher never routes around a blocker by picking other work; only `/10a-god-status`'s strict priority decides, and it never skips past a blocked higher-priority task.

## Arguments

- *(none)* — dispatch until a stop condition (default `--max-steps 8`).
- `--once` — run exactly one task, then stop.
- `--max-steps <N>` — cap on tasks run in this invocation (1–25).
- `--strict` — additionally stop after any step whose `RESULT:` reports `warnings` > 0 or `low-confidence` > 0, so a human can look before the flow continues.

## Result line

The last lines of output are always:

```
RESULT: dispatched (steps: <N>, stopped: <reason>, last: <command> -> <its RESULT code>, commits: <K>)
NEXT: <final /10a-god-status NEXT line, verbatim>
```

Stop reasons: `waiting-for-human`, `complete`, `step-blocked`, `step-error`, `max-steps`, `no-progress`, `context-budget`, `strict-review`, `unexpected-next`, `preflight` (with a short code, e.g. `preflight staged-changes`).

## Pre-flight (once per invocation)

1. **Context exists?** If `context/` is missing, that's fine: `/10a-god-status` will return `NEXT: /10a-init`.
2. **Git.** If the directory is not a git repository, continue but skip every commit step and queue the warning `Not a git repository — no dispatcher commits.`
3. **Pre-staged changes.** If `git diff --cached --name-only` is non-empty, stop: `RESULT: dispatched (steps: 0, stopped: preflight staged-changes, …)`. Staged work from someone else would be bundled into the next commit.
4. **Working branch.** If the current branch is the repository's default branch (`main`, `master`, or `origin/HEAD`'s target) or HEAD is detached, create and switch to `10a/auto-<YYYYMMDD>` from the current HEAD (if that name exists, append `-2`, `-3`, …). Use `git switch -c`, which carries uncommitted files along unchanged. Otherwise stay on the current branch. Print which branch is used.
5. **Dispatch log.** Ensure `context/dispatch-log.md` exists (create with `# Dispatch log` heading if `context/` exists). Append a session header: `## Session <YYYY-MM-DD HH:MM> — branch <branch>, max-steps <N>`.

## The loop

Repeat until a stop condition fires:

### 1. Assess

Run `/10a-god-status` (no `--save`). Capture its final `RESULT:`, `NEXT:` and `BLOCKS:` lines and its "WAITING FOR HUMAN" list.

- `NEXT: none — roadmap complete` → stop `complete`.
- `NEXT: none — waiting for human: …` → stop `waiting-for-human`.
- `NEXT:` is a command not on the hard-rule list → stop `unexpected-next`.
- Otherwise → the task is that command; continue to the human gate.

### 2. Human gate — never dispatch past a human

Before running anything, check that no human decision or human work blocks this task. Stop `waiting-for-human` (naming the blocker) if **any** of these holds:

1. **Scope check.** A scope in `BLOCKS:` covers the task: `all`; `foundation` when the task is a foundation step, `/10a-roadmap`, or any change action; `change:<id>` when the task's change-id is `<id>`; `next-change` when the task would start a change that has no folder yet. (`/10a-god-status` should never produce such a `NEXT`. If it does, treat it as a status bug: stop anyway, don't dispatch.)
2. **Missing gate data.** The `BLOCKS:` line is missing or unparsable, or `RESULT:` reports `human-blockers` > 0 while `BLOCKS:` says `none`. Without gate data, fail closed.
3. **Earlier blocked run.** The task's change has an `implementation-log.md` whose last `Result:` is `blocked …`, or the task repeats a command that ended `blocked` earlier in this invocation or the last dispatch session (`context/dispatch-log.md`), and nothing has changed since: no new commit touching that change and no edit to the files the blocker names.
4. **Human edits in progress.** The working tree has uncommitted changes the dispatcher did not make in the task's area: the task's change folder `context/changes/<id>/`, or the foundation artifact the task writes (`prd.md` for `/10a-prd`, `roadmap.md` for `/10a-roadmap`, `health-check.md` for `/10a-health-check`, `tech-stack.md` / project root manifests for `/10a-bootstrapper`). The dispatcher commits everything it produces at each successful step, so dirty files there mean a person or a blocked step is still working.
5. **Upstream human step unfinished.** The task depends on an interactive step that isn't done: `/10a-prd` while `shape-notes.md` is not finalized (`current_phase` < 8) and no PRD exists; `/10a-bootstrapper` without `tech-stack.md`; `/10a-roadmap` while a 👤 foundation step (tech stack, stack assessment) is unfinished.

Gate checks only ever stop the loop; they never pick a different task. ⏸ human-review items (low-confidence decisions, pending manual checks, open follow-ups, optional frame / research / infra research) do not stop the gate, except with `--strict` (see step 9).

### 3. No-progress guard

Compare the task with the previous iteration's task and the repo state:

- Same command as the previous step **and** the previous step's `RESULT:` was `skipped …`, or no file changed and no commit was made since → stop `no-progress`.
- The same command has already run 3 times in this invocation → stop `no-progress`.

### 4. Snapshot

Record `git status --porcelain` as **before-set** (dirty paths before the step) and `git rev-parse HEAD` as **before-head**.

### 5. Run the task

Invoke the skill (via the host's skill mechanism, e.g. the Skill tool with the command and its arguments) and let it run **to completion inline**, following that skill's own instructions. Do not interleave other work. Capture its final `RESULT:` and `NEXT:` lines.

If the skill ends without a `RESULT:` line, treat it as `RESULT: error no-result` from that skill.

**A dispatched skill's `STOP` ends that skill, not the dispatch.** Instructions such as "STOP", "Do not invoke the next skill" or "do not commit" inside the dispatched skill apply only to that skill's own procedure. When it reaches its `RESULT:` / `NEXT:` lines, return here and continue with step 6. Its `NEXT:` line is informational only; the next task always comes from a fresh `/10a-god-status` assessment.

### 6. Classify the step outcome

From the step's `RESULT:` code:

| Step RESULT | Meaning | Dispatcher action |
|---|---|---|
| `initialized`, `written`, `created`, `planned`, `reviewed`, `bootstrapped`, `implemented`, `archived` | success | commit (step 7), log, continue |
| `partial` | success, more work remains | commit, log, continue (god-status will point to the next phase) |
| `skipped` | nothing to do | log, continue (the no-progress guard catches repeats) |
| `blocked` | the skill stopped deliberately | **don't commit**: leave the working tree exactly as the skill left it. Log, stop `step-blocked` |
| `error` | the skill could not run | don't commit, log, stop `step-error` |

### 7. Commit what the step produced (success only)

Many skills deliberately leave their output for the orchestrator to commit (`/10a-prd`, `/10a-roadmap`, `/10a-health-check`, `/10a-bootstrapper`, `/10a-new`, `/10a-plan`, `/10a-plan-review`; `/10a-init` too). Others commit themselves (`/10a-implement`, `/10a-impl-review`, `/10a-archive`). Commit only what is left over:

1. **Produced set** = paths in `git status --porcelain` now that are **not** in before-set. A path dirty in before-set and still dirty is not the dispatcher's to stage, even if the step touched it; queue the warning `<path> was already dirty before <command>; left unstaged.`
2. Add `context/dispatch-log.md` to the produced set (the log line from step 8 is written first).
3. Produced set empty → no commit.
4. Stage by explicit path (`git add -- <path>` per path; never `-A` / `.`), then commit via heredoc, never `--no-verify` / `--amend`:

   ```bash
   git commit -m "$(cat <<'EOF'
   chore(10a): <command without slash>

   <the step's RESULT line>
   Dispatched by /10a-god-dispatch.
   EOF
   )"
   ```

   Use `chore(<change-id>): …` when the command has a change-id argument. For `/10a-bootstrapper`, use `chore(10a): bootstrap <starter_id>`.
5. If a pre-commit hook fails: don't bypass it and don't edit code to satisfy it. Unstage (`git restore --staged -- <paths>`), log the hook output, and stop `step-blocked` with reason `dispatcher-commit-hook-failed`. A human decides.

Never commit after a `blocked` / `error` step. Those skills leave work uncommitted on purpose so a human can inspect it.

### 8. Log the step

Append to `context/dispatch-log.md` (before the commit in step 7, so the commit includes it):

```markdown
- <HH:MM> `<command>` → `<step RESULT line>`
  - status before: `<god-status RESULT line>`
  - commit: <short sha + subject | "by the skill: <sha>" | none>
  - warnings: <dispatcher warnings, or —>
```

When the step made its own commits, record them as `by the skill: <before-head>..<HEAD>` (use `git log --oneline before-head..HEAD`).

### 9. Stop conditions after the step

Stop when any of these holds; otherwise loop to step 1:

- the step was `blocked` / `error` (stop reason as in step 6);
- steps run in this invocation = `--max-steps` → `max-steps`;
- `--once` → `max-steps`;
- `--strict` and the step `RESULT:` shows `warnings: <n>` with n > 0 or `low-confidence: <n>` with n > 0 → `strict-review`;
- **context budget**: the session context is getting heavy (many long skill runs, large files loaded, responses degrading) → `context-budget`. Stop at this clean boundary; the next invocation resumes from disk because all state lives in files.

## Finish

1. Run `/10a-god-status` one last time (read-only) to get the final state, unless the last assessment in the loop is still current (the loop stopped at step 1 or 2).
2. If `context/dispatch-log.md` changed since the last commit (and git is available, and the log was not dirty at pre-flight), commit it alone: `chore(10a): dispatch log`.
3. Print the summary:

```
═══════════════════════════════════════════════════════════
  DISPATCH COMPLETE — <stop reason>
  Branch: <branch> · Steps: <N> · Commits: <K>
═══════════════════════════════════════════════════════════

  1. /10a-plan deck-review          → planned (complexity MEDIUM, 4 phases)   commit a1b2c3d
  2. /10a-plan-review deck-review   → reviewed (REVISE -> SOUND, fixed 2)     commit d4e5f6a
  3. /10a-implement deck-review     → partial (phases 2/4)                    by the skill: 7a8b9c0..1d2e3f4
  4. /10a-implement deck-review phase 3 → blocked verification-failed         —

  Stopped because: <plain-language reason, with the file to look at>

  Waiting for human 👤:
    - <from the final god-status>

  Human review ⏸ (non-blocking):
    - <from the final god-status>

  Warnings:
    - <dispatcher warnings>
═══════════════════════════════════════════════════════════

RESULT: dispatched (steps: 4, stopped: step-blocked, last: /10a-implement deck-review phase 3 -> blocked, commits: 3)
NEXT: <final god-status NEXT line>
```

STOP.

## Guidelines

- **One source of truth for "what next".** Always re-assess with `/10a-god-status` before each step instead of chaining the previous skill's `NEXT:` line. The two normally agree; when they don't, god-status wins, because it reads the whole repo.
- **Fail closed.** Anything unexpected stops the loop and gets reported: an unknown NEXT, a missing RESULT, a repeated step, a hook failure, staged work you didn't make.
- **Every step leaves a clean boundary.** After a successful step, everything it produced is committed, so the next skill's pre-flight checks (for example `/10a-archive`'s clean-folder rule) pass and any invocation can resume from disk.
- **Humans stay in charge of the risky parts.** Interactive steps (`/10m-*`, `/10x-*`), blocked steps, pushes and merges always go back to a person.
- **A human blocker stops everything after it.** When the human gate stops the loop, the summary names the blocker, what it blocks, and the file or skill the person should use. The next dispatch run continues on its own once the blocker is resolved.
