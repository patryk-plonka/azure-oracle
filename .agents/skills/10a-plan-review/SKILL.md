---
name: 10a-plan-review
description: >
  Review an implementation plan (context/changes/<change-id>/plan.md) for substance,
  feasibility, and architectural fitness, then triage every finding automatically.
  Non-interactive: never prompts; wherever the interactive version would ask a
  question, the recommended action is taken (recommended fix applied to the plan,
  fundamental problems handed back to /10a-plan). Every run ends with a
  machine-readable result line. Use AFTER /10a-plan, BEFORE /10a-implement.
---

# /10a-plan-review — Plan Review (autonomous)

Catch substance problems in an implementation plan before a line of code is written. A flawed plan costs hours — a flawed review costs minutes.

Where `/10a-impl-review` asks "did we build what we planned?", this asks "will this plan actually work?"

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Wherever the interactive version would ask a question, it takes the recommended action:

| Interactive question | Recommended action taken |
|---|---|
| No argument → "which plan?" | Review the most recently updated change whose `change.md` status is `planned` (not yet reviewed). |
| "Triage now / save & triage later / save only?" | Triage now. |
| Per finding with two fixes: "Fix A ⭐ / Fix B / Fix differently / Skip / Accept risk / Disagree" | Apply the ⭐ Recommended fix. |
| Per finding with one fix: "Fix in plan / … " | Apply the fix. |
| Overall verdict RETHINK | Don't patch fundamental problems in place; hand the plan back to `/10a-plan` for a revision. |

Every decision is recorded in the saved review (`Decision:` field), so a human can audit what was changed and why.

Modes:
- **Fresh review**: analyze → findings → save → automatic triage
- **Resume triage**: a saved report still has `Decision: PENDING` findings → triage those

## Result line

The last lines of output are always one of:

```
RESULT: reviewed <change-id> (verdict: <before> -> <after>, findings: <C>C/<W>W/<O>O, fixed: <F>, not-applied: <N>, warnings: <W>)
NEXT: /10a-implement <change-id> phase 1
```

```
RESULT: reviewed <change-id> (verdict: RETHINK, findings: <C>C/<W>W/<O>O, fixed: 0, ...)
NEXT: /10a-plan <change-id>
```

```
RESULT: skipped already-reviewed <change-id>
NEXT: /10a-implement <change-id> phase 1
```

```
RESULT: error <reason-code> <change-id>
```

When the change-id could not be determined, use `-`.

## Input resolution

1. Argument points to a saved review file (contains `<!-- PLAN-REVIEW-REPORT -->`) → **resume triage** (skip to Step 7).
2. Argument is a `<change-id>` and `context/changes/<change-id>/plan.md` exists → review that plan.
3. Plan path provided (e.g. `@context/changes/<change-id>/plan.md`) → use it.
4. No argument → pick the change under `context/changes/*/` with a `plan.md` whose `change.md` has `status: planned`, newest by `change.md.updated` (ties: newest `plan.md` modification time). If none qualifies, print `error: no planned change awaiting review.` then `RESULT: error nothing-to-review -` and STOP. Print which change was picked.
5. `--quick` flag → document-only mode (skip Step 3).

Refusals:
- Resolved path starts with `context/archive/` → `error: this change is archived. Reviews are not appended to archived plans.` then `RESULT: error archived <change-id>`, STOP.
- No `plan.md` for the resolved change → `RESULT: error no-plan <change-id>` (run `/10a-plan` first), STOP.

### Re-run handling

Look at `context/changes/<change-id>/reviews/plan-review.md`:

- **Exists and contains any `Decision: PENDING`** → resume triage (Step 7) on that file.
- **Exists, no PENDING, and is newer than `plan.md`** → the current plan is already reviewed. Print `Plan already reviewed: <path> (verdict after fixes: <verdict>).`, then `RESULT: skipped already-reviewed <change-id>` and the `NEXT:` line matching that verdict (`/10a-plan <change-id>` if RETHINK, else `/10a-implement <change-id> phase 1`). STOP.
- **Exists, no PENDING, older than `plan.md`** (the plan was revised since) → fresh review. Before saving the new report, move the old one to the next free `plan-review-v<N>.md` (N from 2; never overwrite) and queue the warning `Previous review kept as plan-review-v<N>.md.`
- **Doesn't exist** → fresh review.

