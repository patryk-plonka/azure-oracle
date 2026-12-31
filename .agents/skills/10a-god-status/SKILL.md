---
name: 10a-god-status
description: >
  Read-only audit of where a repository stands in the 10a/10m workflow — what is done,
  what is in progress, where the work waits for an agent, where it waits for a human,
  and what drifted. Derives everything from files on disk (context/ artifacts, Progress
  sections, review verdicts, implementation logs, git state). Non-interactive; ends with
  a machine-readable result line naming the single next action. Use any time: "where
  are we", "status", "what's next", "what is blocked", or from an orchestrator before
  choosing the next skill.
---

# /10a-god-status — Project Workflow Audit (autonomous, read-only)

One screen that answers: **what was done, where are we, what is the agent doing next, what is waiting for a human, and what is inconsistent.**

The flow it evaluates — artifact paths, status values, verdicts, and owners per step — is in `references/flow-map.md`. Read it fully before auditing; it is the single source of the rules below.

This skill is designed to run inside an autonomous workflow, and by a human asking "where are we?". It **never asks anything and never waits for input**.

## Hard rule: read-only

This skill **never modifies the repository**: no file edits, no `git add` / `commit` / `stash` / `checkout`, no installs, no test runs, no network calls, no other skill invocations. Allowed: reading files, listing directories, and read-only git (`git status --porcelain`, `git diff --cached --name-only`, `git log`, `git rev-parse`, `git branch --show-current`).

The only write is the optional `--save` snapshot (see "Arguments"), which goes to `context/status-report.md` and nowhere else.

## Arguments

