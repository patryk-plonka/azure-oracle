---
name: 10a-impl-review
description: "Review an implementation against its plan for drift, dangerous decisions, and pattern compliance, then triage every finding automatically. Non-interactive: never prompts; wherever the interactive version would ask a question, the recommended action is taken (recommended fix applied, re-verified, committed); every run ends with a machine-readable result line. Use AFTER /10a-implement, BEFORE /10a-archive."
---

# /10a-impl-review — Implementation Review (autonomous)

Compare the actual implementation against the original plan to catch drift, dangerous decisions, architecture violations, and pattern misuse before they compound.

Two granularities:
- **Phase review**: after a single phase — fast, focused on that phase's changes
- **Full plan review**: after all phases — comprehensive sweep

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Wherever the interactive version would ask a question, it takes the recommended action:

| Interactive question | Recommended action taken |
|---|---|
| No argument → "confirm this change?" | Review the most recently updated change with status `implementing` or `implemented`. |
| "Triage now / triage later / done?" | Triage now. |
| Per finding with two fixes: "Fix A ⭐ / Fix B / Skip / Record as lesson" | Apply the ⭐ Recommended fix. |
| Per finding with one fix: "Fix now / Fix differently / Skip / Record as lesson" | Fix now. |
| Lesson entry approval / "also apply the fix?" | Not reached — findings are fixed, not turned into lessons. Recurring-pattern candidates are noted in the report for a human to promote with `/10x-lesson`. |

Because fixes change code, every applied fix is re-verified by the plan's automated checks; a fix that breaks them is reverted and recorded as not applied. The fixes and the report are committed together so `/10a-archive` finds a clean change folder. Every decision is recorded in the saved report (`Decision:` field) for human audit.

## Result line

The last lines of output are always one of:

```
RESULT: reviewed <change-id> (scope: <full|phase N>, verdict: <before> -> <after>, findings: <C>C/<W>W/<O>O, fixed: <F>, not-applied: <N>, warnings: <W>)
NEXT: /10a-archive <change-id>                    ← full review, verdict after fixes APPROVED or NEEDS ATTENTION
NEXT: /10a-implement <change-id> phase <N+1>      ← phase review, more phases pending
NEXT: none — <K> critical finding(s) unresolved; human attention needed   ← verdict after fixes REJECTED
```

```
RESULT: skipped already-reviewed <change-id>
RESULT: error <reason-code> <change-id>
```

When the change-id could not be determined, use `-`.

## Input resolution

1. Argument points to a saved review file (contains `<!-- IMPL-REVIEW-REPORT -->`) → **resume triage** (skip to Step 5).
2. Argument is a `<change-id>` and `context/changes/<change-id>/plan.md` exists → fresh review on that plan.
3. Plan path provided (e.g. `@context/changes/<change-id>/plan.md`) → fresh review on that plan.
4. Phase number provided (e.g. `phase 3`) → review only that phase.
5. No argument → enumerate `context/changes/*/change.md`; pick the most recently `updated` change with `status` in `{implementing, implemented}`. Print which one was picked. If none, `RESULT: error nothing-to-review -` and STOP.

Refusals:
- Resolved path starts with `context/archive/` → `error: this change is archived. Reviews are not appended to archived plans.` then `RESULT: error archived <change-id>`, STOP.
- No `plan.md` → `RESULT: error no-plan <change-id>`, STOP.
- No phase in scope has any completed Automated step → `RESULT: error nothing-implemented <change-id>` (run `/10a-implement`), STOP.

### Re-run handling

Report path: `context/changes/<change-id>/reviews/impl-review.md` (full) or `reviews/impl-review-phase-N.md` (phase).

- **Report exists with any `Decision: PENDING`** → resume triage (Step 5) on it.
- **Report exists, no PENDING, and no commit for this change landed after the report's commit** → `Implementation already reviewed: <path> (verdict after fixes: <verdict>).`, then `RESULT: skipped already-reviewed <change-id>` and the `NEXT:` line matching that verdict. STOP.
- **Report exists, no PENDING, and the code changed since** → fresh review. Move the old report to the next free `impl-review-v<N>.md` (or `impl-review-phase-N-v<M>.md`; never overwrite) and queue the warning `Previous review kept as <file>.`
- **Doesn't exist** → fresh review.