Keep a `WARNINGS` list for the whole run; it is printed in the summary, saved in the report, and counted in the result line.

## Step 1: Load and internal consistency scan

Read the plan file fully. Also read the sibling `plan-brief.md` if it exists. Read `context/foundation/lessons.md` if present and use accepted rules as priors when scanning for substance / feasibility / contract-break issues — a finding that restates a known recurring rule should weigh more, not less. Extract:
- **Desired End State** and **Success Criteria**
- **Current State Analysis** — documented constraints and gotchas
- **Scope boundaries** — "What We're NOT Doing"
- **Phases** — file paths, changes, dependencies
- **Decisions** and **assumptions** (explicit and implicit) — including the brief's Key Decisions table and every `low`-confidence row and Open Risk (an autonomous planner made these without a human; probe them harder)
- **Progress section** — the canonical `## Progress` block at the bottom of the plan (see `references/progress-format.md`)

Before any code verification, check the plan against itself. These scans often catch the highest-value issues — problems the plan author discovered but didn't fully follow through on:

- **Contradiction**: does Current State Analysis document a limitation the implementation ignores? Do items from "What We're NOT Doing" reappear in phases? Does a phase assume a behavior elsewhere acknowledged as broken?
- **Promise gap**: every capability promised in Desired End State / Success Criteria / Migration Notes should have a backing phase.
- **Contract breaks** (when the plan defines or uses API endpoints): trace data flow across endpoints — if step B needs a token/ID from step A, does A's response include it? Flag unresolved design decisions the implementer would have to guess at.
- **Contract surfaces touched**: if `docs/reference/contract-surfaces.md` exists in the project, read it and extract the list of H2 headings as surface names. Run `grep -F` against the plan text with one `-e <surface name>` per heading. For each hit, read the relevant H2 section and verify (a) the plan accurately reports the current shape of the surface, and (b) any rename or schema change is flagged as breaking with a migration story for downstream consumers. If the file does not exist, skip this check silently.
- **Progress↔Phase consistency** (mechanical contract — see `references/progress-format.md`):
  - Exactly one `## Progress` heading at the bottom of plan.md.
  - Each `## Phase N: <name>` in the plan body has a matching `### Phase N: <name>` in Progress.
  - Every Success Criteria bullet in a Phase block has a matching `- [ ] N.M <title>` (or `- [x]`) in the corresponding Progress subsection.
  - Phase blocks contain plain `- ` bullets only — no `- [ ]` or `- [x]` outside the Progress section.
  Treat any of these as a CRITICAL finding under Plan Completeness — `/10a-implement` will fail to parse a malformed Progress section.

## Step 2: Grounding

Quick, no sub-agents:
- **Paths**: list (`ls -l`) ≥5 file paths the plan claims to modify. Non-existent paths are critical (unless the plan explicitly creates them).
- **Symbols**: `grep` for specific functions/config keys the plan references.
- **Brief↔plan consistency**: phases, decisions, scope match?

Report inline: `Grounding: 5/5 paths ✓, 3/3 symbols ✓, brief↔plan ✓`. Only escalate to a finding on failure.

## Step 3: Codebase verification (deep mode only)

Skip if `--quick`.

From Steps 1–2, identify the **3–5 riskiest claims** in the plan — things that, if wrong, force significant rework. Launch **one** sub-agent (read-only, no edits) with three combined tasks:

1. **Verify the riskiest claims** against the actual code. For each: what does the code show, does it confirm or contradict the plan, with file:line evidence.
2. **Blast-radius sweep**: for functions, constants, or endpoints the plan modifies, search for other callers/importers not mentioned in the plan.
3. **Pattern check** (only if the plan introduces new patterns): do existing files in the touched areas already solve this?

Give the sub-agent targeted questions with relevant file paths — don't dump the full plan.

## Step 4: Substance analysis

