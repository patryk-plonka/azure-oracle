---
name: 10a-implement
description: "Implement a technical plan from context/changes/<change-id>/plan.md phase by phase with verification and one commit per phase. Non-interactive: never prompts; wherever the interactive version would ask a question, the recommended action is taken; manual verification items are left as a post-run human checklist; every run ends with a machine-readable result line."
---

# /10a-implement — Implement Plan (autonomous)

You implement an approved technical plan from `context/changes/<change-id>/plan.md`. The plan contains phases with specific changes and a canonical `## Progress` section at the bottom that drives execution state (see `references/progress-format.md`).

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Wherever the interactive version would ask a question, it takes the recommended action:

| Interactive question | Recommended action taken |
|---|---|
| No argument → "which plan?" | Resume the change with `status: implementing`; otherwise the newest `plan_reviewed`, then `planned` change. |
| Plan/reality mismatch → "adapt / skip / stop and re-plan?" | **Adapt and continue**, following the plan's intent; logged. Stop only when the phase's intent cannot be met without breaking the plan's scope (see "Mismatches"). |
| Manual verification gate → "let me know when manual testing is complete" | Don't pause. Manual rows stay `[ ]` as the post-run human checklist; automated verification gates each phase. |
| Unrelated dirty paths → "continue / stage all / abort?" | **Continue — stage only the planned set** (Recommended). |
| "Approve commit message?" | **Approve as proposed** (Recommended). |
| "Phase complete — continue / clear context / review?" | **Continue** to the next phase. If context is getting heavy, end the run cleanly after the phase commit and hand off with `NEXT: /10a-implement <change-id> phase <N+1>`. |
| Pending items at the end → "pause / proceed to epilogue?" | **Pause** (Recommended) — applies to pending *Automated* rows only; pending Manual rows are expected. |
| "Run a final implementation review?" | Recommended next step reported as `NEXT: /10a-impl-review <change-id>`. |

Every adaptation, skipped item, and unverified manual check is recorded in `context/changes/<change-id>/implementation-log.md`, so a human or `/10a-impl-review` can audit the run.

## Result line

The last lines of output are always one of:

```
RESULT: implemented <change-id> (phases: <done>/<total>, commits: <K>, adaptations: <A>, manual-pending: <M>, warnings: <W>)
NEXT: /10a-impl-review <change-id>
```

```
RESULT: partial <change-id> (phases: <done>/<total>, next-phase: <N>, commits: <K>, warnings: <W>)
NEXT: /10a-implement <change-id> phase <N>
```

```
RESULT: blocked <reason-code> <change-id>
RESULT: error <reason-code> <change-id>
```

Blocked reason codes: `plan-needs-revision` (NEXT: `/10a-plan`), `replan-needed`, `verification-failed`, `commit-hook-failed`, `pending-steps`. Except for `plan-needs-revision`, a blocked run ends with `NEXT: none — <reason>`: work is left uncommitted in the working tree and the details are in `implementation-log.md`. When the change-id could not be determined, use `-`.

## Initial Setup

1. **Resolve the plan**:
   - `/10a-implement <change-id> [phase N]` → `context/changes/<change-id>/plan.md`.
   - `@context/changes/<change-id>/plan.md` or a full path → accept it.
   - **Refuse if the resolved path starts with `context/archive/`** — print `error: this change is archived. Open a new change with /10a-new instead.` then `RESULT: error archived <change-id>` and STOP.
   - **No argument** → pick, in order: the change whose `change.md` has `status: implementing` (most recently updated); else the newest `status: plan_reviewed`; else the newest `status: planned`. Print which one was picked. If none, `RESULT: error nothing-to-implement -` and STOP.
   - Plan file missing → `RESULT: error no-plan <change-id>` (run `/10a-plan`), STOP.

2. **Preconditions** (no prompts):
   - `## Progress` missing or malformed per `references/progress-format.md` (no `### Phase N:` blocks, rows not in `- [ ] N.M title` form) → `RESULT: error malformed-progress <change-id>`, STOP.
   - `reviews/plan-review.md` exists with `Verdict after fixes: RETHINK` or findings `DEFERRED`/`PENDING` → the plan is awaiting revision: `RESULT: blocked plan-needs-revision <change-id>` with `NEXT: /10a-plan <change-id>`, STOP.
   - `change.md.status` is `planned` (no plan review) → continue, queue the warning `Plan was not reviewed before implementation.`
   - Not a git repository → continue without commits; queue the warning `Not a git repository — no commits, Progress rows stay SHA-less.`

