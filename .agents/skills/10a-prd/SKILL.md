---
name: 10a-prd
description: >
  Generate context/foundation/prd.md from shape-notes.md (or raw notes) against
  the locked PRD schema. Auto-routes to greenfield (10 sections) or brownfield
  (11 sections) template based on context_type in shape-notes.md or cwd
  auto-detection. Non-interactive: never prompts; thin input and inferred
  context type are recorded as warnings, an existing PRD is archived and
  replaced, and every run ends with a machine-readable result line.
---

# /10a-prd — Generate context/foundation/prd.md (autonomous)

This skill is the second link in the bootstrap chain. For greenfield: `/10m-shape → /10a-prd → /10m-tech-stack-selector → /10a-bootstrapper`. For brownfield: `/10m-shape → /10a-prd → /10m-stack-assess → /10a-health-check`. Its single job: take a shaped notes file and emit a `context/foundation/prd.md` that conforms to the locked PRD schema, routing every gap to `## Open Questions` rather than inventing content.

The skill auto-routes to the correct template based on `context_type` in the input:
- **greenfield** → 10-section PRD template (product built from scratch)
- **brownfield** → 11-section PRD template (delta-change to an existing system)

The skill is a **document generator**, not a discovery facilitator. It NEVER invents domain decisions, business-logic rules, success criteria, or user stories. Anything missing in the input goes verbatim into `## Open Questions` so a human can resolve it later.

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Decisions the interactive version delegated to the user are fixed:

| Situation | Fixed behavior |
|---|---|
| Input file missing | Error; nothing written. |
| No `context_type` in input | Use cwd auto-detection; record a warning. |
| Thin input (score < 2/4) | Generate anyway; record a warning naming each missing signal. |
| `prd.md` already exists | Archive the old file to `context/foundation/archive/`, write the new PRD at `prd.md`. |
| Self-review fails | Block; nothing written. |

Every run ends with a result line (see "Result line") so the calling orchestrator can branch on the outcome.

The locked schema this skill conforms to lives at `references/prd-schema.md` (relative to this SKILL.md). Read it before generating any artifact and re-check the produced file against it before writing to disk.

## Result line

The last lines of output are always one of:

```
RESULT: written <path> (context: <greenfield|brownfield>, score: <N>/4, open-questions: <Q>, blocking: <B>, warnings: <W>)
NEXT: /10m-tech-stack-selector | /10m-stack-assess
```

```
RESULT: blocked <reason-code>
RESULT: error <reason-code>
```

`blocking` = number of `## Open Questions` entries marked `Block: yes`. An orchestrator should treat `blocking > 0` as "PRD needs human resolution before downstream steps are trustworthy". On `blocked` / `error` nothing is written.

## Relationship to other skills

- `/10m-shape` — produces `shape-notes.md`, the canonical input. Always preferred upstream of this skill.
- `/10m-tech-stack-selector` — downstream consumer of `prd.md` for **greenfield**.
- `/10m-stack-assess` — downstream consumer of `prd.md` for **brownfield**.
- `/10m-frame`, `/10a-plan` — unrelated; PRD is a foundation artifact, not a per-change plan.

## Process

Keep a `WARNINGS` list for the whole run. Every warning is printed in the Step 5 summary and counted in the result line.

### Step 1: Locate input

Resolve the input path:

- If an argument was passed (e.g. `/10a-prd @notes/raw.md`), use it verbatim (strip a leading `@` if present).
- Otherwise, default to `context/foundation/shape-notes.md`.

```bash
test -f "<resolved-path>"
```

If the file exists, read it FULLY (no `limit`/`offset`) and proceed to Step 1.5.

If the file does not exist, print:

```
error: no input file at <resolved-path>. Produce shape-notes.md with /10m-shape or pass a notes file path, then re-run /10a-prd.
RESULT: error input-not-found
```

and STOP. Do not prompt or wait for pasted input.

### Step 1.5: Determine context type

1. **If the input has `context_type:` in frontmatter** — use that value directly.
2. **If no `context_type:` in frontmatter** — auto-detect from cwd: check for git history (Tier 1), lockfiles (Tier 2), manifest files (Tier 3), and bonus signals (source dirs, framework configs). Any Tier 1 or Tier 2 hit → brownfield. Tier 3 only → brownfield (ambiguous). No signals → greenfield.

   Use the detected value without confirmation and queue the warning: `context_type not in input; auto-detected as <mode> from <signals found>.` If the detection was Tier-3-only, append ` Detection is ambiguous — verify the PRD template is right.`

Store the resolved `context_type` for use in Steps 2 and 3.

