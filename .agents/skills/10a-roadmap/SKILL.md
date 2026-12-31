---
name: 10a-roadmap
description: >
  Generate context/foundation/roadmap.md from a PRD as an ordered set of
  vertical, end-to-end slices. Use AFTER /10a-prd (and after the tech-stack
  selection / bootstrap step, when applicable). Non-interactive: never
  prompts; the auto-researched baseline is used as-is, framing anchors take
  the evidence-backed Recommend and are recorded with their alternatives, an
  existing roadmap is archived and replaced, and every run ends with a
  machine-readable result line and the next change to plan.
---

# /10a-roadmap — Generate context/foundation/roadmap.md from a PRD (autonomous)

This skill is the bridge between **product** (PRD) and **per-change planning** (`/10a-plan`). Its single job: read a PRD, auto-probe the codebase baseline, **infer a decisive sequencing proposal** (main goal, north-star slice, investment areas, top blocker), surface only the genuine uncertainty the PRD can't resolve, and emit a `context/foundation/roadmap.md` that lists vertical, user-visible slices in dependency order — ready to feed into `/10a-plan <change-id>`.

**Posture: opinionated recommender, no interview.** This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. It acts as a senior tech-lead who has read the PRD, probed the codebase, and commits to the evidence-backed recommendation for each load-bearing framing call — then makes those calls **reviewable after the fact**: every anchor's chosen value, the artifact quote that grounds it, the reasonable alternatives that were not taken, and a confidence level land in the roadmap's `## Framing decisions` section. Low-confidence calls are also surfaced as warnings. Decisions the interactive version delegated to the user are fixed:

| Situation | Fixed behavior |
|---|---|
| PRD file missing | Error; nothing written. |
| Thin PRD (readiness < 3/4) | Generate anyway; record a warning per missing signal; hollow areas surface as blocked slices. |
| Baseline confirmation | Use the auto-researched baseline as-is, marked "auto-researched, not human-confirmed". |
| Framing anchors (`main_goal`, `north_star`, `top_blocker`) | Take the Recommend; record alternatives + confidence in `## Framing decisions`; warn on low confidence. |
| Custom MVP shape | No follow-ups; mark affected anchors low-confidence and warn. |
| `roadmap.md` already exists | Archive the old file to `context/foundation/archive/`, write the new roadmap at `roadmap.md`. |
| Self-review fails | Block; nothing written. |

Every run ends with a result line (see "Result line") so the calling orchestrator can branch on the outcome.

The one failure mode to avoid is **false confidence**: silently deciding load-bearing framing without leaving a trace a human can review and override. Recording the decision, its evidence, and its alternatives is mandatory, not decorative.

It is a **decomposition + sequencing** skill, not a low-level planner. It NEVER picks frameworks, file paths, schemas, libraries, or implementation details — those belong to `/10a-plan`. It NEVER assigns time estimates, t-shirt sizes, points, or human-calendar dates — agentic execution is non-linear and time-budgeted estimates would lie. What it DOES is: name the slices, sequence them by dependency and by stated goal, surface what's blocking, and route open questions where they can be resolved.

The skill is **AI-native** in four concrete ways: (1) it expresses ordering as a dependency graph, not a calendar; (2) it marks slices that can be executed in parallel by separate agent runs; (3) it pushes "blocking unknowns" up where a human can resolve them, instead of letting them silently slip into implementation; (4) it inventories the existing codebase with subagents instead of asking what's already in place.

## Result line

The last lines of output are always one of:

```
RESULT: written context/foundation/roadmap.md (readiness: <N>/4, foundations: <F>, slices: <S>, ready: <R>, blocked: <K>, low-confidence: <L>, warnings: <W>)
NEXT: /10a-plan <change-id>
```

```
RESULT: written context/foundation/roadmap.md (...same fields...)
NEXT: none — resolve: <highest-leverage question> (unblocks: <IDs>)
```

```
RESULT: blocked self-review-failed
RESULT: error <reason-code>
```

`low-confidence` = number of framing anchors recorded with confidence `low`. On `blocked` / `error` nothing is written.

## When to use

`context/foundation/prd.md` exists and the workflow needs to know what to build first / in what order — typically right after `/10a-prd`, after bootstrap, or when the orchestrator needs the next change to plan. A hollow PRD does not stop the skill, but it produces a roadmap with many blocked slices; the `readiness` score and `blocked` count in the result line tell the orchestrator so. For a *single* change in detail, use `/10a-plan` instead.

## Relationship to other skills

- `/10m-shape` and `/10a-prd` — produce the upstream PRD this skill consumes. If `shape-notes.md` carries a `## Forward: technical-roadmap` block (where shape parks roadmap-bound content), this skill lifts it.
- `/10m-tech-stack-selector` — runs between `/10a-prd` and this skill in the bootstrap chain. If `context/foundation/tech-stack.md` exists, this skill reads it as input to derive `## Foundations` (auth scaffold, deploy skeleton, observability — anything the tech-stack-selection step implied) and to short-circuit baseline probes for layers already declared.
- `/10a-plan` — downstream consumer. The orchestrator takes the `NEXT:` item (or another roadmap item) and invokes `/10a-plan <change-id>`; that skill creates the change folder and produces a detailed plan. The roadmap does NOT pre-create change folders; one slice can spawn multiple changes when `/10a-plan` discovers that the item is still too broad.
- `/10a-implement` — further downstream. The intermediate lifecycle states (`status: planning`, `in-progress`) are defined here but **not yet wired** in `/10a-plan` and `/10a-implement`; today this skill writes only `proposed` / `ready` / `blocked`. Future work will wire the intermediate states.
- `/10a-archive` — closes the loop at the end. When a change whose `Change ID` matches a roadmap item is archived, `/10a-archive` flips that item's `Status` to `done` (in `## At a glance` and in the item's body block) and appends an entry to `## Done`. This skill never pre-populates `## Done`; `/10a-archive` is its sole writer.
- `/10m-frame`, `/10x-research` — orthogonal. They operate on a single change, not the roadmap.

## Initial Response

When this skill is invoked:

1. **If a path argument was provided** (e.g. `/10a-roadmap @path/to/prd.md`), capture it as the PRD path. Proceed to Step 1.
2. **If no argument was provided**, default the PRD path to `context/foundation/prd.md` and proceed to Step 1.

Keep a `WARNINGS` list for the whole run. Every warning is printed in the Step 10 summary and counted in the result line.

## Parallel baseline research — host-agnostic

Whenever the procedure says to use subagents or run parallel probes, use whichever background research / task-spawn tool the host exposes. Known equivalents (non-exhaustive):

- your AI coding assistant → Spawning an Explore/general-purpose subagent
- Cursor → background agents / delegated tasks
- OpenAI Codex → task delegation tools where available
- Other harnesses → look for any tool that spawns an isolated agent with its own context window and returns a summary.

**Self-discovery rule.** Before Step 4, check whether such a tool exists. If it does, fan out the baseline probes in one batched call. If it does not, run the same probes sequentially in the main context. Either path must return the same baseline summary shape with file evidence.

## Process

### Step 1: Locate and read PRD

Resolve the input path:

- If an argument was passed, use it verbatim (strip a leading `@` if present).
- Otherwise default to `context/foundation/prd.md`.