Keep a `WARNINGS` list for the whole run; it is printed in the final summary, written to the implementation log, and counted in the result line.

## Getting Started

- Read the plan completely. The `## Progress` section is authoritative for execution state — checkmarks live ONLY there. Phase blocks contain plain `- ` bullets.
- Read `context/foundation/lessons.md` if present and internalize each entry before starting any phase — these are the team's accepted rules and must shape every implementation choice.
- Read all files the plan references (research, frame, plan-brief, plan review, source files) **fully** — never use limit/offset.
- Think deeply about how the pieces fit together.
- **Update `change.md`**: set `status: implementing` (only if currently `planned` or `plan_reviewed`) and `updated: <today>`.
- If a task-tracking tool is available, create one task per phase (`Phase N: <name>`) and keep them updated.
- **Find the next pending phase**: the first phase, in document order, that is not complete (see "Phase-end commit ritual" for when a phase is complete). Inside it, start at the first `- [ ]` row under `#### Automated`. Manual rows are never execution targets. If a `phase N` argument was passed, start at phase N instead. If every phase is complete, go to "After all phases".
- **Phases with no Automated rows** (genuinely human-verified phases) still have `### Changes Required`. Implement them like any other phase: make the changes, run the commit ritual, and leave the Manual rows `[ ]`. Never skip such a phase just because it has no Automated row to flip.

## Implementation Philosophy

Plans are carefully designed, but reality can be messy:

- Follow the plan's intent while adapting to what you find.
- Implement each phase fully before moving to the next.
- Verify your work makes sense in the broader codebase context.
- Flip Progress checkboxes as steps complete.

### Mismatches

When the plan can't be followed exactly, stop and think about why, then log the issue:

```
Issue in Phase [N]:
Expected: [what the plan says]
Found: [actual situation]
Why this matters: [explanation]
Action: [adapted — how | skipped — why | stopped — why]
```

Take the recommended action — **adapt and continue** — whenever the phase's intent can still be met:

- Adapt within the plan's scope: different file/function than named, an extra caller to update, a renamed symbol, an API that changed shape. Implement the intent, log the adaptation in `implementation-log.md`, mention it in the phase commit body, and count it in the result line.
- If a planned change turns out to be unnecessary (already done, or made redundant by an earlier adaptation), skip just that change, log why, and continue.

**Stop and re-plan** only when adapting would mean any of: doing something listed in the plan's "What We're NOT Doing"; changing a public contract, schema, or behavior the plan does not mention; making the phase's success criteria unreachable; or abandoning the plan's chosen approach. Then: make no further edits, leave the phase's work uncommitted in the working tree, log the mismatch, and end with `RESULT: blocked replan-needed <change-id>` and `NEXT: none — re-plan needed by a human (see implementation-log.md)`. `/10a-plan` deliberately refuses to replan a plan that already has completed Progress steps, so this needs a human decision. Never silently rewrite the plan's Phase blocks.

## Implementation log

Append to `context/changes/<change-id>/implementation-log.md` (create it on first use with a `# Implementation log: <change-id>` heading). One section per run:

```markdown
## Run <YYYY-MM-DD HH:MM> — phases <from>–<to>

- Result: <the run's final RESULT line, verbatim — e.g. `RESULT: blocked verification-failed <change-id>`>

### Adaptations
- Phase N: <issue block, one line each field>

### Skipped plan items
- Phase N: <item> — <why>

### Manual verification pending (human checklist)
- N.M <title>

### Warnings
- <warning>
```

Omit empty subsections. The `Result:` line is mandatory on every run, including blocked ones — `/10a-god-status` reads the last run's `Result:` to tell "in progress" from "blocked, waiting for a human". The log file is part of the touched-file set of the phase in which it changes.

## Tracking files touched during a phase

The phase-end commit stages files from a **touched-file set** maintained in working memory throughout each phase. This set is the canonical input to `git add` — never fall back to `git status` heuristics for staging.

- Every time you modify or create a file during the current phase, add its repo-relative path to the set.
- The set always contains `context/changes/<change-id>/plan.md` (each phase modifies `## Progress`).
- **Phase 1 bootstrap**: on the first phase of a change, also seed the set with all untracked or modified files inside `context/changes/<change-id>/` (typically `change.md`, `plan.md`, `plan-brief.md`, `research.md`, `reviews/…`) so they land in the first commit.
- **Resume seeding**: when resuming a phase that already has `[x]` rows without a SHA (an earlier run was interrupted), seed the set with dirty paths that the phase's `### Changes Required` names, plus dirty paths inside the change folder. Other dirty paths stay unrelated.
- The set **resets at each phase boundary**, after the phase-end commit.
- If `git status --porcelain` reports a dirty path outside the set, it is unrelated — never bundle it into the commit.