### Step 2: Assess input

Score the input on a 0–4 shaped-vs-thin heuristic. Each signal contributes 1 point:

**Greenfield signals:**

1. **Frontmatter `checkpoint:` block present** — strongest signal that this came from `/10m-shape`. Look for the literal `checkpoint:` key inside a YAML frontmatter fence at the top of the file.
2. **At least one FR-NNN-format requirement** — grep for `^- FR-\d{3}: ` (bulleted line, three-digit zero-padded index, colon-space).
3. **At least one Given/When/Then block** — grep for `\*\*Given\*\*` AND `\*\*When\*\*` AND `\*\*Then\*\*` anywhere in the body.
4. **Explicit business-logic capture** — a `## Business Logic` section exists AND its first non-blank line is a single declarative sentence (heuristic: ≤ 200 chars, ends in `.`, not equal to `# TODO: domain rule — see Open Questions` and not blank/placeholder).

**Brownfield signals** (replace signal 1 when `context_type: brownfield`):

1. **Frontmatter `checkpoint:` block present AND `context_type: brownfield`** — also check for `## Current System` section in the body.
2–4. Same as greenfield.

Print the assessment:

```
Input assessment (heuristic, 4 signals, 1 point each):
  [✓|✗] Frontmatter checkpoint block       — <found|missing>
  [✓|✗] FR-NNN format requirements         — <found N FRs|missing>
  [✓|✗] Given/When/Then user stories       — <found|missing>
  [✓|✗] Explicit one-sentence business rule — <found|missing>

  Score: <N>/4
```

**Score ≥ 2**: proceed to Step 3.

**Score < 2**: do not stop. Queue one warning per missing signal, naming the signal and its consequence for the generated PRD (do NOT write a generic "notes are thin"), e.g. `Thin input (<N>/4): no Given/When/Then user stories — ## User Stories will be TODO.` Then proceed to Step 3 with `score < 2` recorded so later steps expect TODOs.

### Step 3: Generate PRD

Read the schema reference FULLY one more time (`references/prd-schema.md`) to confirm the field list and section names have not drifted.

Build the PRD content **in memory first** (not on disk yet):

#### 3a. Frontmatter

Populate every required frontmatter field per the schema:

- `project` — extract from input frontmatter `project:` if present; otherwise from a Title heading (`# <Project>`); otherwise `# TODO: project — see Open Questions`.
- `version` — `1` for the first PRD. Step 4 bumps this when it replaces an existing PRD.
- `status` — `draft`. Never promote to `reviewed`/`locked`; that's a downstream decision.
- `created` — today's date in `YYYY-MM-DD` (use a shell command like `date +%Y-%m-%d`).
- `context_type` — `greenfield` or `brownfield` (from Step 1.5).
- `product_type` — pull from input if available; otherwise `# TODO: product_type — see Open Questions` (and add an Open Question entry).
- `target_scale`, `timeline_budget` — same rule. If the input has the field, copy it verbatim; if not, emit `# TODO: <field> — see Open Questions` and add a matching Open Question. For brownfield, `timeline_budget` uses `delivery_weeks` instead of `mvp_weeks`.

**Do NOT populate** `team_profile`, `tech_preferences`, or `deployment_constraint` into PRD frontmatter, even when the input notes carry them. Those fields are gathered by the downstream tech-stack-selection (greenfield) or stack-assessment (brownfield) step, not by PRD. If the input has them, list them in the Step 5 summary under "Forward to next step" so they are visibly routed, not silently dropped — but DO NOT emit them in PRD frontmatter.

Field key names are load-bearing per the schema. Field values are not.

#### 3b. Required sections (in schema order)

The section list depends on `context_type`:

**Greenfield (10 sections):**