If the file exists, **read it FULLY** (no `limit`/`offset`).

If it does not exist, print:

```
error: no PRD at <resolved-path>. Produce it with /10a-prd or pass a PRD path, then re-run /10a-roadmap.
RESULT: error prd-not-found
```

and STOP. Do not prompt or wait for a path.

### Step 2: Read supplementary inputs (best effort)

Read these if they exist; otherwise note their absence and continue:

- `context/foundation/shape-notes.md` — look for a `## Forward: technical-roadmap` section. If present, lift its bullets verbatim as candidate roadmap inputs (the user already parked them there during shaping).
- `context/foundation/tech-stack.md` — informs the `## Foundations` section AND short-circuits baseline probes (a layer already declared here is reported as "per tech-stack.md" without re-probing).
- `context/foundation/roadmap.md` — if it already exists, hold it for Step 6i (carry-over of completed work) and Step 9 (archive-and-replace). Do NOT mutate it yet. Also collect **human overrides** from it: any `## Framing decisions` entry with `confidence: human`, and any `## Baseline` line ending in `(human)`. These are binding inputs — Step 4 skips probing an overridden layer and Step 5 keeps an overridden anchor's value (and its alternatives text) instead of re-deciding it.
- `context/foundation/lessons.md` — if present, scan for any rules that touch ordering or readiness (e.g., "always ship the riskiest slice first"). Treat as priors, not gospel.

### Step 3: PRD readiness check

Before generating, score the PRD on a 0–4 readiness heuristic. Each signal contributes 1 point:

1. **Vision & Problem Statement is non-trivial** — section exists, contains ≥ 2 sentences, does NOT contain `# TODO`.
2. **At least one populated user story** — `### US-NN:` heading exists with a Given/When/Then block beneath it (not `# TODO`).
3. **At least one `must-have` FR** — line matching `^- FR-\d{3}: .* (P|p)riority: must-have$` exists.
4. **Business Logic populated** — `## Business Logic` section's first non-blank line is a declarative sentence (not `# TODO: domain rule`).

Document the heuristic explicitly in the conversation:

```
PRD readiness check (heuristic, 4 signals, 1 point each):
  [✓|✗] Vision & Problem Statement non-trivial
  [✓|✗] ≥ 1 populated user story
  [✓|✗] ≥ 1 must-have FR
  [✓|✗] Business Logic populated

  Score: <N>/4
  Open Questions in PRD: <count>
```

**Score ≥ 3**: PRD is roadmap-ready; proceed to Step 4.

**Score < 3**: do not stop. Queue one warning per missing signal, naming the signal and its consequence for the roadmap (NOT a generic "your PRD is thin"), e.g. `Thin PRD (<N>/4): Business Logic not populated — slices depending on the domain rule will be blocked.` Continue with the score recorded so Step 6 can flag thin areas: hollow areas surface as slices with `Status: blocked` whose first Unknown is the PRD gap.

### Step 4: Auto-research baseline

The "what's already in place" assessment shouldn't fall on the user — the codebase is the source of truth. Use the selected background research / task-spawn tool, if available, to inventory each layer in parallel. If no such tool exists, run the same probes sequentially in the main context. Each probe returns a one-paragraph verdict: **present** (with file evidence), **absent**, or **partial** (scaffold exists but not wired). The inventory feeds Foundations directly — there is no confirmation step.