Analyze the plan against five dimensions. Only produce findings for real issues — don't pad with "no issues found".

### End-State Alignment
Walking phases sequentially, does the system reach the stated end state? Could all success criteria pass while the goal remains unmet? Any "last mile" gap?

### Lean Execution
For each phase: "if I removed this, would the end state still be achievable?" Watch for premature abstraction, "while we're here" additions, framework-where-a-function-would-do, scope contradictions.

### Architectural Fitness
Does this fit the existing system? Pattern proliferation, module boundaries and dependency direction, high-blast-radius changes, vague "refactor as needed" that will spiral.

### Blind Spots
Error paths, rollback story, resource/cost impact, default value changes, testing gaps, security boundaries.

### Plan Completeness
Is the document actionable? Specific file paths, function-level changes, success criteria with runnable commands, no TBDs/TODOs/placeholders. Since an agent will implement it: are Automated verification items present wherever a check can be automated?

## Step 5: Compile findings

Each finding has:

- **ID**: F1, F2, F3…
- **Severity**: CRITICAL / WARNING / OBSERVATION (how bad if ignored)
- **Impact**: LOW / MEDIUM / HIGH (how much decision effort the fix needs)
- **Dimension**: one of the five above
- **Title**: one line
- **Location**: plan section or phase
- **Detail**: what's wrong with evidence — plan's claim vs. what's actually true, or what's missing
- **Fix options**: 1 or 2

### Impact

| Impact | Meaning |
|---|---|
| 🏃 **LOW** | Quick decision. Fix is obvious and narrowly scoped. |
| 🔎 **MEDIUM** | Real tradeoff or non-trivial edit. |
| 🔬 **HIGH** | Architectural stakes. Wide blast radius, strategic implications, or unclear best path. |

### Fix options

Default to **one** fix. Offer two only when there's a genuine tradeoff (e.g. "minimal edit that patches the symptom" vs. "refactor that removes the class of problem"). Don't manufacture a weak second option.

Every fix must be **applicable as a concrete plan edit** — name the section/phase and what changes — because the triage step applies it without a human.

**LOW-impact findings**: just `Fix: [one line]`.

**MEDIUM/HIGH-impact findings**: each option gets:
```
[1-sentence approach] · Strength: [advantage, grounded in plan/codebase evidence] · Tradeoff: [cost or risk] · Confidence: HIGH|MED|LOW — [1-line why] · Blind spot: [what we haven't verified, or "None significant"]
```

When offering two options, mark exactly one `⭐ Recommended` — the one with the stronger evidence; on a tie, the smaller, more reversible edit.

### Dimension verdicts and overall verdict

Each dimension: **PASS** / **WARNING** / **FAIL**.

- **SOUND** — safe to implement. All PASS, or PASS with minor warnings.
- **REVISE** — needs targeted fixes. Multiple warnings or 1 non-critical FAIL.
- **RETHINK** — fundamental problems. Multiple FAILs or wrong approach.

Sort findings CRITICAL → WARNING → OBSERVATION. Cap at 10 — consolidate related findings if you have more.

## Step 6: Present and save the report

Print the report (plain text, box-drawing; findings grouped by severity; empty groups omitted; PASS dimensions only in the verdicts table):