Emit exactly these 10 `##`-level headings, in this exact order (the schema's section-name contract is what downstream parsers split on):

1. `## Vision & Problem Statement`
2. `## User & Persona`
3. `## Success Criteria` (with `### Primary` / `### Secondary` / `### Guardrails`)
4. `## User Stories`
5. `## Functional Requirements`
6. `## Non-Functional Requirements`
7. `## Business Logic`
8. `## Access Control`
9. `## Non-Goals`
10. `## Open Questions`

**Brownfield (11 sections):**

Emit exactly these 11 `##`-level headings, in this exact order:

1. `## Current System Overview` — what exists now: key architecture, tech stack, user base. This section has no greenfield equivalent; it establishes the baseline that all subsequent sections describe changes against.
2. `## Problem Statement & Motivation` — what's wrong/missing, why now. Delta-framed: focuses on the gap between current state and desired state.
3. `## User & Persona` — who is affected (existing users + new if any). For brownfield, emphasize existing users whose experience changes.
4. `## Success Criteria` (with `### Primary` / `### Secondary` / `### Guardrails`) — how we know the change worked. Guardrails should explicitly include existing behavior that must not regress.
5. `## User Stories` — what changes for the user. Delta-framed: Given/When/Then describes the new behavior, with explicit notes on what was different before.
6. `## Scope of Change` — what's being modified/added/removed. Explicit delta: categorize each item as `new`, `modified`, or `removed`. This replaces the implicit "everything is new" assumption of the greenfield `## Functional Requirements`.
7. `## Constraints & Compatibility` — backward compatibility, data migration, existing integrations, preserved behavior. The brownfield-specific section that makes preservation explicit.
8. `## Business Logic Changes` — domain rule additions/modifications (not full domain model). If the change is infrastructure-only (no domain logic change), state that explicitly.
9. `## Access Control Changes` — permission changes if any. If no changes, state: "No access control changes."
10. `## Non-Goals` — what we're NOT changing. Critical for brownfield: explicitly names existing system aspects that are out of scope.
11. `## Open Questions`

**Do NOT emit** `## Data Model`, `## Data Model Changes`, `## Implementation Decisions`, `## Testing Strategy`, or `## Deployment & CI/CD` sections in either mode — those concerns are not part of the PRD schema. If the input notes carry data-model or implementation content, list it in the Step 5 summary under "Forward to next step" — but DO NOT emit those sections in the PRD.

#### Section content rules (both modes)

For each section:

- **If the input has matching content** — transcribe it faithfully into the section. Preserve the author's wording. Convert formatting only when the schema demands a specific shape (e.g., FR-NNN format, Given/When/Then for user stories, three-subsection Success Criteria). Do not rephrase, summarize, or "improve" the author's words.
- **If the input has partial content** — transcribe what's there, then close with `# TODO: <what's missing> — see Open Questions` inside the section, and add a matching numbered entry under `## Open Questions`.
- **If the input has no matching content** — emit just the heading plus `# TODO: <section name> — see Open Questions`, and add a matching numbered entry under `## Open Questions`.

If `/10m-shape` recorded Socrates blockquotes under FRs, preserve them verbatim — they're load-bearing for downstream review.

If shape-notes.md carried a `## Quality cross-check` block, mirror each gap into `## Open Questions` as a numbered entry naming the missing element and its consequence.

**Brownfield-specific content rules:**

- FRs with `Change: preserved` become explicit preservation items in `## Scope of Change`, not `## Non-Goals`.
- `## Current System Overview` maps from shape-notes' `## Current System` section.
- `## Constraints & Compatibility` maps from shape-notes' `## Constraints & Preserved Behavior` section.
- Delta-framing convention: sections describe what changes, not the full system. "The auth model adds Google OAuth alongside existing email login" — not "The system supports email login and Google OAuth."

**Hard rule — never invent**: if the input does not contain a one-sentence business rule, the `## Business Logic` / `## Business Logic Changes` section MUST read `# TODO: domain rule — see Open Questions` and Open Questions MUST carry "What is the one-sentence business rule? — TBD by user. Block: yes (PRD is hollow until resolved)." Do not write a placeholder rule. Do not "extrapolate" a rule from entity nouns appearing in FRs or User Stories. Running autonomously is NOT a reason to fill gaps — the whole point of this skill is to surface them.

Same rule applies to: success criteria, user stories, FR priorities, NFR targets, access control, non-goals. If it's not in the input, it goes to Open Questions.

#### 3c. Pre-write self-review

Before any disk write, run a self-review pass against the schema's required-sections list AND a content-level lint for technical leak:

**Structural checks:**

1. Parse the in-memory PRD content. Extract every `## ` heading.
2. Compare to the canonical section list for the active `context_type` (10 for greenfield, 11 for brownfield). Verify ALL sections are present, in order, exact spelling. The PRD must NOT contain `## Data Model` or `## Data Model Changes` — those sections were retired.
3. Verify the frontmatter declares all required keys per the schema (`project`, `version`, `status`, `created`, `context_type`, `product_type`, `target_scale`, `timeline_budget`).
4. Verify `## Success Criteria` contains `### Primary`, `### Secondary`, `### Guardrails` subsections (or, if missing, that they're flagged as TODO with corresponding Open Questions entries).

**Content-level lint for technical leak:**

5. Scan all `##`-level section bodies (excluding brownfield `## Current System Overview`, where naming the existing stack is allowed) for tokens that indicate implementation detail has leaked into the PRD. Treat each hit as a leak unless it is part of a verbatim quotation explicitly being routed to Open Questions:

   - **Vendor / hosted-service names**: `OpenRouter`, `Stripe`, `Auth0`, `Supabase`, `Firebase`, `Vercel`, `Cloudflare`, `AWS`, `GCP`, `Azure`, `OpenAI`, `Anthropic`, etc. (any proper-noun product/service).
   - **Schema / ORM notation**: `(FK)`, `nullable`, `_hash`, `_at` column suffixes presented as field lists, `password_hash`, `cascade`, `soft-delete`, `hard-delete`, `migration`, `backfill`.
   - **Runtime location**: `client-side`, `server-side`, `on the edge`, `in the cache`, `in the worker`.
   - **Enforcement mechanism**: `per IP`, `per user-agent`, `token bucket`, `rate-limit per <axis>`.
   - **UI affordance** (when used to state an NFR, not a user story): `spinner`, `progress bar`, `streaming response`, `modal`, `toast`.
   - **Transport / protocol**: `WebSocket`, `gRPC`, `GraphQL`, `REST endpoint`, `webhook`, `SSE`.
   - **Implementation verbs in domain rules**: "the LLM does X", "the SRS library decides Y", "the database stores Z" (naming the component performing the rule, rather than stating the rule).

   Do NOT silently rewrite leaked phrases, and do NOT edit the input notes to remove them.

If any structural OR lint check fails, **abort the write** and report:

```
PRD generation self-review FAILED:

  Structural:
    - Missing section: <name>
    - Out-of-order section: <name> (expected position N, found position M)
    - Missing frontmatter key: <key>
    - Retired section present: <name>

  Technical leak (content lint):
    - <section name>: "<offending phrase>" — <category, e.g. vendor name / schema notation / runtime location>
    - ...

The PRD was NOT written. For structural failures: the schema and the generator
have drifted — reconcile references/prd-schema.md with this skill. For leak
failures: the input notes carry implementation detail that PRD does not own.
Either rewrite the offending phrasings in the input as outside-observable
properties / scope decisions, or move the leaked content into shape-notes'
`## Forward: ...` blocks, then re-run.

RESULT: blocked <schema-drift|technical-leak>
```

Use `schema-drift` if any structural check failed (even if leaks were also found), otherwise `technical-leak`. Then STOP. Do not proceed to Step 4.

If all checks pass, proceed to Step 4 with the validated content in hand.

### Step 4: Write (archive-and-replace on collision)

```bash
test -f context/foundation/prd.md
```

**If the file does not exist**: create `context/foundation/` if needed, write the validated content to `context/foundation/prd.md`, and proceed to Step 5.

**If the file exists**: follow the foundation archive convention (`context/foundation/README.md`): the superseded PRD moves to `context/foundation/archive/`, and the new PRD is written at the original path so downstream skills always read `prd.md`.

1. Read the existing file's frontmatter `version:` as `OLD_VERSION` (if missing or not an integer, treat it as `1`).
2. Compute `ARCHIVED="context/foundation/archive/$(date +%Y-%m-%d)-prd.md"`. If that path already exists, append `-2`, `-3`, … before `.md` until the path is free. Never overwrite an archived file.
3. Create `context/foundation/archive/` if needed and move the old file: prefer `git mv context/foundation/prd.md "$ARCHIVED"` when the file is tracked by git; otherwise `mv`. Confirm the old content is at `$ARCHIVED` before continuing; if it is not, print a diagnostic, then `RESULT: error archive-failed` and STOP.
4. Set the new content's `version:` to `OLD_VERSION + 1` and write it to `context/foundation/prd.md`.
5. Queue the warning: `Existing prd.md (version <OLD_VERSION>) archived to <ARCHIVED>; new PRD written as version <OLD_VERSION + 1>.`

Leave any existing `prd-vN.md` files (from interactive runs) untouched.

If any write fails, print a diagnostic, then `RESULT: error write-failed` and STOP.

This skill does not commit. The written (and archived) files are left in the working tree for the orchestrator to commit.

### Step 5: Summary and result

Print:

```
═══════════════════════════════════════════════════════════
  PRD GENERATED
═══════════════════════════════════════════════════════════

  Project:          [project from frontmatter]
  Context type:     [greenfield | brownfield]
  Path:             context/foundation/prd.md
  Version:          [N]
  Archived:         [<ARCHIVED path> | —]
  Input score:      [N]/4
  Schema sections:  [10 / 10 | 11 / 11] present
  Frontmatter:      <K populated, M as TODO>  (8 keys total)
  Open Questions:   <count> entries (<B> blocking)

  Sections fully populated from input:
    - <list of section names with non-trivial content>

  Sections marked TODO (see Open Questions):
    - <list of section names with TODO placeholders>

  Warnings (<W>):
    - <warning 1>
    - ...

  Forward to next step (not in PRD):
    • [one-line summary per detected item]

═══════════════════════════════════════════════════════════
```

Omit the `Warnings` block when `WARNINGS` is empty, and the `Forward to next step` block when the input carried no tech-stack preferences, implementation notes, deploy hints, or data-model content.

Then print the result and next-step lines:

- **Greenfield**: `NEXT: /10m-tech-stack-selector` — it picks up team composition, language preferences, technology avoid-list, deployment target, and CI/CD pipeline shape.
- **Brownfield**: `NEXT: /10m-stack-assess` — it evaluates the existing stack against agent-friendly quality gates; `/10a-health-check` follows it.

```
RESULT: written context/foundation/prd.md (context: <mode>, score: <N>/4, open-questions: <Q>, blocking: <B>, warnings: <W>)
NEXT: <next command>
```

STOP. Do not invoke the next skill.

## Critical guardrails

1. **Generator, not author.** This skill writes whole files from inputs that were already shaped. It does not invent business logic, success criteria, user stories, or FR priorities — autonomy does not change this. Missing content goes to `## Open Questions` verbatim. The PRD's `## Business Logic` section is the single most-policed area: if there is no one-sentence rule in the input, the section reads `# TODO: domain rule — see Open Questions`. No exceptions.

2. **Schema is the contract.** `references/prd-schema.md` defines frontmatter keys, section names, and section order. Re-read it at every invocation. Re-validate the in-memory PRD against it in Step 3c before writing.

3. **Stack openness is binding — and broader than just stack names.** The forbidden vocabulary in a generated PRD covers seven categories, not just frameworks:

   - **Frameworks, databases, hosting platforms, specific libraries**.
   - **Vendor / hosted-service names** — OpenRouter, Stripe, Auth0, Supabase, Firebase, Vercel, Cloudflare, AWS/GCP/Azure, OpenAI, Anthropic, and any other proper-noun product or service.
   - **Schema / ORM notation** — field-level lists, `(FK)`, `nullable`, `_hash` columns, `password_hash`, `cascade-delete`, `soft-delete`, `hard-delete`, `migration`, `backfill`.
   - **Runtime location** — `client-side`, `server-side`, `on the edge`, `in the cache`, `in the worker`.
   - **Enforcement mechanism** — `per IP`, `per user-agent`, `token bucket`, `rate-limit per <axis>`.
   - **UI affordance in NFRs** — `spinner`, `progress bar`, `streaming response`, `modal`, `toast`.
   - **Transport / protocol** — `WebSocket`, `gRPC`, `GraphQL`, `REST endpoint`, `webhook`, `SSE`.

   PRD frontmatter is product-level only (`product_type`, `target_scale`, `timeline_budget` + metadata); language family, frameworks, deployment, team profile, and any technology avoid-list belong to the downstream step. Exception: brownfield `## Current System Overview` may name the existing stack and vendors since it describes the current state. Step 3c's content lint enforces this guardrail mechanically.

4. **Collisions preserve history.** An existing `prd.md` is always archived before replacement, never overwritten in place, and an archived file is never overwritten.

5. **Self-review blocks on drift.** If the in-memory PRD is missing a section, has a misordered section, lacks a frontmatter key, or leaks technical vocabulary, the write is BLOCKED — not patched up silently.

6. **Universal language only.** No 10xDevs / cohort / certification references in any output or any artifact written to disk. The skill is a generic PRD generator.

7. **Never prompt, never chain.** The skill never asks for input. The next step is reported on the `NEXT:` line, not invoked; the orchestrator decides whether to run it (and should consider `blocking > 0` before doing so).

## Notes

- This is a **document generator** skill. Output is `context/foundation/prd.md` (plus an archived copy of the previous PRD when one existed), period.
- The schema reference (`references/prd-schema.md`) is the single source of truth. Any field name, section name, or frontmatter key referenced in this body MUST exist in the schema doc — if it doesn't, fix the schema doc first.
- The thin-input heuristic (Step 2) is intentionally conservative; in this autonomous version it only produces warnings, so the `score` in the result line is the signal an orchestrator should use.
- The `# TODO: <field-name> — see Open Questions` pattern is load-bearing. Downstream tooling (review skills, `/10m-tech-stack-selector` / `/10m-stack-assess`) can grep for `^# TODO: ` to count unresolved gaps and decide whether the PRD is review-ready.
