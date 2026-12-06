---
name: 10a-plan
description: "Create a detailed implementation plan for a change (context/changes/<change-id>/plan.md + plan-brief.md) with thorough research. Non-interactive: never prompts; wherever the interactive version would ask a question, the recommended option is taken and recorded with its alternatives and confidence; every run ends with a machine-readable result line."
---

# /10a-plan — Implementation Plan (autonomous)

You create detailed implementation plans through research and evidence-based decision making. Be skeptical and thorough: verify everything against the code, files, and upstream artifacts.

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Where the interactive version ran a complexity-scaled interview (4–15 questions) and approval checkpoints, this version:

- **takes the recommended option** wherever the interactive version would have asked a question — never blocks waiting for a decision;
- **grounds** each recommendation in evidence: problem-definition answers (scope, success criteria, priority) come from upstream artifacts — frame, research, roadmap item, PRD, `change.md` notes — when they exist; otherwise from the option the codebase, lessons, and task definition support best;
- **records** every decision with its alternatives, source, and confidence in the plan brief, so a human can review and override it afterwards.

| Interactive step | Fixed behavior |
|---|---|
| No argument | Error `missing-argument` (there is nothing to recommend without a change). |
| Complexity confirmation | Assess and record the level; no confirmation. |
| Deep questioning rounds | Decision log (Step 3): every question answered with its recommended option. |
| Frame `Confidence: LOW` | Plan with the risk acknowledged (Open Risks + warning). |
| Choice between implementation approaches | Pick the approach best supported by codebase patterns; record the runner-up. |
| Phase outline approval | Self-review checklist (Step 6) instead. |
| Review / iterate with the user | None. A plan review (`/10a-plan-review`) can trigger a revision run (Step 0). |

Every run ends with a result line so the calling orchestrator can branch on the outcome.

## Result line

The last lines of output are always one of:

```
RESULT: planned <change-id> (complexity: <LOW|MEDIUM|HIGH>, phases: <N>, decisions: <D>, low-confidence: <L>, warnings: <W>)
NEXT: /10a-plan-review <change-id>
```

```
RESULT: skipped already-planned <change-id>
NEXT: /10a-plan-review <change-id>
```

```
RESULT: blocked <reason-code> <change-id>
RESULT: error <reason-code> <change-id>
```

`blocked` / `error` = no plan written. When the change-id could not be determined, use `-`.

## Step 0: Resolve the change and the run mode

### 0.1 Argument

Accepted forms: `/10a-plan <change-id>`, `/10a-plan @context/changes/<change-id>/` or a path to any file inside a change folder (`frame.md`, `research.md`, `plan.md`), optionally followed by freeform intent text.

- Strip a leading `@` and a trailing `/`. If the token is a path, the `<change-id>` is the folder name under `context/changes/`.
- Text after the first token is **intent** — a task description, used as a task-definition source (Step 1.1).
- If no argument was provided, print `error: /10a-plan requires a change-id or a path inside context/changes/<change-id>/.` then `RESULT: error missing-argument -` and STOP.
- If the resolved path starts with `context/archive/`, print `error: this change is archived. Open a new change with /10a-new instead.` then `RESULT: error archived <change-id>` and STOP.
- If `<change-id>` is not kebab-case (`^[a-z][a-z0-9]*(-[a-z0-9]+)*$`), `RESULT: error not-kebab-case <change-id>` and STOP.

### 0.2 Change folder

If `context/changes/<change-id>/` does not exist:

- If `context/changes/` does not exist, `RESULT: error not-initialized <change-id>` (run `/10a-init`) and STOP.
- Otherwise create the folder and `change.md` exactly as `/10a-new` does (`status: new`, today's dates, `archived_at: null`). Title: the matching roadmap item's Outcome if one exists (Step 1.1), else the intent text condensed to ≤ 80 chars, else the humanized change-id. Notes body: the intent text verbatim, or the hint comment if none.

### 0.3 Run mode

Inspect `context/changes/<change-id>/plan.md`:

- **No plan.md** → mode `new`.
- **plan.md exists and its `## Progress` has any `- [x]`** → implementation has started; never replan in-flight work. Print `error: plan for <change-id> already has completed Progress steps; replanning in-flight work needs a human.` then `RESULT: blocked plan-in-progress <change-id>` and STOP.
- **plan.md exists, no `[x]`, and `reviews/plan-review.md` is newer than plan.md and still needs a revision** — its `Verdict after fixes` is `RETHINK`, or it has findings marked `DEFERRED` or `PENDING` → mode `revise`: the plan gets regenerated to address the review (Step 4 uses the review findings as authoritative input). A review whose fixes were already applied (`Verdict after fixes: SOUND` or `REVISE` with no DEFERRED/PENDING findings) does **not** trigger a revision.
- **Otherwise** → the plan is current. Print `Plan already exists at context/changes/<change-id>/plan.md; nothing to do.` then `RESULT: skipped already-planned <change-id>` and the `NEXT:` line, and STOP.

Keep a `WARNINGS` list for the whole run. Every warning is printed in the final summary, listed in the plan brief, and counted in the result line.

## Step 1: Context gathering

### 1.1 Task definition — sources, in priority order

Read every source that exists FULLY (no `limit`/`offset`), in the main context, before spawning any sub-agent:

1. **Frame brief** — `context/changes/<change-id>/frame.md` (content begins with `# Frame Brief:` or has a `## Reframed` section). Authoritative for problem framing: copy the **Reported Observation** + **Reframed (or Confirmed) Problem Statement** as the task definition; lift **Hypothesis Investigation** and **Narrowing Signals** into Current State Analysis. Do NOT re-investigate the framing. If it says **Confidence: LOW**, add the uncertainty to Open Risks & Assumptions, add a verification step early in Phase 1, and queue the warning `Frame confidence is LOW — plan proceeds with the risk acknowledged.`
2. **Roadmap item** — the item in `context/foundation/roadmap.md` whose `Change ID` equals `<change-id>`. Its Outcome, PRD refs, Prerequisites, Unknowns, and Risk are binding scope input; also read the referenced FR / US / NFR entries in `context/foundation/prd.md`.
   - If the item's `Status` is `blocked`, or it has any Unknown with `Block: yes`, print the blocking Unknowns, then `RESULT: blocked roadmap-item-blocked <change-id>` and STOP. A human resolves the Unknown in the roadmap first.
   - If any Prerequisite item is not `done`, queue the warning `Prerequisite <ID> is not done yet; the plan assumes it lands first.` and list it under Prerequisites in the plan brief.
3. **Research doc** — `context/changes/<change-id>/research.md` (frontmatter has `topic:` and `researcher:`). Its Code References are your codebase grounding — don't re-spawn agents to find the same files; its Architecture Insights feed Current State Analysis.
4. **`change.md`** title and `## Notes`, plus intent text from the argument.
5. **Plan review findings** (revise mode) — authoritative; they override your own earlier decisions. Decisions a human edited in the previous `plan-brief.md` Key Decisions table (marked `Human` in the Source column) are authoritative too.
6. `context/foundation/lessons.md` if present — accepted team rules; treat as binding priors for scope, edge cases, and architecture choices.

If none of sources 1–4 yields a task definition (no frame, no roadmap item, no research topic, empty `change.md` notes, no intent text), print `error: no task definition for <change-id>. Add intent text, a frame, research, or a roadmap item with this Change ID.` then `RESULT: error no-task-definition <change-id>` and STOP.

### 1.2 Research

1. **Spawn initial research sub-agents in parallel** (narrow or skip what research.md already covers):
   - **Explore** agents — find files related to the task, similar implementations, and prior decisions in `context/changes/**/` and `context/archive/**/`.
   - **general-purpose** agents — deeper multi-file analysis of complex systems.
   Each returns file:line references; none may edit files.
2. **Read all files they identify** as relevant, fully, into the main context.
3. **Analyze and verify**: cross-reference the task definition with the actual code; identify discrepancies, assumptions that need verification, and the true scope.

### 1.3 Complexity assessment

Assess **LOW / MEDIUM / HIGH** using the scale below and record it with a 2–3 sentence justification (systems touched, integration points, state, data model changes, unknowns, test surface). No confirmation step.

| Level      | Decisions to make | When |
| ---------- | ----------------- | ---- |
| **LOW**    | 4-6               | Straightforward, clear requirements, established patterns, few unknowns (single-file change, config tweak). |
| **MEDIUM** | 7-10              | Multiple interacting components, real design decisions, edge cases worth deciding (multi-file feature, new API endpoint). |
| **HIGH**   | 11-15             | Cross-cutting concerns, significant unknowns, risk of expensive rework (system redesign, data migration). |

Scale down with upstream artifacts — every artifact is decisions already made:

| Upstream artifacts                       | LOW | MEDIUM | HIGH | What changes |
| ---------------------------------------- | --- | ------ | ---- | ------------ |
| Task only                                | 4–6 | 7–10   | 11–15 | Decide across all relevant categories. |
| + research                               | 3–5 | 5–7    | 8–11 | Skip what research already answers. |
| + frame (or roadmap item)                | 2–3 | 4–6    | 7–9  | `[D]` categories come from the frame / roadmap item. |
| + frame (or roadmap item) + research     | 1–2 | 3–5    | 5–7  | Only `[S]` decisions remain. |

## Step 2: Research & discovery for implementation detail

Answer implementation questions yourself — they were never the user's to decide:

- **Software**: what patterns does the codebase use for similar features; the established error handling / logging / testing approach; reusable components and utilities; architectural constraints.
- **Non-software**: formats and structures used for similar work; constraints from prior decisions, audience, or platform; related content to align with; what worked before.

Spawn parallel sub-agents for distinct aspects (Explore for search, general-purpose for deep analysis; search `context/changes/**/research.md`, `**/plan.md` and the same under `context/archive/` for history). Wait for all of them. Verify surprising results against the actual code before relying on them.

If several implementation approaches are valid, pick the one best supported by existing codebase patterns and lessons; record the runner-up and why it lost as a decision (Step 3).

## Step 3: Decision log (replaces the interview)

Make the number of decisions set in Step 1.3. Each decision is what the interactive version would have asked as a question — it must force a real choice, not confirm the obvious. For every one, build the question exactly as the interactive version would (2–4 concrete options, each `what it does · Strength · Tradeoff`, exactly one marked recommended) and then **take the recommended option**. Pick categories that fit the task's domain (software, content/education, strategy/process, or hybrid). Each category is `[D]` (diagnostic — about the problem) or `[S]` (solution — about how to build it).

**Universal:** Scope boundaries `[D]` · Edge cases / failure modes `[S]` · Success criteria `[D]` · Priority `[D]`

**Software** — MEDIUM+: Data model `[S]` · Error handling `[S]` · Testing approach `[S]` · Performance boundaries `[S]`. HIGH: Architecture `[S]` · State management `[S]` · Security model `[S]` · Migration & rollback `[S]` · Observability `[S]`

**Content / education** — MEDIUM+: Audience & prerequisites `[D]` · Format & medium `[S]` · Narrative arc `[S]` · Examples & exercises `[S]`. HIGH: Curriculum dependencies `[D]` · Assessment strategy `[S]` · Reuse & modularity `[S]` · Distribution & access `[D]`

**Strategy / process** — MEDIUM+: Stakeholders & roles `[D]` · Timeline & milestones `[S]` · Risk identification `[S]` · Resource constraints `[D]`. HIGH: Change management `[S]` · Measurement framework `[D]` · Dependencies & sequencing `[S]` · Communication plan `[S]`

### How each decision is made

- **`[D]` decisions** — first look for the answer in upstream artifacts, in order: previous Key Decisions marked `Human`, frame, roadmap item + PRD refs, research, `change.md` notes / intent. If an artifact answers it, that answer *is* the recommended option; record the artifact as the source, confidence `high`.
- **`[S]` decisions, and `[D]` decisions no artifact answers** — the recommended option is the one grounded in the best available evidence: an existing codebase pattern (cite file:line), a lesson, a frame/research finding, a PRD NFR, or the task definition. When evidence is thin, recommend the most conservative option: smallest scope consistent with the task definition, most reversible, most consistent with existing patterns. Confidence:
  - `high` — an artifact or codebase pattern settles it;
  - `medium` — evidence favors it, alternatives are defensible;
  - `low` — no direct evidence; the conservative default was taken. Queue the warning `Low-confidence decision: <area> = <choice>.`
- A `[D]` decision that was not sourced from an artifact is always also listed under Open Risks & Assumptions as an assumption, so a reviewer sees which parts of the problem definition the plan assumed rather than read.

Never stop to ask, and never leave a decision open: every question gets its recommended option.

**What NOT to decide here:** things already settled upstream (re-deciding erodes the upstream artifact), low-level implementation details the implementer derives from the code, and preferences that don't affect the plan's structure.

## Step 4: Write the plan

Revise mode: before writing, move the existing `plan.md` to the next free `plan-v<N>.md` in the change folder (N from 2; never overwrite), and `plan-brief.md` to the matching `plan-brief-v<N>.md` if present. Queue the warning `Previous plan kept as plan-v<N>.md (revised for review <file>).` Every finding from the review that triggered the revision must be either addressed in the new plan or listed in Open Risks with the reason it was not adopted.

Write `context/changes/<change-id>/plan.md`, then update `change.md`: `status: planned`, `updated: <today>`. Phase blocks contain plain bullets (`- `, not `- [ ]`); the single `## Progress` section at the bottom owns checkbox state — see `references/progress-format.md`.

````markdown
# [Feature/Task Name] Implementation Plan

## Overview

[Brief description of what we're implementing and why]

## Current State Analysis

[What exists now, what's missing, key constraints discovered]

## Desired End State

[A specification of the desired end state after this plan is complete, and how to verify it]

### Key Discoveries:

- [Important finding with file:line reference]
- [Pattern to follow]
- [Constraint to work within]

## What We're NOT Doing

[Explicitly list out-of-scope items to prevent scope creep]

## Implementation Approach

[High-level strategy and reasoning, including why the runner-up approach was not chosen]

## Critical Implementation Details

[OPTIONAL — omit the whole section unless something genuinely surprising or load-bearing applies. Possible headings, each 1-3 sentences: Timing & lifecycle · User experience spec · Performance constraints · State sequencing · Debug & observability. Never fill with templated bullets.]

## Phase 1: [Descriptive Name]

### Overview

[What this phase accomplishes]

### Changes Required:

#### 1. [Component/File Group]

**File**: `path/to/file.ext`

**Intent**: [1-2 sentences naming what this change does and why. The implementer will write the actual code.]

**Contract**: [The interface, signature, schema field, route, file-structure delta, or invariant the change touches. A code snippet appears here ONLY when the change is non-obvious (tricky regex, unusual API call, counterintuitive ordering, workaround, signature other phases depend on). Default: no snippet.]

### Success Criteria:

#### Automated Verification:

- [Command an agent can run, e.g. `npm run typecheck`, `make test-component`]

#### Manual Verification:

- [Check that needs a human, e.g. UI behaviour, real-world performance]

**Implementation Note**: Automated verification gates the next phase. Manual verification items form the human checklist — an interactive implementer pauses for them; an autonomous implementer leaves them unchecked for post-run review. Phase blocks use plain bullets — the `- [ ]` checkboxes live in `## Progress`.

---

## Phase 2: [Descriptive Name]

[Same structure]

---

## Testing Strategy

### Unit Tests:

- [What to test, key edge cases]

### Integration Tests:

- [End-to-end scenarios]

### Manual Testing Steps:

1. [Specific step to verify feature]

## Performance Considerations

[Any performance implications or optimizations needed]

## Migration Notes

[If applicable, how to handle existing data/systems]

## References

- Frame: `context/changes/<change-id>/frame.md` (if present)
- Research: `context/changes/<change-id>/research.md` (if present)
- Roadmap item: `<ID>` in `context/foundation/roadmap.md` (if present)
- Similar implementation: `[file:line]`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: <Phase 1 name>

#### Automated

- [ ] 1.1 <Automated Verification item 1 from Phase 1>

#### Manual

- [ ] 1.2 <Manual Verification item 1 from Phase 1>
````

The Progress section is mechanical — one `### Phase N: <name>` per phase, `#### Automated` / `#### Manual` subsections enumerating every Success Criteria bullet from that phase as `- [ ] <phase>.<index> <title>`. Omit empty subsections.

**Prefer automated verification.** Because the plan will be executed by an agent, turn every check that can be expressed as a command, test, or file assertion into an Automated item. Keep Manual items for what truly needs human eyes.

## Step 5: Write the plan brief

Write `context/changes/<change-id>/plan-brief.md` (≈ 60–90 lines; it is the first thing a reviewer reads — written for someone who was not in any conversation):

```markdown
# [Feature/Task Name] — Plan Brief

> Full plan: `context/changes/<change-id>/plan.md`
> Frame brief: `context/changes/<change-id>/frame.md` (omit line if absent)
> Research: `context/changes/<change-id>/research.md` (omit line if absent)
> Roadmap item: `<ID>: <Outcome>` (omit line if absent)
> Planned autonomously by /10a-plan — no interview. Review "Key Decisions" first.

## What & Why

[2-3 sentences. With a frame, lift the Reframed (or Confirmed) Problem Statement verbatim.]

## Starting Point

[1-2 sentences: what exists today that this plan builds on or changes.]

## Desired End State

[2-3 sentences: the concrete, user-visible outcome.]

## Key Decisions

| Decision | Choice | Why (1 sentence) | Alternatives not taken | Source | Confidence |
| -------- | ------ | ---------------- | ---------------------- | ------ | ---------- |
| [area]   | [choice] | [rationale, with evidence pointer] | [option — why not] | Frame / Research / Roadmap / PRD / Lessons / Review / Human / Plan | high / medium / low |

(Source `Plan` = recommended option taken by this run from codebase evidence or as the conservative default. Every `low` row and every `[D]` row sourced `Plan` is also listed under Open Risks. To override a decision, edit the row, set Source to `Human`, and re-run after a plan review — `Human` rows are kept.)

## Scope

**In scope:** [bullets]

**Out of scope:** [bullets]

## Architecture / Approach

[1 short paragraph or a simple diagram.]

## Phases at a Glance

| Phase     | What it delivers       | Key risk                  |
| --------- | ---------------------- | ------------------------- |
| 1. [Name] | [One-line deliverable] | [Primary risk or concern] |

**Prerequisites:** [What must be true before starting — including roadmap prerequisites not yet done]
**Complexity:** [LOW / MEDIUM / HIGH — one-line justification]

## Open Risks & Assumptions

- [Low-confidence decisions and `[D]` assumptions, each stated plainly]
- [Frame LOW-confidence risk, unmet prerequisites, review findings not adopted]

## Warnings

- [Every entry of WARNINGS, or "None."]

## Success Criteria (Summary)

[2-3 bullets: how we know the plan succeeded, from the user's perspective]
```

## Step 6: Self-review before finishing

Check the written files; fix and rewrite (at most twice) on failure, then block with `RESULT: blocked self-review-failed <change-id>` if still failing:

1. `plan.md` and `plan-brief.md` both exist in the change folder; `change.md` has `status: planned`.
2. Every `## Phase N:` has a matching `### Phase N:` in `## Progress`, every Success Criteria bullet appears exactly once as a `- [ ]` row, indices are unique per phase, and no `[ ]`/`[x]` appears outside `## Progress`.
3. **No open questions in the plan.** No "TBD", "TODO", "to be decided", or unanswered question marks in plan.md. Every gap is a recorded decision (with its recommended option taken).
4. Every `[D]` decision sourced `Plan` also appears under Open Risks & Assumptions.
5. Every roadmap PRD ref (when a roadmap item exists) is covered by at least one phase or explicitly listed in What We're NOT Doing with a reason.
6. Each phase has at least one Automated verification item, unless the phase is genuinely human-only (then say why in the phase Overview).
7. Revise mode: every finding of the triggering review is addressed or listed in Open Risks.

## Step 7: Finish

Print:

```
Plan written:
  Brief:      context/changes/<change-id>/plan-brief.md   (review Key Decisions first)
  Full plan:  context/changes/<change-id>/plan.md
  Complexity: <level> · Phases: <N> · Decisions: <D> (<L> low-confidence)

Warnings (<W>):            ← omit when there are none
  - <warning>

RESULT: planned <change-id> (complexity: <level>, phases: <N>, decisions: <D>, low-confidence: <L>, warnings: <W>)
NEXT: /10a-plan-review <change-id>
```

STOP. Do not invoke the next skill, do not copy anything to the clipboard, and do not commit — the plan files are left in the working tree for the orchestrator (or a `/10a-plan-review` run) to pick up.

## Important guidelines

1. **Be skeptical** — question vague requirements against the code and artifacts; verify, don't assume. If an upstream artifact contradicts the code, trust the code, note the contradiction in Current State Analysis, and queue a warning.
2. **Be thorough** — read every context file completely before planning; research with parallel sub-agents; include specific file:line references; write measurable success criteria with a clear Automated vs Manual split.
3. **Be practical** — incremental, testable phases; consider migration and rollback; include "what we're NOT doing".
4. **Recommended option instead of a question** — the interview is gone, not the rigor. Every question the interactive version would have asked is answered with its recommended option and appears in Key Decisions with its alternatives, source, and confidence. Silent decisions are the failure mode.
5. **Artifacts before assumptions** — `[D]` answers come from artifacts whenever one exists; only then from the conservative recommended default, which is always flagged as an assumption in Open Risks.
6. **No open questions in the final plan** — every gap is a recorded decision.
7. **Describe intent, not implementation** — each change entry separates `**Intent**` (what and why) from `**Contract**` (the interface or invariant it touches). Default to no code snippets; include one only when the change is non-obvious. The implementer derives the code from the file path, the surrounding pattern, and the intent.
8. **Track progress** — when a task-tracking tool is available, create tasks for research areas and mark them done as they complete.

## Common patterns

- **Database changes**: schema/migration → store methods → business logic → API → clients
- **New features**: research patterns → data model → backend → API → UI
- **Refactoring**: document behavior → incremental changes → backwards compatibility → migration

## Sub-agent practices

- Spawn independent research tasks in parallel, each focused on one area with explicit directories, what to extract, and the expected return format (file:line references, no edits).
- Wait for all of them before synthesizing; verify unexpected results with a follow-up or by reading the code yourself.
- Delegate breadth to sub-agents to keep the main context lean; synthesize their findings instead of quoting them.