```
═══════════════════════════════════════════════════════════
  PLAN REVIEW: [Plan Title]
  Mode: Deep / Quick  |  Date: YYYY-MM-DD
  Findings: [N critical] [N warnings] [N observations]
═══════════════════════════════════════════════════════════

  End-State Alignment    PASS    ✅
  Lean Execution         WARNING ⚠️   (1 finding)
  Architectural Fitness  PASS    ✅
  Blind Spots            FAIL    ❌   (1 finding)
  Plan Completeness      WARNING ⚠️   (1 finding)

  Grounding: 5/5 paths ✓, 3/3 symbols ✓, brief↔plan ✓
  ► Overall: REVISE

═══════════════════════════════════════════════════════════
  CRITICAL FINDINGS ❌
═══════════════════════════════════════════════════════════

  F1 — No rollback for 50M-row backfill
  ╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌
    Severity:  ❌ CRITICAL
    Impact:    🔬 HIGH — architectural stakes
    Dimension: Blind Spots
    Location:  Phase 3 — Database Changes

    Detail:
    Plan adds a NOT NULL column to users (50M rows) but no phase
    covers rollback if the backfill fails mid-way.

    Fix A ⭐ Recommended: Make column nullable + separate restartable backfill
      Strength:   Restartable; partial progress isn't destructive.
      Tradeoff:   Two deploys (add nullable → backfill → enforce NOT NULL).
      Confidence: HIGH — this exact approach shipped cleanly 3 months ago.
      Blind spot: Enforce step still needs its own rollback note.

    Fix B: Add explicit rollback phase with full table snapshot
      Strength:   Single deploy; rollback is atomic.
      Tradeoff:   50M-row snapshot is expensive in disk and lock time.
      Confidence: MEDIUM — snapshot cost unverified at this size.
      Blind spot: Replication lag during snapshot is unverified.

═══════════════════════════════════════════════════════════
```

Formatting rules: the finding title line holds only the ID and short title; always pair icons with a word (`❌ CRITICAL`, never a bare icon); Impact carries its one-line meaning; Severity / Impact / Dimension / Location each on their own aligned line; Detail on its own line.

Then **save** (no question) to `context/changes/<change-id>/reviews/plan-review.md` (keeping any previous report per "Re-run handling"), and update `change.md`: `status: plan_reviewed`, `updated: <today>`.

```markdown
<!-- PLAN-REVIEW-REPORT -->
# Plan Review: [Plan Title]

- **Plan**: [plan file path]
- **Mode**: Deep / Quick
- **Date**: YYYY-MM-DD
- **Reviewer**: /10a-plan-review (autonomous triage)
- **Verdict**: [SOUND/REVISE/RETHINK]
- **Verdict after fixes**: PENDING
- **Findings**: [N critical] [N warnings] [N observations]

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| End-State Alignment | PASS/WARNING/FAIL |
| Lean Execution | PASS/WARNING/FAIL |
| Architectural Fitness | PASS/WARNING/FAIL |
| Blind Spots | PASS/WARNING/FAIL |
| Plan Completeness | PASS/WARNING/FAIL |

## Grounding
[grounding line]

## Findings

### F1 — No rollback for 50M-row backfill

- **Severity**: ❌ CRITICAL
- **Impact**: 🔬 HIGH — architectural stakes
- **Dimension**: Blind Spots
- **Location**: Phase 3 — Database Changes
- **Detail**: Plan adds a NOT NULL column to users (50M rows) but no phase covers rollback if the backfill fails mid-way.
- **Fix A ⭐ Recommended**: Make column nullable + separate restartable backfill
  - Strength: Restartable; partial progress isn't destructive.
  - Tradeoff: Two deploys.
  - Confidence: HIGH — this approach shipped cleanly last quarter.
  - Blind spot: Enforce step still needs its own rollback note.
- **Fix B**: Add explicit rollback phase with full table snapshot
  - Strength: Single deploy; rollback is atomic.
  - Tradeoff: 50M-row snapshot is expensive in disk and lock time.
  - Confidence: MEDIUM — snapshot cost unverified at this size.
  - Blind spot: Replication lag during snapshot is unverified.
- **Decision**: PENDING

## Warnings

- [WARNINGS entries, or "None."]
```

The `<!-- PLAN-REVIEW-REPORT -->` marker and `Decision: PENDING` fields enable resume mode. Proceed straight to Step 7.

## Step 7: Automatic triage

### Resume mode

If entered via a saved file: read it, parse `### F` headers, filter to `Decision: PENDING`. If none, set the verdict after fixes, print the summary, and finish.

### RETHINK → hand back to the planner

If the overall verdict is **RETHINK**, do not patch the plan: fundamental problems are not fixed by minimal targeted edits. Set every finding's decision to `DEFERRED — verdict RETHINK, handed back to /10a-plan for revision`, set `Verdict after fixes: RETHINK`, leave `plan.md` untouched, and finish with `NEXT: /10a-plan <change-id>` (which revises the plan against this review). Queue the warning `Verdict RETHINK — plan not patched; revision required.`