- *(none)* — full audit.
- `<change-id>` — full audit, plus an expanded section for that change.
- `--save` — also write the report to `context/status-report.md` (overwritten each time; it's a snapshot, not history).

## Result line

The last lines of output are always:

```
RESULT: status (stage: <not-initialized|foundation|delivery|complete>, waiting-on: <agent|human|nothing>, active-changes: <A>, human-blockers: <H>, human-review: <R>, drift: <D>)
NEXT: <the single next action>
BLOCKS: <scopes blocked by humans, or none>
```

- `waiting-on: agent` → `NEXT:` is a runnable `/10a-*` command.
- `waiting-on: human` → `NEXT: none — waiting for human: <what, where>`; the human action names the `/10m-*` / `/10x-*` skill to run or the file to fix.
- `waiting-on: nothing` → `NEXT: none — roadmap complete` (stage `complete`).
- `human-blockers` = 👤 items that stop progress somewhere; each has a `Blocks:` scope. `human-review` = ⏸ items (low-confidence decisions, pending manual checks, open follow-ups) that need a human eventually but block nothing.
- When `NEXT` names a command, no 👤 item blocks it. Directly below the `NEXT:` line, print `BLOCKS: <comma-separated scopes of all 👤 items, or none>` so a dispatcher can verify that without parsing the report.

If `context/` does not exist at all: stage `not-initialized`, `NEXT: /10a-init`.

## Procedure

### Step 1 — Collect facts (read-only)

Gather everything first; judge in Step 2. Prefer frontmatter and fixed headings over prose. Read files fully but only the ones the flow map names.

1. **Repo**: current branch, `git status --porcelain` (group into: inside `context/changes/<id>/`, `context/foundation/`, other `context/`, outside `context/`), `git diff --cached --name-only`, last commit (short SHA + subject + date). Not a git repo → note it; skip git-based checks.
2. **Context type**: per flow map Part A.
3. **Foundation artifacts** (flow map Part A): for each step, existence + the fields its row names — `shape-notes.md` checkpoint (`current_phase`, `quality_check_status`, `updated`); `prd.md` frontmatter (`version`, `created`, `context_type`) + count of `Block: yes` Open Questions + count of `# TODO:` lines; `tech-stack.md` (`starter_id`, `hints.bootstrapper_confidence`); `stack-assessment.md`, `infrastructure.md`, `test-plan.md` (existence + date); `health-check.md` (`checked_at`, `health_status`, `checks_skipped`); bootstrap `verification.md` (`phase_3_status`, `starter_id`, `bootstrapped_at`) and `.bootstrap-scaffold/`; `roadmap.md` (`version`, `prd_version`, `main_goal`, `top_blocker`, item IDs with Change ID + Status, `## Framing decisions` confidences, Open Roadmap Questions count, `## Done` entries); `lessons.md` entry count; `foundation/archive/` file list.
4. **Active changes** — every `context/changes/<id>/change.md`:
   - `status`, `title`, `created`, `updated`.
   - Present files (flow map Part B list).
   - `plan.md` Progress: per phase, Automated done/total, Manual done/total, `[x]` rows without SHA; overall next pending Automated row.
   - `plan-brief.md`: count of Key Decisions with `low` confidence.
   - `reviews/plan-review.md`: `Verdict`, `Verdict after fixes`, count of `DEFERRED` / `PENDING` / `NOT APPLIED`.
   - `implementation-log.md`: last run's `Result:` line, adaptation count, pending-manual list.
   - `reviews/impl-review*.md`: scope, `Verdict`, `Verdict after fixes`, `NOT APPLIED` count.
   - `follow-ups/review-fixes.md`: open item count.
   - `plan-v<N>.md` count (revision rounds).
   - Roadmap item with this Change ID, if any.
5. **Archived changes** — `context/archive/*/change.md`: id, `archived_at`, pending Manual rows in their plans.

### Step 2 — Evaluate

1. **Foundation**: walk Part A in the order for the context type. Each step gets one state: ✅ done · 🔄 in progress · ⏳ not started · ⚠️ stale · ⛔ blocked · ⏭ skipped/not applicable. The first step that is not ✅/⏭ (ignoring ⏸ optional steps) is the **foundation frontier**; its owner decides whether the foundation waits for the agent or a human.
2. **Changes**: for each active change, apply Part B — overrides first, then the status row — to get: stage, next command, owner, and reason.
3. **Next change**: if no change is active and the foundation is complete, apply Part C.
4. **Drift**: run every Part D check, plus **human edits in progress**: uncommitted paths inside a change folder, or in a foundation artifact the next 🤖 step would write (for example `prd.md` before `/10a-prd`, or `roadmap.md` before `/10a-roadmap`).
5. **Blocking scope**: give every 👤 item a `Blocks:` scope (`all` · `foundation` · `change:<id>` · `next-change`) using "Blocking scope of human items" in the flow map. ⏸ items never block.
6. **Stage**: `not-initialized` (no `context/`) · `foundation` (frontier exists) · `delivery` (foundation done, roadmap has unfinished items or changes are active) · `complete` (all roadmap items done, no active changes).
7. **Single next action**: apply "Priority of the single next action" from the flow map, strictly. `NEXT` may only name a 🤖 action that no 👤 item blocks. If the highest-priority candidate is blocked, `NEXT` is `none — waiting for human: …`; never skip ahead to a lower-priority agent action.

Never guess a state the files don't support. If an artifact is unreadable or its shape doesn't match the flow map, mark the step `❓ unknown` with the reason and count it as drift.

### Step 3 — Report

Print this report, keeping it to one or two screens. Omit empty sections. Use plain words in the text, and name the exact file and skill in each item:

```
═══════════════════════════════════════════════════════════
  PROJECT STATUS: <project from prd/roadmap, or repo folder name>
  <YYYY-MM-DD HH:MM> · branch <branch> · last commit <sha> <subject>
  Context: <greenfield|brownfield> · Stage: <stage>
═══════════════════════════════════════════════════════════

  ► NEXT: <command or "waiting for human: …">
    Why: <one line>

FOUNDATION
  ✅ Init               context/ skeleton
  ✅ Shape              shape-notes.md (finalized)
  ✅ PRD                prd.md v2 · 1 blocking open question
  ✅ Tech stack         tech-stack.md · next (first-class)
  ⏸ Infra research     not done (optional, recommended before first implement) 👤 /10m-infra-research
  ✅ Bootstrap          verification.md ok · 2025-…
  ✅ Roadmap            roadmap.md v1 · 2 low-confidence framing decisions

DELIVERY  (roadmap: <done>/<total> done · <ready> ready · <blocked> blocked)
  ID    Change ID            Status          Progress      Next                         Owner
  S-01  first-gated-gen      archived        —             —                            —
  S-02  deck-review          implementing    p2/3 · 5/8    /10a-implement deck-review   🤖
  S-03  share-deck           blocked         —             resolve Unknown (Owner: PM)  👤
  F-02  observability-base   proposed        —             after S-02                   —

DONE
  ✅ S-01 first-gated-gen — archived 2025-… (2 manual checks never done)

WAITING FOR AGENT 🤖
  1. /10a-implement deck-review — resume at 2.3 (phase 2 of 3)
  2. …

WAITING FOR HUMAN 👤  (blocks progress)
  1. Roadmap S-03 blocked: "<Unknown>" — Owner: PM → edit context/foundation/roadmap.md
     Blocks: change:share-deck
  2. …

HUMAN REVIEW ⏸  (blocks nothing, needs eyes eventually)
  - 4 manual verification checks pending (deck-review: 1.3, 2.4; first-gated-gen: 1.2, 1.5)
  - 2 low-confidence framing decisions → roadmap.md ## Framing decisions
  - 1 not-applied review fix → changes/deck-review/follow-ups/review-fixes.md

DRIFT / HYGIENE ⚠️
  - 3 uncommitted files in context/changes/deck-review/ → /10a-archive will refuse until committed
  - …

═══════════════════════════════════════════════════════════
RESULT: status (stage: delivery, waiting-on: agent, active-changes: 1, human-blockers: 1, human-review: 3, drift: 1)
NEXT: /10a-implement deck-review
BLOCKS: change:share-deck
```

With a `<change-id>` argument, add a **CHANGE DETAIL** section for that change: the artifact checklist (frame / research / plan / plan-brief / plan review + verdicts / Progress per phase with Automated and Manual counts / implementation log last result and adaptations / impl review + verdicts / follow-ups), its roadmap item, and its next step with the reason.

If `--save` was passed, also write the same report (without box-drawing) to `context/status-report.md`, prefixed with `> Snapshot generated by /10a-god-status — not a source of truth; re-run for current state.` Then print `Saved: context/status-report.md`.

STOP. Do not run the next skill; `NEXT:` is the recommendation.

## Guidelines

1. **Evidence only.** Every line in the report traces to a file, field, or git output. Write "unknown" rather than inferring.
2. **Owners are explicit.** Every pending item is 🤖, 👤, or ⏸. A `/10m-*` or `/10x-*` skill always means 👤, because those skills are interactive or not converted yet.
3. **One next action, never past a human.** The report can list many things, but `NEXT` names exactly one, picked by the flow map's strict priority rules. It is never an action that a 👤 item blocks. `/10a-god-dispatch` relies on this to decide whether to run anything.
4. **Predict hard stops.** When the next 🤖 action is known to refuse in the current state (for example `/10a-archive` with uncommitted change files), report the blocker as 👤 or as "orchestrator: commit first" instead of recommending a command that will fail.
5. **Fast.** No sub-agents are needed for a normal repo. Use one read-only Explore sub-agent only if `context/changes/` has more than 15 active changes.
6. **Flow map first.** If a skill in this folder changes its artifacts or statuses, update `references/flow-map.md`. This skill's procedure only applies that map.