### Working-tree baseline

Before any analysis, record `git status --porcelain` as the **baseline dirty set**. Files dirty at baseline are never edited by triage fixes (a fix that would need one is recorded `NOT APPLIED — file has unrelated uncommitted changes`) and never staged by this skill. If the directory is not a git repository, continue without commits or reverts and queue the warning `Not a git repository — fixes not committed and cannot be auto-reverted.`

Keep a `WARNINGS` list for the whole run; it is printed in the summary, saved in the report, and counted in the result line.

## Step 1: Load plan and detect change scope

1. **Read the plan file fully** — no limit/offset. Also read `plan-brief.md`, `implementation-log.md` (adaptations, skipped items, manual checklist), and `reviews/plan-review.md` if present.
2. **Read `context/foundation/lessons.md` if present** and use accepted rules as priors — a deviation that violates a known recurring rule is a stronger signal than a generic style nit.
3. **Read the canonical state from `## Progress`** (see `references/progress-format.md`): completion, current phase, and which rows are Automated vs Manual. Read `change.md` for `status` and `updated`.
4. **Scope**: specific phase requested → that phase only; otherwise all phases whose **Automated** Progress rows are all `[x]`. (Manual rows are expected to stay `[ ]` after an autonomous implementation; they don't make a phase incomplete.)
5. **Extract** from phases under review: file paths from "Changes Required", architectural decisions, success criteria, and the "What We're NOT Doing" list.
6. **Git scope detection** — what actually changed. The implementer's commits carry the change-id in their subject (`<type>(<change-id>): …`) and SHAs in Progress rows:
   ```bash
   git log --format="%H %s" --grep="(<change-id>)" --fixed-strings
   git show --name-only --format="" <each sha>        # union = changed-file list
   ```
   For a phase review, use the SHA(s) on that phase's Progress rows. If no commits match, fall back to the SHAs recorded in Progress; if there are none, compare the working tree against the commit before the plan file was added, and queue the warning `Change scope detected heuristically.`

Remove workflow bookkeeping from the changed-file list before comparing: every path under `context/` (plans, reviews, logs, roadmap; dispatcher commits for the change also match the `(<change-id>)` grep) and `context/dispatch-log.md`. Those paths are not product changes and must not be reported as EXTRA.

Compare the changed-file list against the plan-file list:
- **In plan AND in diff** → expected change; verify content matches intent.
- **In diff but NOT in plan** → unplanned change; check `implementation-log.md` — a logged adaptation is still reviewed for correctness but is not "undocumented"; an unlogged one is flagged.
- **In plan but NOT in diff** → potentially missing; check the log's "Skipped plan items" before flagging.

Don't pre-read every changed file into the main context — let the sub-agents read what they need.

## Step 2: Parallel review via sub-agents

Launch **two** read-only sub-agents simultaneously, each with targeted context.

**Agent 1 — Plan Drift Detection** (general-purpose)

Give it: the "Changes Required" text for the reviewed phases, the logged adaptations, and the list of file paths to read. For each planned change, read the actual file and verify the implementation matches intent. Check for changes implemented differently than planned (intent mismatch, not formatting), planned items skipped without documentation, and additions not described in the plan or log. Report each: file path, what the plan said, what exists, verdict (MATCH / DRIFT / MISSING / EXTRA).

**Agent 2 — Safety, Quality & Pattern Compliance** (general-purpose)

Give it: the full list of changed files and the project root.

1. **Safety & quality scan** on each changed file: **Security** (injection, hardcoded secrets, missing authn/authz at boundaries, permissive CORS/permissions); **Performance** (N+1 queries, unbounded iteration, missing pagination, unnecessary sync I/O); **Reliability** (missing error handling at external boundaries, races, resource leaks); **Data safety** (destructive DB ops without rollback, schema changes without migration path, data loss).
2. **Pattern compliance** — for each changed file, compare with 1–2 similar existing files (naming, error handling, module structure, imports/exports, tests, config). Only substantive mismatches.
3. **Budget pattern work to scope** — ≤3 changed files means minimal pattern work.

Report each finding: file, line, category, severity (CRITICAL / WARNING / OBSERVATION), description, recommendation.

## Step 3: Verify success criteria

For each reviewed phase:

- **Automated**: run each command from the phase's Automated Verification. Record command, pass/fail, and output (truncated). These same commands are the **re-verification suite** for Step 5.
- **Manual**: in `## Progress`, Manual rows will normally be `[ ]` (the autonomous implementer never checks them) — list them as "pending human verification" in the report; they are not findings. Flag any Manual row marked `[x]` that lacks observable evidence (possible rubber-stamping).

## Step 4: Compile findings, save the report

Each finding has:
- **ID**: F1, F2, F3…
- **Severity**: CRITICAL / WARNING / OBSERVATION
- **Impact**: LOW / MEDIUM / HIGH (decision effort)
- **Dimension**: Plan Adherence / Scope Discipline / Safety & Quality / Architecture / Pattern Consistency / Success Criteria
- **Title**: one line
- **Location**: `file:line` (or "N/A" for missing items)
- **Detail**: what's wrong with evidence
- **Fix options**: 1 or 2

### Impact

| Impact | Meaning |
|---|---|
| 🏃 **LOW** | Quick decision. Fix is obvious and narrowly scoped. |
| 🔎 **MEDIUM** | Real tradeoff or non-trivial edit. |
| 🔬 **HIGH** | Architectural stakes. Wide blast radius or unclear best path. |

### Fix options

Default to **one** fix; two only for a genuine tradeoff (e.g. "patch the call site" vs. "fix it at the source"). Every fix must be a **concrete, applicable edit** (code, test, or a plan addendum) — triage applies it without a human.

**LOW-impact**: just `Fix: [one line]`.

**MEDIUM/HIGH-impact**: each option gets `[approach] · Strength · Tradeoff · Confidence: HIGH|MED|LOW — why · Blind spot`.

With two options, mark exactly one `⭐ Recommended` — the one with stronger evidence; on a tie, the smaller, more reversible change that keeps behavior closest to the plan.

### Dimension verdicts

- **Plan Adherence** — FAIL on MISSING or major DRIFT.
- **Scope Discipline** — WARNING if EXTRA changes exist but are benign.
- **Safety & Quality** — FAIL on any CRITICAL finding.
- **Architecture** — FAIL on violations.
- **Pattern Consistency** — WARNING on minor inconsistencies.
- **Success Criteria** — FAIL on automated failures.

### Overall verdict

- **APPROVED** — all PASS, or PASS with ≤2 minor warnings
- **NEEDS ATTENTION** — multiple warnings or 1 non-critical FAIL
- **REJECTED** — any critical FAIL (security, major drift, data safety, failing tests)

Sort CRITICAL → WARNING → OBSERVATION. Cap at 10 — consolidate if more.

### Report

Print the report (plain text, box-drawing; PASS dimensions only in the verdicts table; empty severity groups omitted; finding title line holds only ID and title; icons always paired with a word; Impact carries its one-line meaning; Severity / Impact / Dimension / Location on their own aligned lines):

```
═══════════════════════════════════════════════════════════
  IMPLEMENTATION REVIEW: [Plan Title]
  Scope: Phase [N] of [Total] | Full plan  |  Date: YYYY-MM-DD
  Findings: [N critical] [N warnings] [N observations]
═══════════════════════════════════════════════════════════

  Plan Adherence        PASS    ✅
  Scope Discipline      WARNING ⚠️   (1 finding)
  Safety & Quality      FAIL    ❌   (1 finding)
  Architecture          PASS    ✅
  Pattern Consistency   WARNING ⚠️   (1 finding)
  Success Criteria      PASS    ✅

  ► Overall: REJECTED

═══════════════════════════════════════════════════════════
  CRITICAL FINDINGS ❌
═══════════════════════════════════════════════════════════

  F1 — SQL injection in auth handler
  ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌
    Severity:  ❌ CRITICAL
    Impact:    🔎 MEDIUM — real tradeoff
    Dimension: Safety & Quality
    Location:  src/auth/handler.ts:42

    Detail:
    SQL query built with string concatenation. Plan specified
    parameterized queries but implementation uses template literals.

    Fix: Replace the template literal with a parameterized query.
      Strength:   Matches src/users/query.ts; removes the injection class.
      Tradeoff:   Minor — one call site.
      Confidence: HIGH — identical pattern used elsewhere.
      Blind spot: None significant.
═══════════════════════════════════════════════════════════
```

**Save the report** (always, before triage) to the report path from "Re-run handling" (create `reviews/` if absent), and stamp `change.md`: `status: impl_reviewed`, `updated: <today>`.

```markdown
<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: [Plan Title]

- **Plan**: [plan file path]
- **Scope**: Phase [N] of [Total] | Full plan
- **Date**: YYYY-MM-DD
- **Reviewer**: /10a-impl-review (autonomous triage)
- **Verdict**: [APPROVED/NEEDS ATTENTION/REJECTED]
- **Verdict after fixes**: PENDING
- **Findings**: [N critical] [N warnings] [N observations]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS/WARNING/FAIL |
| Scope Discipline | PASS/WARNING/FAIL |
| Safety & Quality | PASS/WARNING/FAIL |
| Architecture | PASS/WARNING/FAIL |
| Pattern Consistency | PASS/WARNING/FAIL |
| Success Criteria | PASS/WARNING/FAIL |

## Success criteria

- Automated: [command — pass/fail, per line]
- Manual (pending human verification): [N.M title, per line]

## Findings

### F1 — SQL injection in auth handler

- **Severity**: ❌ CRITICAL
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Safety & Quality
- **Location**: src/auth/handler.ts:42
- **Detail**: SQL query built with string concatenation. Plan specified parameterized queries.
- **Fix**: Replace the template literal with a parameterized query.
  - Strength: Matches pattern in src/users/query.ts; removes injection class.
  - Tradeoff: Minor — one call site.
  - Confidence: HIGH — identical pattern used elsewhere.
  - Blind spot: None significant.
- **Decision**: PENDING

## Lesson candidates

- [Finding IDs whose root cause looks like a recurring rule worth promoting with /10x-lesson — or "None."]

## Warnings

- [WARNINGS entries, or "None."]
```

The `<!-- IMPL-REVIEW-REPORT -->` marker and `Decision: PENDING` fields enable resume mode. Proceed straight to Step 5.

## Step 5: Automatic triage

### Resume mode

If entered via a saved file: parse `### F` headers, filter to `Decision: PENDING`. If none, set the verdict after fixes, commit (Step 6) if anything is uncommitted, and finish.

### Triage loop

Walk findings CRITICAL → WARNING → OBSERVATION. For each, take the recommended action:

- **Two fix options** → apply the `⭐ Recommended` fix. Record `FIXED (Fix A ⭐, auto)`.
- **One fix option** → apply it ("Fix now"). Record `FIXED (auto)`.

How to apply a fix:

1. **Minimal, targeted edits.** Don't refactor surrounding code or "improve" things that weren't flagged.
2. **Never touch baseline-dirty files** (see "Working-tree baseline").
3. **Code/test fixes** — edit the files; add each to the **fix set** (files this triage changed).
4. **Plan-addendum fixes** (e.g. "document the unplanned endpoint in the plan") — append to a `## Addenda` section of `plan.md`, placed immediately before `## Progress` (create it if absent): `- <YYYY-MM-DD> (impl-review F<N>): <what was added/changed and why>`. Never edit Phase blocks or existing Progress rows. Add `plan.md` to the fix set.
5. **Removal fixes** (e.g. "remove the unplanned code") — before removing, check for callers/importers; if anything depends on it, record `NOT APPLIED — has dependents: <list>` instead.
6. Record the edit under the finding in the report:
   ```
   - **Decision**: FIXED (Fix A ⭐, auto)
   - **Applied edit**: src/auth/handler.ts:42 — template literal → parameterized query
   ```
7. If the fix cannot be applied as written (target doesn't exist, it contradicts another applied fix, it needs information the plan and code don't provide), do not invent a different fix: record `NOT APPLIED — <reason>`, add it to `context/changes/<change-id>/follow-ups/review-fixes.md` (create with a `# Review follow-ups: <change-id>` heading; one bullet per item with finding ID, location, fix text, reason), and queue the warning `F<N> not applied: <reason>.`

Update the saved report's `Decision:` field after each finding, so an interrupted run can resume.

### Re-verification

After the loop, if the fix set contains code or test files:

1. Run the re-verification suite (the Automated commands from Step 3, for every reviewed phase).
2. On failure, fix the breakage caused by the triage edits (fix the code, never weaken or delete a check), up to 3 rounds.
3. Still failing → identify the fixes involved and **revert only those edits** (`git checkout -- <file>` is safe for fix-set files because they were clean at baseline). Mark each reverted finding `NOT APPLIED — broke verification: <check>`, add it to `follow-ups/review-fixes.md`, queue a warning, and re-run the suite to confirm it is back to the Step 3 result.

### Verdict after fixes

Re-assess on the fixed code: **APPROVED** if every CRITICAL and WARNING finding is FIXED and the suite passes; **REJECTED** if any CRITICAL finding is still unresolved or the suite fails; otherwise **NEEDS ATTENTION**. Write it to `Verdict after fixes:`.

## Step 6: Commit

If git is available, land the review in one commit:

1. Staging set = fix set ∪ `{report file, context/changes/<change-id>/change.md}` ∪ `{follow-ups/review-fixes.md}` if written ∪ any moved `impl-review-v<N>.md`. Never stage baseline-dirty files; never `git add -A` / `git add .`.
2. `git diff --cached --quiet` → exit 0 means nothing to commit; skip.
3. Commit via heredoc, never `--no-verify` / `--amend`:
   ```bash
   git commit -m "$(cat <<'EOF'
   fix(<change-id>): address implementation review (<scope>)

   Fixed: F1, F3 (Fix A)
   Not applied: F2 — <reason>
   Verdict: REJECTED -> APPROVED
   <Refs: … — only references found in change.md, plan.md, or plan-brief.md>
   EOF
   )"
   ```
   Use `docs(<change-id>): record implementation review (<scope>)` when the fix set is empty. If a pre-commit hook fails, fix the underlying issue (3 rounds), then commit anew; still failing → log a warning, leave the changes staged, and report the run with verdict after fixes unchanged. Never push.
4. Do not write this commit's SHA into `## Progress` — review commits are not plan steps.

### Summary

```
═══════════════════════════════════════════════════════════
  TRIAGE COMPLETE (automatic — recommended actions taken)
═══════════════════════════════════════════════════════════

  Fixed:        F1, F3 (Fix A ⭐)        (2)
  Not applied:  F2 — <reason>           (1)  → follow-ups/review-fixes.md

  ► Verdict: REJECTED → APPROVED
  Report:    context/changes/<change-id>/reviews/impl-review.md
  Commit:    <short sha> fix(<change-id>): address implementation review (full)

  Manual verification pending (human checklist): <M> item(s)
  Warnings (<W>):          ← omit when there are none
    - <warning>
═══════════════════════════════════════════════════════════

RESULT: reviewed <change-id> (scope: full, verdict: REJECTED -> APPROVED, findings: 1C/2W/0O, fixed: 2, not-applied: 1, warnings: <W>)
NEXT: /10a-archive <change-id>
```

`NEXT:` per the "Result line" rules: archive after a full review that is not REJECTED; the next implement phase after a phase review (when phases remain); `none — …` when REJECTED after fixes.

STOP. Do not invoke the next skill.

## Notes

- This is a **review** skill. Beyond applying the triaged fixes, don't edit code.
- Be specific. "src/auth/handler.ts:42 — SQL query built with string concatenation, vulnerable to injection" — not "there might be a security issue somewhere".
- Don't flag style preferences unless they matter. Every finding gets applied automatically, so a weak finding becomes a needless code change — don't manufacture findings.
- If the plan itself was flawed (e.g. it planned an insecure approach), flag it — the fix may be a code change plus a plan addendum.
- Impact is about *decision effort*, not *severity*.
- Two fix options only for a genuine tradeoff; the ⭐ one is what gets applied, so ground it in evidence.
- When reviewing a single phase, still check whether its changes broke assumptions of previous phases.