### Triage loop (SOUND / REVISE)

Walk findings in severity order (CRITICAL → WARNING → OBSERVATION). For each, take the recommended action — apply the fix:

- **Two fix options** → apply the `⭐ Recommended` fix. Record `FIXED (Fix A ⭐, auto)`.
- **One fix option** → apply it. Record `FIXED (auto)`.

How to apply a fix:

1. Make a **minimal, targeted edit** to `plan.md`. Don't restructure the whole plan for one finding.
2. Keep the Progress contract intact (`references/progress-format.md`): a new Success Criteria bullet gets a new `- [ ]` row in the matching Progress subsection with the next free index; never renumber or rename existing rows; a removed criterion leaves an index gap.
3. If the fix changes a decision listed in `plan-brief.md` Key Decisions, update that row: new choice, `Source: Review (F<N>)`, and keep the old choice in "Alternatives not taken".
4. Record the before/after of the edit (a short excerpt or a one-line description) under the finding in the report:
   ```
   - **Decision**: FIXED (Fix A ⭐, auto)
   - **Applied edit**: Phase 3 → replaced "add NOT NULL column" with "add nullable column + restartable backfill + enforce step"; Progress 3.4 added.
   ```
5. If the fix cannot be applied as written (it contradicts another applied fix, it needs information neither the plan nor the code provides, or its target section does not exist), do not invent a different fix. Record `NOT APPLIED — <reason>`, add the finding to the plan's Open Risks & Assumptions (or the brief's Open Risks) so the implementer sees it, and queue the warning `F<N> not applied: <reason>.`

Update the saved report's `Decision:` field after each finding, so an interrupted run can resume.

### Post-triage check

After all fixes:

1. Re-run the Step 1 **Progress↔Phase consistency** scan on the edited plan. If an applied fix broke it, repair the Progress section mechanically (add the missing rows / restore plain bullets) and queue a warning.
2. Re-assess the verdict on the edited plan: **SOUND** if every CRITICAL and WARNING finding is FIXED; otherwise **REVISE**. Write it to `Verdict after fixes:`.
3. Save the report last (so it is newer than the edited `plan.md` — a later `/10a-plan` run then knows the review was already applied).

### Summary

```
═══════════════════════════════════════════════════════════
  TRIAGE COMPLETE (automatic — recommended actions taken)
═══════════════════════════════════════════════════════════

  Fixed:        F1 (Fix A ⭐), F3   (2)
  Not applied:  F4 — <reason>      (1)
  Deferred:     —                  (0)

  ► Verdict: REVISE → SOUND
  Report: context/changes/<change-id>/reviews/plan-review.md

  Warnings (<W>):          ← omit when there are none
    - <warning>
═══════════════════════════════════════════════════════════

RESULT: reviewed <change-id> (verdict: REVISE -> SOUND, findings: 1C/2W/0O, fixed: 2, not-applied: 1, warnings: <W>)
NEXT: /10a-implement <change-id> phase 1
```

`NEXT:` is `/10a-plan <change-id>` when the verdict after fixes is RETHINK; otherwise `/10a-implement <change-id> phase 1`. A REVISE-after-fixes verdict (some finding not applied) still points to implementation — the unapplied findings are in Open Risks and the warnings count; the orchestrator may choose to stop on them.

STOP. Do not invoke the next skill and do not commit.

## Notes

- This is a **review** skill. Beyond applying the triaged fixes, don't rewrite the plan.
- Be specific. "Phase 3 introduces a second event system alongside the existing EventBus in `src/core/events.ts`" — not "architecture might have issues".
- Distinguish "won't work" (FAIL) from "could be better" (WARNING).
- If the plan is genuinely good, say so briefly and finish with verdict SOUND and zero findings. Don't manufacture findings — every finding will be applied automatically, so a weak finding becomes a needless plan edit.
- Impact is about *decision effort*, not *severity*.
- Two fix options only when there's a genuine tradeoff; the ⭐ one is what gets applied, so pick it carefully and ground it in evidence.