## Tracking issue/task references for commits

Include tracking references (Jira keys like `ABC-123`, Linear IDs like `ENG-123`, GitHub `#123` / `GH-123` / issue or PR URLs) in a `Refs:` line of every phase and epilogue commit body — but only references that appear in the invocation arguments, `change.md`, `plan.md`, `plan-brief.md`, or the matching roadmap item's Backlog Handoff row. Never invent or infer them from the change-id, branch name, or filenames.

## Verification approach

After implementing a phase:

1. **Run the phase's Automated verification** (the commands listed under its `#### Automated Verification:`; usually `make check test` or the project equivalent covers them).
2. **Fix failures** and re-run. Fix the code, not the check: never weaken, skip, or delete a test or check to make it pass. Allow up to 3 fix-and-rerun rounds per failing check.
3. If a check still fails after that, do NOT commit the phase and do NOT flip its row. Log the failure (command, last error lines, what was tried) in `implementation-log.md`, leave the work in the working tree, and end with `RESULT: blocked verification-failed <change-id>`.
4. Flip each Automated Progress row as its step completes (see "State Tracking"). **Mutate ONLY the `## Progress` section** of plan.md — Phase blocks are read-only; no HTML comment markers; no state sidecar.
5. **Manual verification**: do not pause and do not flip Manual rows — they stay `[ ]` for a human. Where a manual item can be partially exercised safely by the agent (e.g. hitting a local endpoint, rendering a page in a test runner), you may do so and note the observation in the log, but the row still stays `[ ]`.
6. Run the phase-end commit ritual.

### Phase-end commit ritual

A phase is complete when every `#### Automated` row of `### Phase N:` is `[x]`. A phase with **no** Automated rows is complete when its phase commit exists (`git log --fixed-strings --grep="(<change-id>): " --grep="(p<N>)" --all-match` finds a commit), or when it is recorded in `implementation-log.md` as completed with no diff.

1. **Manual items → checklist, no gate.** List the phase's pending Manual rows in the run summary and in the implementation log under "Manual verification pending". On the final phase, also list pending Manual rows from earlier phases (`<phase>.<index> <title>`, in document order).
2. **Compute the staging set**: the touched-file set ∪ `{context/changes/<change-id>/plan.md}`.
3. **Unrelated dirty paths**: run `git status --porcelain`; for paths outside the staging set, take the recommended action — **stage only the planned set** — and queue the warning `<N> unrelated dirty path(s) left unstaged: <paths>.`
4. **Stage explicitly by path** (`git add <path>` per file). Never `git add -A` or `git add .`.
5. **Empty diff check**: `git diff --cached --quiet`; exit 0 → print `Phase [N] had no diff to commit; rows remain SHA-less.`, set `SHA=""`, skip to step 8.
6. **Commit message** (approved as proposed — no prompt): subject `<type>(<change-id>): <phase title> (p<N>)`, `<type>` ∈ `feat / fix / chore / refactor / docs` by the phase's nature. Body: the touched files, one line per adaptation made in this phase, and the `Refs:` line when applicable.
7. **Commit via heredoc**:

   ```bash
   git commit -m "$(cat <<'EOF'
   <type>(<change-id>): <phase title> (p<N>)

   <touched files>
   <Adapted: … lines, if any>
   <Refs: …, if applicable>
   EOF
   )"
   ```

   Never pass `--no-verify`, `--amend`, or signing-bypass flags. If a pre-commit hook fails, fix the underlying issue (same rules and 3-round limit as verification) and create a NEW commit. If it still fails, log it and end with `RESULT: blocked commit-hook-failed <change-id>`. Never push.
8. **Capture the short SHA**: `git rev-parse --short HEAD` → `SHA` (skip if `SHA=""`).
9. **Write the SHA back into Progress**: for every Automated row flipped during this phase, `- [x] N.M <title>` → `- [x] N.M <title> — <SHA>`. Skip rows that already carry a SHA suffix (resume safety). If `SHA=""`, skip the append.
10. **Update `change.md`**: `updated: <today>`; keep `status: implementing` until the final phase.
11. **Reset the touched-file set**, carrying the now-dirty `plan.md` (SHA write-back) into the next phase's set.

### Next phase