**Layers to probe** (skip a layer if `tech-stack.md` already names that layer's choice — report "per tech-stack.md: <choice>" instead of probing; skip a layer carried over from the existing roadmap with a `(human)` mark — keep that line verbatim):

| Layer | What the probe looks for |
|---|---|
| Frontend | UI framework, build tooling, routing, component libraries — `package.json` deps, framework config files |
| Backend / API | Server framework, API routes, request handlers — entrypoints, route files, controllers |
| Data | DB driver, ORM/query builder, schema/migration tooling, seeded data — schema files, migration directories |
| Auth | Auth provider integration, session/token handling, auth middleware — auth config, middleware files |
| Deploy / infra | Hosting target, container config, CI/CD workflows, infra-as-code — `Dockerfile`, `.github/workflows`, deploy YAML |
| Observability | Logging library, error tracking, metrics, dashboards — sentry/datadog/otel imports, log middleware |

**Run all probes in one batched delegation when the host supports it.** Each prompt is short and self-contained; delegated agents return only a paragraph each, so the main context stays small. Example for Auth:

> Inventory the auth/identity layer of this codebase. Report in under 100 words: (1) is there an auth provider integration? Name it. (2) Are there session/token issuing or verification code paths? Cite a file:line. (3) Is there route-level auth middleware? Cite. If a layer is absent, say "absent" — don't speculate. Don't suggest changes. Don't write or edit files.

Adapt the same template per layer. Always require: present/absent/partial verdict, ≤ 100 words, file evidence when present, no speculation, no edits.

After all probes return, print a one-screen baseline summary:

```
Codebase baseline (auto-researched, not human-confirmed):

  Frontend:      <present | absent | partial> — <one line, with file pointer>
  Backend/API:   <…>
  Data:          <…>
  Auth:          <…>
  Deploy/infra:  <…>
  Observability: <…>
```

Use it as-is. A verdict without file evidence for `present`, or a probe that failed / returned an unclear answer, is recorded as `partial` with the note `(unverified)` and queues the warning `Baseline <layer>: probe inconclusive, recorded as partial.` — never guess `present`.

The baseline feeds Step 6a (Foundations) directly: **present** layers → Foundations skips them; **absent** or **partial** → Foundations slot opens. It also feeds the roadmap's `## Baseline` section verbatim.

### Step 5: Auto-framing — decide 3 anchors, record evidence and alternatives

The PRD captures the **product**. The baseline (Step 4) captures **what already exists**. This step produces the roadmap's framing — `main_goal`, `north_star`, investment areas, `top_blocker` — **without asking anyone**. For each of the three anchors, the skill derives one evidence-backed **Recommend** plus the reasonable alternatives, commits to the Recommend, and records the whole decision (value, quote, alternatives, confidence) for the roadmap's `## Framing decisions` section so a human can review and override later by editing the file and re-running.

If `shape-notes.md` carried a `## Forward: technical-roadmap` block, lift it as a strong prior — feed it into the Recommend.

**5a. Infer recommendations and the alternatives that are actually reasonable.**

For each anchor below, derive *both* the Recommend AND the alternatives — grounded in specific quotes from PRD frontmatter / `## Vision` / `## Success Criteria` / `## NFRs` / `## Open Questions` / baseline / `tech-stack.md`. An alternative is "reasonable" only if a real signal in the artifacts supports it OR it is a common, defensible default for the product shape. **Do not list strawmen.** If only one value is plausible, record that no reasonable alternative exists.

- **`main_goal`** — pick from `market-feedback` | `quality` | `low-complexity` | `speed` | `learn` | `other`. Signals: `timeline_budget` (tight → speed or low-complexity), `target_scale` (small → low-complexity; mass-market → quality), Success Criteria phrasing ("learn from real users" → market-feedback; "validate the riskiest assumption" → market-feedback; "no incidents at launch" → quality), Vision tone (exploratory hobby → learn; hard deadline → speed). Alternatives are *adjacent* values that the same evidence could reasonably support — e.g., `market-feedback` and `speed` often coexist when the PRD says "ship to learn fast".

- **`north_star`** — the smallest end-to-end user-visible flow that, if shipped first, proves the core hypothesis of the PRD's Vision. Usually traces to a high-priority US-NN AND the primary Success Criterion. Reasonable alternatives are *other* candidate slices that also trace to the primary Success Criterion or to a high-priority US-NN, with fewer Prerequisites or with different sequencing consequences. Record at most two alternatives.

- **`top_blocker`** — pick from `skills` | `capacity` | `time` | `decisions` | `external` | `motivation` | `none`. Signals: ≥ 3 unresolved PRD `## Open Questions` → `decisions`; ambitious scope vs `timeline_budget` mismatch → `time` or `capacity`; vendor dependency named in PRD that's not yet contracted → `external`; tech-stack lists a layer the team has never shipped → `skills`; none fire → `none`. Reasonable alternatives are *adjacent* blocker types that fire on similar signals — e.g., `time` and `capacity` often both fire on scope-vs-deadline tension. (`motivation` is never inferred without an explicit artifact statement.)

- **Investment areas** (derived in 5d) — for each of `frontend`, `backend`, `data`, `infra`: decide `invest deeply` vs `go simple`. Signals: PRD NFRs that gate launch in a layer (privacy / latency / correctness → invest there), baseline gaps that map to PRD must-haves (auth absent + multi-user must-have → invest in auth), Open Questions concentrated in one layer (decisions unresolved there → invest), and the chosen `main_goal` (`quality` boosts privacy/observability layers; `learn` boosts the unfamiliar layer; `speed` / `low-complexity` keeps everything simple by default). Do NOT promote a layer to "invest" without naming the PRD/baseline/main_goal signal.

**5b. Decide each anchor and assign a confidence.**

For each anchor, choose the Recommend and assign confidence (an anchor carried over with `confidence: human` from Step 2 is not re-decided):

- **`human`** — set only by a person editing the roadmap; carried over verbatim.
- **`high`** — the PRD frontmatter or Success Criteria *literally states* the value (e.g., `timeline_budget: "1 week to ship"` plus Vision stating "we need to launch before X" → `main_goal: speed`), or no reasonable alternative exists.
- **`medium`** — the Recommend is grounded in a quoted artifact line, and reasonable alternatives exist but have weaker signal.
- **`low`** — no artifact quote grounds the Recommend, or alternatives have equal-weight signal, or the custom-MVP exception (5e) applies.

Tie-break when signals are equal: prefer the value whose sequencing consequence is easiest to reverse — for `main_goal`, the earlier value in the list above; for `north_star`, the candidate with fewer Prerequisites; for `top_blocker`, `decisions` if any PRD Open Question is `Block: yes`, otherwise the earlier value in the list above.

For every anchor with confidence `low`, queue the warning: `Framing <anchor> = <value> chosen with low confidence: <one-line reason>. Review ## Framing decisions.`

Never stall: every anchor gets a value.

**5c. Record the decisions.**

Build the `## Framing decisions` section content (see Step 7 template) with one entry per anchor: chosen value, confidence, grounding quote (or `no direct quote` for low confidence), and each alternative with its one-line "reasonable when … ; you'd pick this when …" clause. Alternatives without a "why" clause are strawmen and must be removed.

**5d. Derive investment areas.**

Derive investment areas from: (1) the chosen `main_goal`, (2) PRD NFRs gating launch in a layer, (3) baseline gaps mapped to must-have FRs, (4) Open-Question concentration. Record them as the fourth entry in `## Framing decisions`, each "invest deeply" layer with its signal.

**5e. Custom-MVP-shape exception.**

A "custom MVP shape" is a product that doesn't map onto a familiar pattern: not a SaaS dashboard, not a CRUD app, not a content platform, not an obvious AI-wrapper, not a marketing site. Signals: PRD `## Vision` describes a novel interaction or domain; `## User Stories` don't cluster around a familiar entity (create/read/update/delete a `<thing>`); `tech-stack.md` declares non-obvious tooling (game engines, hardware bridges, specialized runtimes, novel agent shapes); wording emphasizes a new mechanic, not a known pattern.

When the PRD looks custom-shaped: there are no follow-up exchanges. Instead, set `north_star` and any derived "invest deeply" area to confidence `low` (unless 5b's `high` criteria literally apply), state in `## Framing decisions` that the product does not fit a familiar MVP pattern so the Recommends are weaker than usual, and queue the warning `Custom MVP shape detected — framing Recommends are weak; human review of ## Framing decisions recommended.`

**5f. Language guardrails.**

- Write `## Framing decisions` prose in the PRD's language (Polish PRD → Polish prose); keep section headings, field labels, and enum values (`main_goal`, `speed`, …) in English since they are the contract.
- Translate skill-internal jargon to plain product language in the prose.
- Quotes earn their place: a citation must be followed by why it matters for *this* anchor, or dropped.

Print a short framing summary to the output (anchor → value, confidence) before proceeding. No question, no wait.

### Step 6: Decompose and sequence

This step is where the skill earns its keep. Build the roadmap content **in memory** (not on disk yet).

**6a. Identify Foundations.** A foundation is a cross-cutting prerequisite that has no user-visible outcome on its own but unblocks named vertical slices, reduces a named blocking unknown, or creates verification infrastructure required by a named slice. It is an enabler contract, not permission to roadmap horizontally. Sources:

- `tech-stack.md` decisions that imply scaffolding work (auth provider → auth scaffold; chosen deploy target → deploy skeleton; chosen monitoring → observability baseline).
- PRD `## Non-Functional Requirements` that need infrastructure (e.g., NFR "p95 < 800ms" implies basic perf instrumentation).
- PRD `## Access Control` if it's anything beyond "single user, no auth".
- **Step 4 baseline** — anything reported as **absent** or **partial** is a Foundations candidate. Anything reported as **present** is skipped (and noted in `## Baseline`).
- **Step 5 investment areas** — "invest deeply" picks promote a foundation to its own explicit slice (e.g., "data layer — invest deeply" + absent baseline → F-NN explicit data-design foundation, not just an implicit migration step).

Don't invent foundations the PRD doesn't imply (no "set up Storybook" unless something forces it). Do not create a generic "data layer", "API layer", "UI layer", or "auth system" foundation unless you can name the downstream `S-NN` item it unlocks, the blocking unknown it reduces, or the verification path it enables.

**Foundation scope cap.** A Foundation must be the smallest cross-cutting enabler that lets a named vertical slice proceed. It may establish a minimal contract, scaffold, policy, or verification path; it must NOT complete an entire architectural layer ahead of user-facing work. If a foundation's Outcome sounds like "the data layer/API/UI/auth is complete", split it or fold the minimum needed work into the first `S-NN` slice that consumes it. The test: after the Foundation lands, at least one downstream `S-NN` should still integrate and exercise that layer through a real user capability.

**Progressive disclosure rule.** Prefer introducing technical elements at the moment the first user-facing slice needs them. A foundation is justified only when postponing it would make the first vertical slice unplannable, unsafe, or unverifiable. "We'll need this layer eventually" is not enough.

Foundation IDs are `F-NN` (zero-padded two-digit, starting at `F-01`).

**6b. Decompose the user-facing surface into slices.** Walk the PRD's `## User Stories` and `## Functional Requirements`. Group them into vertical, end-to-end slices where each slice:

- Delivers a **single user-visible capability** stated as "user can …".
- Touches every layer needed to make that capability real (data + logic + interface), top to bottom.
- Is small enough that one `/10a-plan` invocation produces a tractable plan, but big enough that the slice is meaningful on its own (a slice is generally one US-NN, occasionally two when they're tightly coupled — e.g., "create" and "list" of the same entity).

Do NOT slice horizontally ("the database slice", "the API slice", "the UI slice"). Horizontal slices are the anti-pattern this skill exists to prevent. The default decomposition is vertical-first: each user-facing slice should produce a usable capability that an agent can implement and verify end-to-end. Horizontal work is allowed only as a named Foundation with an explicit downstream reason.

Slice IDs are `S-NN` (zero-padded two-digit, starting at `S-01`).

Each `F-NN` and `S-NN` also gets a stable **Change ID** in kebab-case. The Change ID is the bridge into `/10a-plan` and, later, a backlog item in Jira/Linear. Prefer concise, outcome-oriented names such as `first-gated-generation`, `minimal-auth-for-generation`, or `srs-review-session`.

**Slice granularity and balance.** Roadmap slices should be roughly comparable in planning effort and conceptual weight, even though they do not carry estimates. Avoid one slice that absorbs most of the PRD while later slices are tiny polish items. If one candidate slice references many must-have FRs or multiple unrelated user stories, split it along user-visible outcomes, workflow phases, personas, or risk boundaries until each `S-NN` is something one `/10a-plan <change-id>` can reason about coherently.

Use these split triggers:

- A slice covers more than one primary user action (e.g., "import, edit, share, and report").
- A slice combines setup, core workflow, and administration in one item.
- A slice satisfies most of the must-have FRs while other slices have only one minor FR each.
- A slice's Risk line contains more than one independent risk.
- A slice needs unrelated unknowns owned by different people or layers.

Do NOT split by layer to fix size. Split by narrower vertical outcomes. For example, replace "complete recipe system" with "user can save the first recipe", "user can search saved recipes", and "user can share a recipe" — not "recipe schema", "recipe API", and "recipe UI".

**6c. Build the dependency graph.** For each item, identify Prerequisites:

- **Other foundation IDs** the slice needs in place (e.g., S-03 needs F-01 auth).
- **Other slice IDs** whose data or capabilities this slice consumes (e.g., S-04 "rate a recipe" depends on S-03 "see recipes").
- **External state** (e.g., "a seeded ingredient table"). Concrete, not vague.

For every foundation, also identify **Unlocks**:

- one or more downstream `S-NN` vertical slices the foundation directly enables, OR
- one or more blocking Unknowns it reduces, OR
- one or more named verification paths required by a downstream slice.

If a foundation has no clear Unlocks, remove it or fold the work into the first vertical slice that needs it.

Then for each item, derive **Parallel with** — the slices whose Prerequisites are a subset or sibling of this slice's Prerequisites and which don't depend on it. AI agents can fan out across these. If two slices share zero dependencies and neither blocks the other, they're parallel. When the #1 blocker (Step 5) is **capacity**, be especially generous in computing parallel-with — it's the user's most actionable lever.

**6d. Topological sort, biased by main goal.** Foundations first (in dep order among themselves), then slices in dep order. Place the **north star** slice as early as its Prerequisites allow — don't defer it for symmetric ordering. Then bias ties by main goal (Step 5):

- **Market feedback** → ties broken in favor of the slice that surfaces the riskiest assumption (often integration or domain logic). Surfacing risk early matters more than maximizing demo value of slice 1.
- **Quality / craft** → Foundations sequenced more eagerly; observability and access-control foundations are NOT deferred behind user-facing slices.
- **Low complexity / quick win** → ties broken in favor of the smallest viable slice; aggressive Parking.
- **Speed to launch** → strict must-have path first; non-essentials get Parked, not sequenced late.
- **Learn the tech / explore** → ties broken in favor of slices that exercise unfamiliar tech earliest; learning value counts as user value here.

If `## Open Roadmap Questions` includes a sequencing-relevant decision (e.g., "do we ship for mobile first?"), do NOT pick a sequence that prejudges the answer — leave the affected slices as `Status: blocked` until the question resolves.

**6e. Identify blocking unknowns.** For each slice, list:

- **Blockers** (external, pending) — vendor approval, design asset, stakeholder decision. If none, write `—`. A Step 5 `top_blocker: external` decision feeds these.
- **Unknowns** (questions to research) — things the roadmap can't answer that `/10a-plan` shouldn't try to either. Each unknown carries: question, owner, blocking-status (yes/no — is planning blocked until this resolves?). A Step 5 `top_blocker: decisions` decision feeds these.

A slice with `Status: blocked` exists when at least one Unknown has `Block: yes`. The roadmap's job is to surface these so a human can resolve them before `/10a-plan` is wasted on a slice that can't be planned. Never resolve a blocking unknown by guessing — autonomy does not change this.

**6f. Generate `## Open Roadmap Questions`.** Two sources:

- PRD's `## Open Questions` — copy verbatim, renumber if needed. These are still open.
- New questions surfaced during Step 5 that span multiple slices ("should we actually ship for mobile?").

Per-slice unknowns stay in the slice; cross-cutting ones live here.

**6g. Generate `## Parked`.** Lift PRD's `## Non-Goals`. Also append anything Step 5 surfaced as deferred — particularly when the main goal is **speed to launch** or the #1 blocker is **time/capacity**, this section grows. Each entry: one-line item, one-line rationale.

**6h. Derive `## Streams` (navigation aid).** Streams are a *derived view* over the dependency graph — they do NOT replace the topological order in `## Foundations` + `## Slices` and they do NOT introduce new IDs. Their job is to give a reader the proposed reading order across parallel tracks in one screen, so a foundation like F-02 that unlocks only a far-away slice doesn't read as a non-sequitur next to F-01.

A stream is one coherent Prerequisites chain plus the slices that share its head. The default rule for deriving streams:

1. **One stream per foundation that anchors a distinct chain.** Walk Foundations in order; for each `F-NN`, the stream is `F-NN → (slices that list F-NN in Prerequisites, in dep order, branching where appropriate)`.
2. **Slices with no foundation prerequisite become their own stream.** A `ready` slice that depends on nothing (typical: small compliance / hardening work like `S-05`) is its own one-item stream. Do not invent a "Misc" bucket.
3. **A slice that depends on multiple streams' heads joins the most-derived one** (the chain whose head sits deepest in topological order). Mention the join in that stream's one-liner ("joins Stream A at S-01"). Do not duplicate the slice across streams.
4. **One row per stream in a markdown table** with columns `Stream | Theme | Chain | Note`. The `Chain` column uses the same Roadmap IDs the rest of the doc uses, joined by `→` for sequential and `/` or "parallel with" prose for branches. The `Note` column is one short clause tying the stream to `main_goal` or naming the join point with another stream.
5. **Themes are descriptive, not promotional.** Good: "Wedge & deck", "Review loop", "Account lifecycle", "Auth compliance". Bad: "The killer feature", "Critical path 1".
6. **Cap: 5 streams.** More than five usually means the dep graph is being over-segmented — fold a single-slice stream into the adjacent foundation's stream if its prerequisites overlap. Fewer than two streams means streams are not pulling their weight (the topological order already reads cleanly); omit the section.

Streams are NOT canonical: if a stream conflicts with the topological order, the topological order wins and the stream definition is wrong. Self-review enforces stream coverage (every F-NN and S-NN appears in exactly one stream) but does not enforce stream count or theme phrasing.

**6i. Carry over completed work (regeneration only).** When an existing `roadmap.md` was found in Step 2, or `context/archive/` contains change folders, an autonomous loop must not re-plan work that is already done. For each new `F-NN` / `S-NN`:

- If its `Change ID` appears in the existing roadmap's `## Done` section, or `context/archive/` contains a folder matching `^[0-9]{4}-[0-9]{2}-[0-9]{2}-<change-id>$`, set its `Status` to `done` and carry the existing `## Done` entry over verbatim (or, if only the archive folder exists, write a new entry in the `## Done` format pointing to that folder, with `Lesson: —`).
- Items depending only on `done` prerequisites may then be `ready`.
- If a previously-done Change ID no longer maps to any new item (the PRD or decomposition changed), keep its `## Done` entry anyway and queue the warning `Done item <change-id> no longer maps to a roadmap item.`

On a first generation with no archived changes this step is a no-op and `## Done` stays empty.

### Step 7: Emit roadmap content

Use this exact template (section names are the contract; downstream tooling and `/10a-plan` may grep for them):

````markdown
---
project: <from PRD frontmatter>
version: 1
status: draft                    # draft | active | locked
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
prd_version: <int from PRD frontmatter>
main_goal: <market-feedback | quality | low-complexity | speed | learn | other>
top_blocker: <skills | capacity | time | decisions | external | motivation | none>
---

# Roadmap: <Project>

> Derived from `context/foundation/prd.md` (v<N>) + auto-researched codebase baseline.
> Edit-in-place; archive when superseded.
> Slices below are listed in dependency order. The "At a glance" table is the index.

## Vision recap

<2-3 sentences lifted from PRD's Vision & Problem Statement. NOT a re-statement —
just enough that a reader can orient without opening prd.md.

If the recap leans on a product-strategy term — most commonly "wedge", but also
"beachhead", "primary metric", "validation milestone", "north star" — define it
inline on first use, in one short sentence in plain language. Example:
"The product wedge — the one trait that, if removed, makes the product
indistinguishable from a generic AI tool — is that cards must be both
AI-grounded in the learner's own pasted text and human-gated before they
land in the deck." A reader who has not taken a product-strategy course must
be able to read the section cold.>

## North star

**<Slice ID>: <Outcome>** — <one sentence on why this is the validation milestone, tied to main_goal>.

> A reader-facing one-liner explaining what "north star" means here: the smallest
> end-to-end slice whose successful delivery would prove the core product hypothesis
> — placed as early as Prerequisites allow because everything else only matters
> if this works. Include this gloss the FIRST time "north star" appears in the
> document body; do not repeat it later.

## At a glance

| ID | Change ID | Outcome (user can …) | Prerequisites | PRD refs | Status |
|---|---|---|---|---|---|
| F-01 | <kebab-case-change-id> | (foundation) <foundation outcome> | — | NFR-XX | proposed |
| F-02 | <kebab-case-change-id> | (foundation) <foundation outcome> | F-01 | NFR-YY | proposed |
| S-01 | <kebab-case-change-id> | <user-can outcome> | F-01 | US-01, FR-001 | ready |
| S-02 | <kebab-case-change-id> | <user-can outcome> | S-01 | US-02, FR-003 | proposed |
| S-03 | <kebab-case-change-id> | <user-can outcome> | S-01, F-02 | US-03, FR-005 | blocked |

## Streams

Navigation aid — groups items that share a Prerequisites chain. Canonical ordering still lives in the dependency graph below; this table is the proposed reading order across parallel tracks.

| Stream | Theme | Chain | Note |
|---|---|---|---|
| A | <Theme> | `F-01` → `S-01` → `S-02` | <One-line rationale tying the stream to main_goal.> |
| B | <Theme> | `F-02` → `S-03` | <Joins Stream A at `S-NN` if applicable, else standalone.> |
| C | <Theme> | `S-NN` | <Standalone slice with no foundation prerequisite.> |

(2–5 streams; every `F-NN` and `S-NN` appears in exactly one stream. Omit this section entirely if the dep graph is too small for streams to add value — see Step 6h.)

## Baseline

What's already in place in the codebase as of `<YYYY-MM-DD>` (auto-researched, not human-confirmed — to correct a layer, edit its line, append `(human)`, and re-run; marked lines are kept).
Foundations below assume these are present and do NOT re-scaffold them.

- **Frontend:** <present | absent | partial [(unverified)]> — <one line, file pointer if present>
- **Backend / API:** <…>
- **Data:** <…>
- **Auth:** <…>
- **Deploy / infra:** <…>
- **Observability:** <…>

## Framing decisions

Decided automatically from the PRD, baseline, and tech-stack (no interview). Review these first: they drive the whole sequence. To override, edit the value here, set its confidence to `human`, and re-run `/10a-roadmap`; `human` entries are kept as-is.

- **Main goal: `<main_goal>`** — confidence: <high | medium | low>. Evidence: <artifact quote + why it matters, or `no direct quote`>.
  - Alternative `<value>` — reasonable when <condition>; you'd pick this when <consequence>.
  - (or `No reasonable alternative in the artifacts.`)
- **North star: `<S-NN>` — <Outcome>** — confidence: <…>. Evidence: <…>.
  - Alternative `<S-NN>` — reasonable when <…>; you'd pick this when <…>.
- **Top blocker: `<top_blocker>`** — confidence: <…>. Evidence: <…>.
  - Alternative `<value>` — reasonable when <…>; you'd pick this when <…>.
- **Investment areas:** invest deeply in <layer(s)> — <signal per layer>; everything else go simple.

(If the custom-MVP exception applied, add one line stating the product does not fit a familiar MVP pattern and the Recommends are weaker than usual.)

## Foundations

### F-01: <Foundation title>

- **Outcome:** (foundation) <one sentence on what's now in place — not user-visible>.
- **Change ID:** <kebab-case-change-id>
- **PRD refs:** <NFR-NN, Access Control section, etc. — be specific>
- **Unlocks:** <downstream S-NN IDs, blocking unknown IDs/questions, or named verification paths>
- **Prerequisites:** <slice/foundation IDs and external state — or `—`>
- **Parallel with:** <IDs that can run alongside, or `—`>
- **Blockers:** <external pending, or `—`>
- **Unknowns:** <questions, or `—`>
- **Risk:** <one line: why sequenced here, what could go wrong>
- **Status:** proposed | ready | blocked

(Repeat for each F-NN.)

## Slices

### S-01: <Slice title>

- **Outcome:** <user can …>
- **Change ID:** <kebab-case-change-id>
- **PRD refs:** <FR-NNN, US-NN, NFR-N — every must-have FR this slice satisfies, every US-NN it advances>
- **Prerequisites:** <slice/foundation IDs and external state>
- **Parallel with:** <IDs, or `—`>
- **Blockers:** <external pending, or `—`>
- **Unknowns:**
  - <question> — Owner: <user|team|TBD>. Block: <yes|no>.
  - (or `—` if none)
- **Risk:** <one line>
- **Status:** proposed | ready | blocked

(Repeat for each S-NN, in dependency order.)

## Backlog Handoff

| Roadmap ID | Change ID | Suggested issue title | Ready for `/10a-plan` | Notes |
|---|---|---|---|---|
| F-01 | <kebab-case-change-id> | <issue title for Jira/Linear> | no | <why or `—`> |
| S-01 | <kebab-case-change-id> | <issue title for Jira/Linear> | yes | Run `/10a-plan <change-id>` |

This table is the clean handoff to Jira/Linear or any MCP-backed backlog. Include one row for every `F-NN` and `S-NN`. It should be compact enough to copy into issues, but it must not duplicate the detailed roadmap body.

## Open Roadmap Questions

1. **<Question>** — Owner: <who>. Block: <which slice IDs this gates, or `roadmap-wide`>.
2. ...

(Each entry mirrors PRD's `## Open Questions` shape. Per-slice unknowns stay in the slice.)

## Parked

- **<Item>** — Why parked: <PRD §Non-Goals reference, or rationale from framing>.
- ...

## Done

(Empty on first generation. `/10a-archive` appends an entry here — and flips that item's `Status` to `done` — when a change whose `Change ID` matches the item is archived. This skill writes here only to carry over completed work on regeneration (Step 6i). Format:)

- **<Slice ID>: <Outcome>** — Archived <YYYY-MM-DD> → `context/archive/<YYYY-MM-DD-change-id>/`. Lesson: <pointer to lessons.md if any, or `—`>.
````

**Field semantics, in detail:**

- **Outcome** is verb-led. Slices: *"user can sign in and see an empty fridge"*. Foundations: *"(foundation) auth scaffold landed; tokens issued via configured provider"*. Never a noun phrase ("authentication system"); always a state-of-the-world declarative.
- **Change ID** is kebab-case, stable, and suitable for `context/changes/<change-id>/`. Do not use `F-01` / `S-01` as the change id; those are roadmap-local order IDs.
- **Unlocks** appears only on Foundations. It names the downstream reason this Foundation exists: specific `S-NN` slices, blocking unknowns, or verification paths. A Foundation without Unlocks is horizontal drift.
- **PRD refs** uses the literal IDs from PRD (`FR-001`, `US-01`, `NFR-02`). Don't paraphrase. Every must-have FR in PRD must appear in at least one slice's `PRD refs` after Step 8 self-review.
- **Prerequisites** mixes slice IDs (`S-01`, `F-02`) and external state, comma-separated. External state is plain English ("seeded ingredient table", "design tokens published"). One field, not split.
- **Parallel with** is informational. Computed from the dep graph: any slice X where my Prerequisites and X's Prerequisites have no path between them. Empty = `—`.
- **Blockers** is *external pending* only (vendor, design, stakeholder decision). Things the team can't unilaterally resolve. If the team CAN resolve it, it's an Unknown, not a Blocker.
- **Unknowns** is questions to research. Each carries Owner and Block flag. Block=yes promotes the slice's Status to `blocked`.
- **Risk** is one line: why sequenced here, what could go wrong, why this is the safer order than alternatives. Not a postmortem. Not catastrophizing. Just the load-bearing reason a future reader needs to understand the sequence.
- **Status** lifecycle: `proposed` (default on first generation) | `ready` (Prerequisites all met, no blocking unknowns — `/10a-plan` can run) | `planning` | `in-progress` | `done` | `blocked` (one or more unknowns with `Block: yes`). Today this skill emits `proposed`, `ready`, and `blocked`, plus `done` for items carried over in Step 6i; `/10a-archive` flips an item to `done` when its change archives. `planning` and `in-progress` are reserved for future `/10a-plan` / `/10a-implement` wiring.
- **Frontmatter `main_goal` / `top_blocker`** record the Step 5 decisions so a reviewer can see the sequencing bias at a glance; `## Framing decisions` holds the evidence, confidence, and alternatives behind them.

**Hard rule — never invent slices.** Every slice must trace to a PRD US-NN or FR-NNN. If shape-notes or the framing step surfaced something that isn't in the PRD ("we also need offline mode"), it does NOT become a slice. It becomes either an Open Roadmap Question (if it's a real gap) or a Parked entry (if the artifacts explicitly defer it). The roadmap's job is to sequence what the PRD declares, not to grow the PRD.

**No time units. No estimates. No complexity scores.** No "Day 1", no "Week 2", no "small/medium/large", no story points. Order is encoded in Prerequisites; pacing is encoded in Blockers and Unknowns. If you find yourself wanting to write "this should take a few hours" — stop. That's `/10a-plan`'s downstream territory, and even there it's about scope clarity, not calendar prediction.

### Step 8: Self-review

Before any disk write, verify the in-memory roadmap:

1. **Frontmatter** — all 8 keys present (`project`, `version`, `status`, `created`, `updated`, `prd_version`, `main_goal`, `top_blocker`).
2. **Required sections** — these `##` headings exist, in this order: `Vision recap`, `North star`, `At a glance`, `Streams` (optional — present iff Step 6h decided streams add value), `Baseline`, `Framing decisions`, `Foundations`, `Slices`, `Backlog Handoff`, `Open Roadmap Questions`, `Parked`, `Done`. With `Streams` present the count is 12; without it, 11.
3. **Per-entry schema** — every S-NN has the 9 mandatory fields (`Outcome`, `Change ID`, `PRD refs`, `Prerequisites`, `Parallel with`, `Blockers`, `Unknowns`, `Risk`, `Status`). Every F-NN has those fields plus `Unlocks`.
4. **PRD coverage** — every PRD `must-have` FR (grep `^- FR-\d{3}: .* must-have$`) appears in at least one slice's `PRD refs`. Same for every `### US-NN:`. If a must-have isn't covered, the self-review FAILS.
5. **Dependency graph integrity** — no cycles. Every ID listed in `Prerequisites` exists somewhere in the doc. The order in `## Foundations` and `## Slices` is a topological sort: no slice depends on something that comes after it.
6. **At-a-glance table parity** — table rows match section bodies. Each row's `Change ID`, `Prerequisites`, `PRD refs`, `Status` match the body fields verbatim.
7. **Status consistency** — every `blocked` slice has at least one Unknown with `Block: yes`. Every `ready` slice has all Prerequisites already in `done` state (no Prerequisites, Prerequisites that are foundations the baseline reports as `present`, or items carried over as `done` in Step 6i). Every `done` item has a matching `## Done` entry.
8. **No invented slices** — every slice's `PRD refs` contains at least one real PRD ID (`FR-\d{3}` or `US-\d{2}`).
9. **Baseline ↔ Foundations consistency** — no Foundation re-scaffolds a layer the `## Baseline` section reports as `present`. If the baseline says auth is present and there's still an `F-NN` for auth scaffold, that's a self-review failure (either the baseline is wrong or the foundation is redundant).
10. **Foundation enabler contract** — every Foundation has `Unlocks` populated with at least one downstream `S-NN`, a named blocking unknown, or a named verification path. A generic foundation such as "database layer" without a downstream reason is a self-review failure.
11. **Change ID integrity** — every F-NN and S-NN has a unique kebab-case `Change ID`; every F-NN and S-NN appears exactly once in `## Backlog Handoff`; every handoff row references an existing roadmap ID and repeats the same Change ID. No spaces, dates, status labels, or roadmap IDs as change IDs.
12. **Slice granularity balance** — no `S-NN` may absorb the majority of a non-trivial PRD while sibling slices are narrow leftovers. If one slice references most must-have FRs, more than two unrelated US-NN entries, multiple primary user actions, or unrelated risks/unknowns, the self-review FAILS unless the PRD truly has only one user-visible workflow. Fix by splitting into narrower vertical outcomes, not by creating layer slices.
13. **Foundation scope cap** — no Foundation may complete an entire layer in advance. The Outcome and Risk must show a minimal enabler contract, and `Unlocks` must name vertical slices that will still integrate that layer through user-facing behavior. If the Foundation reads like "build the data/API/UI/auth layer", the self-review FAILS. Split it, narrow it, or fold the minimum needed work into the first consuming `S-NN`.
14. **Progressive disclosure of technical elements** — each cross-cutting technical element appears either in the first vertical slice that needs it or in a Foundation that is required before that slice can be planned, verified, or made safe. If a technical element is introduced only because it will be useful later, the self-review FAILS and that work moves into the first slice that actually uses it.
15. **Streams coverage** (only if a `## Streams` section was emitted) — every `F-NN` and every `S-NN` listed in `## At a glance` appears in exactly one stream's `Chain` cell. Duplicates and omissions both fail. The Chain cells only reference existing Roadmap IDs (no invented IDs). Stream count is 2–5. If the doc has < 2 candidate streams, the section should have been omitted (Step 6h cap).
16. **Strategic terms are defined inline** — scan the emitted document for product-strategy jargon: `wedge`, `beachhead`, `north star`, `validation milestone`, `primary metric`, `must-have path`, `product-market fit`, `thin end of the wedge`, `riskiest assumption`, `core hypothesis`. For each term that appears anywhere in the body (Vision recap, North star, Risk lines, slice titles), verify there is a one-sentence inline definition on its **first** occurrence in the document. If a term is used without being defined on first use, the self-review FAILS. Acceptable forms of definition: parenthetical ("the wedge — the one trait that, if removed, makes the product generic — is …"), em-dash gloss, or a short follow-on sentence. Identifier-style terms (`FR-001`, `US-03`, `F-01`, `S-02`) and proper names of tools/services are exempt. If the term cannot be defined in one sentence, replace it with plain language and re-emit.
17. **Framing decisions recorded** — `## Framing decisions` has an entry for `main_goal`, `north_star`, `top_blocker`, and investment areas; each anchor entry carries a confidence (`human` / `high` / `medium` / `low`) and either an evidence quote or `no direct quote` (the latter only with `low`); every listed alternative has a "reasonable when … ; you'd pick this when …" clause; the `main_goal` / `top_blocker` values match the frontmatter and the north-star ID matches `## North star`.

Checks 12–16 describe roadmap *quality*, not just structure. When one of them fails, first fix the in-memory roadmap (split, narrow, fold, or define the term as the check says) and re-run the self-review — at most twice. Only abort if a check still fails after that, or if a structural check (1–11, 17) fails.

If any check fails, **abort the write** and report the specific failure:

```
Roadmap self-review FAILED:

  - <specific failure, e.g., "FR-007 (must-have) is not covered by any slice"
     or "Slice S-04 lists S-06 in Prerequisites, but S-06 comes later in the doc"
     or "F-02 (auth scaffold) is redundant — Baseline reports auth as present">
  - ...

The roadmap was NOT written. Fix the failure and regenerate, or — if a check is
wrong — file a skill bug. Self-review aborts protect downstream tooling from
drift.

RESULT: blocked self-review-failed
```

Then STOP.

### Step 9: Write (archive-and-replace on collision)

If the file does not exist, create `context/foundation/` if needed, write to `context/foundation/roadmap.md`, and proceed to Step 10.

If the file exists, follow the foundation-doc convention for full regeneration — **archive-then-replace**, never overwrite in place:

1. Compute `ARCHIVED="context/foundation/archive/$(date +%Y-%m-%d)-roadmap.md"`. If that path already exists (regenerated twice in one day), append `-2`, `-3`, … before `.md` until the path is free. Never overwrite an archived file.
2. Create `context/foundation/archive/` if needed and move the existing file: prefer `git mv context/foundation/roadmap.md "$ARCHIVED"` when the file is tracked by git; otherwise `mv`. Confirm the old content is at `$ARCHIVED` before continuing; if it is not, print a diagnostic, then `RESULT: error archive-failed` and STOP.
3. Set the new content's frontmatter `version:` to the old file's `version` + 1 (treat a missing/non-integer value as `1`), then write it to `context/foundation/roadmap.md`.
4. Queue the warning: `Existing roadmap.md archived to <ARCHIVED>; new roadmap written as version <N>.`

If any write fails, print a diagnostic, then `RESULT: error write-failed` and STOP.

This skill does not commit. The written (and archived) files are left in the working tree for the orchestrator to commit.

### Step 10: Hand off

After the write lands, summarize:

```
═══════════════════════════════════════════════════════════
  ROADMAP GENERATED
═══════════════════════════════════════════════════════════

  Project:           <project>
  Path:              context/foundation/roadmap.md
  Main goal:         <main_goal>            (sequencing bias)
  #1 blocker:        <top_blocker>          (what to plan around)
  Baseline present:  <comma-separated layers reported present>
  Foundations:       <count>
  Slices:            <count>
  Status breakdown:  ready: N  |  proposed: M  |  blocked: K  |  done: D
  PRD coverage:      <covered must-have FRs> / <total must-have FRs>
  Open Roadmap Q:    <count>
  Parked items:      <count>
  PRD readiness:     <N>/4
  Archived:          <ARCHIVED path | —>

  North star:  <Slice ID> — <Outcome>

  Framing (auto-decided):
    main_goal    = <value>   (<confidence>)
    north_star   = <S-NN>    (<confidence>)
    top_blocker  = <value>   (<confidence>)

  Warnings (<W>):                         ← omit block when there are none
    - <warning 1>
    - ...

═══════════════════════════════════════════════════════════
```

Then **pick a single next move** — never a menu. Pick the one roadmap item to plan first and justify it in one line. Items with `Status: done` are never candidates.

**Selection rule for the next move** (apply in order, first match wins):

1. If the north star is `ready`, recommend it. The north star is the validation milestone; deferring it loses signal.
2. Else if a Foundation the north star directly depends on is `ready`, recommend that Foundation, and explicitly say "this unlocks the north star <S-NN>".
3. Else if no slice is `ready`, recommend resolving the highest-leverage Open Question or Blocker (the one that unblocks the most downstream items). No planning move is available until then.
4. Else recommend the `ready` slice that unblocks the most downstream items (highest fan-out in the dep graph). Tie-break by main goal (Step 6d).

Format:

```
► Next move: /10a-plan <change-id> on <Roadmap ID>: <Outcome>.

  Why this one first: <one sentence — load-bearing reason: it IS the north
  star / it unblocks the north star / it has the highest fan-out / it's the
  smallest end-to-end validation we can ship now>.

  After that, in order: <next ready ID>: <Outcome> → <next>: <Outcome>.
  (Full list in `## Backlog Handoff`.)

  Blocked — stay parked until their Unknowns resolve:
    - <Slice ID>: <Unknown> (Owner: <who>)
    - ...

RESULT: written context/foundation/roadmap.md (readiness: <N>/4, foundations: <F>, slices: <S>, ready: <R>, blocked: <K>, low-confidence: <L>, warnings: <W>)
NEXT: /10a-plan <change-id>
```

If no item is `ready` (case 3), replace it with:

```
► No planning move is available yet. Every remaining item is blocked.
  Highest-leverage unknown to resolve next:

    <Question> — Owner: <who>. Unblocks: <S-NN, S-MM, ...>.

  Resolving this promotes <count> items. Resolve it, then re-run /10a-roadmap.

RESULT: written context/foundation/roadmap.md (...same fields...)
NEXT: none — resolve: <Question> (unblocks: <S-NN, S-MM, ...>)
```

STOP. Do not invoke `/10a-plan` or any other skill; the `NEXT:` line is a recommendation for the orchestrator.

## Critical guardrails

1. **PRD is the source.** Every slice traces to PRD IDs. Step 5's framing surfaces goal/north-star/investment/blocker context inferred from the PRD; the baseline surfaces what already exists; neither grows the PRD. Roadmap items without PRD trace are a self-review failure.

2. **Vertical slices first.** A slice delivers user-visible capability end-to-end. Horizontal slices ("the API layer", "the schema") are the anti-pattern this skill exists to prevent. Foundations are the *only* exception — they are explicitly cross-cutting enablers, live in their own section, carry `Unlocks`, and are marked `(foundation)` so no reader confuses them with user-facing work.

3. **Balanced granularity without estimates.** Slices do not get size labels, but their scope still has to be comparable. A roadmap where `S-01` contains nearly the whole PRD and `S-02`/`S-03` are minor leftovers is a bad roadmap. Split oversized items by narrower user-visible outcomes, workflow phases, personas, or risk boundaries — never by technical layer.

4. **Foundations are minimal unlocks, not layer-completion projects.** A foundation may create the smallest prerequisite needed before vertical work can proceed. It may not prebuild the whole database/API/UI/auth layer. If a technical element can be introduced inside the first user-facing slice that needs it, put it there; this keeps integration vertical and progressively reveals only the needed elements.

5. **No estimates, no time units.** No "Day 1", no "2 weeks", no "small/medium/large", no points. AI-agent execution is non-linear and time-budgeted estimates lie. Order is encoded in Prerequisites; pacing surfaces via Blockers and Unknowns. The roadmap describes shape, not schedule.

6. **No low-level technical details.** No frameworks named (those live in `tech-stack.md`), no file paths, no schema definitions, no code, no library choices. If you find yourself writing those, you've crossed into `/10a-plan`'s territory — stop and let `/10a-plan` do its job downstream.

7. **Surface unknowns, don't paper over them.** Per-slice Unknowns with `Block: yes` promote `Status: blocked`. Cross-cutting unknowns land in `## Open Roadmap Questions`. If the PRD has TODOs, the roadmap inherits them as blocked-slice unknowns. The roadmap's value is partly in showing the user what's NOT yet plannable.

8. **Baseline is auto-researched, not asked.** Spawn parallel Explore subagents (Step 4) and let the codebase answer; there is no confirmation step. Inconclusive probes are recorded as `partial (unverified)`, never guessed as `present`. This is the contract that makes Foundations honest: a foundation only exists when the baseline says the layer is absent or partial.

9. **Self-review aborts on drift.** Missing required sections, broken dep graph, uncovered must-have FRs, invented slices, oversized slices, Foundation layer-completion, Baseline-vs-Foundations contradictions — all abort the write with a specific error. No silent patch-up.

10. **Foundation-doc convention.** `roadmap.md` is a foundation doc per `context/foundation/README.md`. Collision handling is always archive-then-replace (history goes to `foundation/archive/<today>-roadmap.md`); completed work is carried over (Step 6i); surgical refinement is out of scope for this skill.

11. **Universal language only.** No 10xDevs / cohort / certification references in any output or any artifact written to disk. The skill is a generic roadmap generator.

12. **Never prompt, never chain.** The skill never asks for input. Step 10 reports the next move on the `NEXT:` line; it does not invoke `/10a-plan`. The orchestrator decides whether to run it (and should consider `low-confidence` and `blocked` counts before doing so).

13. **Define strategic terms inline on first use.** Product-strategy vocabulary — `wedge`, `beachhead`, `north star`, `validation milestone`, `primary metric`, `must-have path`, `product-market fit`, `thin end of the wedge`, `riskiest assumption`, `core hypothesis` — is skill-internal and PRD-internal shorthand, not common knowledge. The roadmap must be readable cold by a teammate (or future-you) who has not taken a product-strategy course. On the FIRST occurrence of any such term in the document body, attach a one-sentence definition inline (parenthetical, em-dash gloss, or short follow-on sentence). Do not repeat the definition on later uses. If the concept cannot be defined in one sentence, replace it with plain language and re-emit. This guardrail applies to reader-facing prose in the emitted document (including `## Framing decisions`) — not to the field semantics inside this skill file. Step 8's self-review check #16 enforces this; bypass is a self-review failure, not a stylistic preference.

14. **Decide, then make the decision reviewable.** Step 5 decides the 3 anchors (`main_goal`, `north_star`, `top_blocker`) without asking, always taking the evidence-backed Recommend; investment areas are *derived* from them. Each decision is recorded in `## Framing decisions` with its confidence, grounding quote, and 1-2 alternatives that each carry their own "why this is also reasonable" clause. Strawman alternatives are forbidden — if the artifacts support only one value, say so. Low-confidence decisions are surfaced as warnings and counted in the result line. The failure mode to avoid is **false confidence**: deciding load-bearing framing without leaving a trace a human can review and override. Step 10's next move follows the same principle: one recommendation with a one-line reason, not a list.

## Notes

- This skill is a **document generator**. Output is `context/foundation/roadmap.md` (plus an archived copy of the previous roadmap when one existed). Per-change planning lives downstream in `/10a-plan`.
- The interactive version asked up to 3 anchor questions plus custom-MVP follow-ups; this version replaces them with recorded, confidence-tagged decisions. PRD already did the heavy diagnostic work; Step 5 only locks the load-bearing calls and shows its reasoning.
- The baseline probe (Step 4) replaces a "what's already in place?" question. Subagents are cheaper than human attention, and the codebase is more reliable than memory.
- The `## Done` section is empty on first generation. It exists so `/10a-archive` has a stable place to record closed items — when a change whose `Change ID` matches a roadmap item is archived, `/10a-archive` flips that item to `Status: done` and appends a `## Done` entry. This skill writes to it only to carry over completed work on regeneration (Step 6i).
- When the skill regenerates an existing roadmap, the previous file moves to `foundation/archive/<today>-roadmap.md`. Reading the diff between the archived version and the new one is the cleanest way to see what changed in the project's understanding — that's the affordance the foundation-doc convention is designed for.
- Lifecycle status fields `planning` and `in-progress` are reserved — today this skill emits only `proposed` / `ready` / `blocked`, and `/10a-archive` flips an item to `done` on archive. Wiring `/10a-plan` and `/10a-implement` to flip `planning` / `in-progress` is future work.