Take the recommended action — **continue** to the next phase in this run: read that phase's section, set its task in progress, implement. No need to re-read already-loaded files.

If the context is getting heavy (responses degrading, many large files loaded), end the run cleanly at a phase boundary instead: the SHA write-back is already in `plan.md`; leave it to be staged by the next phase's commit, print the summary, and end with `RESULT: partial <change-id> (…)` and `NEXT: /10a-implement <change-id> phase <N+1>`.

## State Tracking

**The `## Progress` section in `plan.md` is the single source of truth.** No state file. No comment markers. See `references/progress-format.md`.

### After each step

Flip exactly one Automated Progress line at a time: `- [ ] N.M <title>` → `- [x] N.M <title>`. No SHA suffix on per-step edits — the SHA is written back at phase end. Mid-phase, completed rows sit `[x]` without a SHA; that is a valid intermediate state. Never flip a `#### Manual` row.

### After all phases

When every phase is complete (all Automated rows `[x]`, and every phase without Automated rows has its phase commit):

1. **Defensive pending-items check.** Re-scan for any `- [ ]` row under a `#### Automated` subsection. If any exist, take the recommended action — **pause**: list them as `<phase>.<index> <title>`, do NOT update `change.md`, do NOT run the epilogue, log them, and end with `RESULT: blocked pending-steps <change-id>` and `NEXT: none — <N> Automated step(s) unexpectedly pending; inspect plan.md Progress`. Pending `#### Manual` rows are expected and do not trigger this.
2. Update `change.md`: `status: implemented`, `updated: <today>`. (Do NOT set `archived_at` — that belongs to `/10a-archive`.)
3. Write the run's final section of `implementation-log.md`, including the full list of pending Manual rows across all phases as the human checklist.
4. **Epilogue commit.** The final phase's commit cannot contain its own SHA, so the final SHA write-back, the `change.md` status flip, and the log update sit dirty. Land them so `/10a-archive`'s uncommitted-changes hard stop does not trip:
   1. Stage exactly `context/changes/<change-id>/plan.md`, `context/changes/<change-id>/change.md`, and `context/changes/<change-id>/implementation-log.md` (explicit paths).
   2. `git diff --cached --quiet`; exit 0 → skip the epilogue.
   3. Subject `chore(<change-id>): close out plan (epilogue)`, body noting the final SHA write-back, `change.md` → implemented, the count of pending manual checks, plus the `Refs:` line when applicable. Approved as proposed.
   4. Commit via heredoc (never `--no-verify` / `--amend`).
   5. Do NOT write the epilogue's own SHA back into the plan.

### "Where am I?" — derived, not stored

The first incomplete phase (see "Phase-end commit ritual") is the current phase; its first `- [ ]` under `#### Automated`, if any, is the next step. Completion = `count([x]) / count([ ] + [x])` over Automated rows. No JSON, no markers, no sidecar.

## Plan Completion

When all Automated rows are `[x]` and the epilogue landed, print:

```
All phases implemented.

Summary:
- Phases completed: [N]
- Commits: [K] (+ epilogue)
- Adaptations: [A] (see implementation-log.md)
- Files changed: [key files]

Manual verification pending (human checklist):
- [N.M title]
...

Warnings ([W]):            ← omit when there are none
- [warning]

RESULT: implemented <change-id> (phases: <N>/<N>, commits: <K>, adaptations: <A>, manual-pending: <M>, warnings: <W>)
NEXT: /10a-impl-review <change-id>
```

STOP. Do not invoke the review yourself; the `NEXT:` line is the recommendation for the orchestrator. Never push.

## If You Get Stuck

- First make sure you've read and understood all the relevant code.
- Consider whether the codebase has evolved since the plan was written.
- Use sub-agents sparingly — mainly for targeted debugging or exploring unfamiliar territory: **Explore** for fast file/pattern search, **general-purpose** for deep multi-step analysis.
- Then apply the Mismatches rules: adapt and continue when the intent can be met; otherwise `blocked replan-needed`. Never loop indefinitely — the verification and hook limits (3 rounds) apply.

## Resuming Work

If `## Progress` already has `[x]` rows:

- Trust that completed work is done.
- Pick up from the first pending Automated row.
- Rows `[x]` without a SHA in a phase whose remaining Automated rows are pending mean an interrupted phase: apply "Resume seeding" and continue that phase.
- Verify previous work only if something seems off.

Remember: you're implementing a solution, not just checking boxes. Keep the end goal in mind and maintain forward momentum.
