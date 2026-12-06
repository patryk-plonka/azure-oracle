# Flow map

The state machine `/10a-god-status` evaluates. Extracted from the skills in this folder (`10a-*` autonomous, `10m-*` interactive) and the not-yet-converted `10x-*` skills they reference. Every fact here is derived from files on disk — no skill keeps hidden state.

**Owner** says who acts next when a step is not done:

- 🤖 **AGENT** — an autonomous `10a-*` skill can run now, no human needed.
- 👤 **HUMAN** — needs a person: an interactive skill (`10m-*`, or a `10x-*` skill not yet converted), a decision, or a manual fix.
- ⏸ **OPTIONAL** — recommended but not on the critical path.

## Part A — Foundation pipeline (once per project)

Context type: `context_type` from `shape-notes.md` or `prd.md` frontmatter (`greenfield` | `brownfield`). If neither exists: brownfield if the repo has git history with commits outside `context/` or a lockfile/manifest; otherwise greenfield.

| # | Step | Skill | Owner | Artifact | Done when | Waiting / blocked signals |
|---|------|-------|-------|----------|-----------|---------------------------|
| A1 | Init | `/10a-init` | 🤖 | `context/{changes,archive,foundation}/README.md` | all three dirs exist | — |
| A2 | Shape | `/10m-shape` | 👤 | `context/foundation/shape-notes.md` | frontmatter `checkpoint.current_phase: 8` (finalized) | `current_phase` 1–7 → 👤 resume shaping at that phase. Skippable if `prd.md` already exists (PRD from raw notes). |
| A3 | PRD | `/10a-prd` | 🤖 | `context/foundation/prd.md` (+ `foundation/archive/*-prd.md` history) | file exists | **Stale**: `shape-notes.md` `updated` newer than PRD `created`/mtime → 🤖 regenerate. **Human attention**: `## Open Questions` entries with `Block: yes`; count of `# TODO:` lines. |
| A4g | Tech stack (greenfield) | `/10m-tech-stack-selector` | 👤 | `context/foundation/tech-stack.md` | file exists with `starter_id` | — |
| A4b | Stack assessment (brownfield) | `/10m-stack-assess` | 👤 | `context/foundation/stack-assessment.md` | file exists | — |
| A5b | Health check (brownfield) | `/10a-health-check` | 🤖 | `context/foundation/health-check.md` (+ `foundation/archive/*-health-check.md` history) | file exists | **Stale**: `stack-assessment.md` `assessed_at` newer than health-check `checked_at` (frontmatter timestamps, not mtimes) → 🤖 regenerate. **Human attention** (⏸, never blocks): `health_status: critical-issues`; non-empty `checks_skipped`. |
| A6 | Infra research | `/10m-infra-research` | ⏸👤 | `context/foundation/infrastructure.md` | file exists | Recommended before the first `/10a-implement`. Never blocks. |
| A7g | Bootstrap (greenfield) | `/10a-bootstrapper` | 🤖 | `context/changes/bootstrap-verification/verification.md` | `phase_3_status: ok` and its `starter_id` = `tech-stack.md` `starter_id` | `.bootstrap-scaffold/` present → 👤 (stale scaffold dir). `phase_3_status: failed` → 👤 (fix CLI failure). Log `starter_id` ≠ hand-off → 👤 (starter swap). Scaffold fingerprints (`package.json`, `pyproject.toml`, …) without a log → 👤 (populated cwd). |
| A8 | Roadmap | `/10a-roadmap` | 🤖 | `context/foundation/roadmap.md` | file exists | **Stale**: roadmap `prd_version` < PRD `version` → 🤖 regenerate. **Human attention**: `## Framing decisions` entries with `confidence: low`; `## Open Roadmap Questions`; items with `Status: blocked`. |
| A9b | Test plan (brownfield) | `/10x-test-plan` | ⏸👤 | `context/foundation/test-plan.md` | file exists | Optional. |

Order — greenfield: A1 → A2 → A3 → A4g → (A6) → A7g → A8. Brownfield: A1 → A2 → A3 → A4b → A5b → (A6) → A8 → (A9b).

Also read when present: `context/foundation/lessons.md` (count entries; informational).

## Part B — Change lifecycle (per folder in `context/changes/<id>/` with a `change.md`)

`context/changes/bootstrap-verification/` has no `change.md` — it is the bootstrap log, not a change.

Files in a change folder: `change.md` (status), `frame.md`, `research.md`, `plan.md` (+ `## Progress`), `plan-brief.md`, `plan-v<N>.md`, `reviews/plan-review.md`, `implementation-log.md`, `reviews/impl-review*.md`, `follow-ups/review-fixes.md`.

Progress parsing (`references/progress-format.md` contract in the plan skills): rows `- [ ] N.M title` / `- [x] N.M title — <sha>` under `### Phase N:` → `#### Automated` / `#### Manual`. Automated rows drive execution; Manual rows are the human checklist and stay `[ ]` after autonomous runs.

| `change.md` status | Meaning | Next step | Owner | Overrides (check first) |
|---|---|---|---|---|
| `new` | folder created | `/10a-plan <id>` (optionally `/10m-frame` or `/10x-research` first) | 🤖 (⏸👤 frame/research) | — |
| `preparing` | frame and/or research written | `/10a-plan <id>` | 🤖 | `frame.md` says `Confidence: LOW` → ⏸👤 review note |
| `planned` | `plan.md` + `plan-brief.md` exist | `/10a-plan-review <id>` | 🤖 | plan-brief Key Decisions with `low` confidence → ⏸👤 review note |
| `plan_reviewed` | review saved | see overrides, else `/10a-implement <id>` | 🤖 | `reviews/plan-review.md` `Verdict after fixes: RETHINK` or findings `DEFERRED`/`PENDING` → `/10a-plan <id>` (revise) 🤖. More than 2 `plan-v<N>.md` files → 👤 (plan/review loop — needs a human). |
| `implementing` | Progress partly `[x]` | `/10a-implement <id>` (resume) | 🤖 | Last `implementation-log.md` run `Result:` is `blocked replan-needed` / `verification-failed` / `commit-hook-failed` / `pending-steps` → 👤 with that reason. `RESULT: partial` → 🤖 next phase. |
| `implemented` | all Automated rows `[x]` | `/10a-impl-review <id>` | 🤖 | — |
| `impl_reviewed` | review saved | `/10a-archive <id>` | 🤖 | Automated rows still pending (phase-level review mid-implementation) → `/10a-implement <id>` 🤖. `reviews/impl-review.md` `Verdict after fixes: REJECTED` → 👤. Open items in `follow-ups/review-fixes.md` → ⏸👤 note. |
| `blocked` | set manually by a human | — | 👤 | — |
| `archived` (still in `changes/`) | partial archive failure | — | 👤 | drift |

Archive pre-flight (predicts `/10a-archive` hard stops → 👤 / orchestrator must commit first): uncommitted paths inside `context/changes/<id>/`; any staged changes (`git diff --cached`); uncommitted `context/foundation/roadmap.md`; destination `context/archive/<created>-<id>/` already exists.

Archived changes: `context/archive/<YYYY-MM-DD>-<id>/` with `change.md` `status: archived`. Pending Manual Progress rows inside archived plans → ⏸👤 "manual checks never done" (informational).

## Part C — Next change selection (no active change in `changes/`)

From `roadmap.md`:

1. Items with `Status: done`, or with an archive folder for their Change ID, are finished.
2. Candidate = first `ready` item in `## Backlog Handoff` / dependency order whose Change ID has no folder in `changes/` → 🤖 `/10a-plan <change-id>` (it creates the change folder).
3. No `ready` items but `proposed` ones whose prerequisites are all done → 🤖 `/10a-plan <change-id>` (prerequisites met).
4. Only `blocked` items left → 👤 resolve the highest-leverage Open Roadmap Question / blocking Unknown.
5. Everything `done` → project roadmap complete.

Without a roadmap but with a finished foundation → 🤖 `/10a-roadmap`.

## Part D — Drift and hygiene checks

| Check | Signal | Owner |
|---|---|---|
| status ↔ Progress | `implementing` with 0 `[x]`; `implementing` with all Automated `[x]`; `planned`/`plan_reviewed` with any `[x]` | 👤 |
| roadmap ↔ archive | roadmap item `done` without archive folder; archive folder whose Change ID item is not `done` | 👤 |
| folder ↔ status | `status: archived` inside `changes/` | 👤 |
| SHA-less done rows | `[x]` rows in a completed phase without ` — <sha>` | ⏸ info |
| Unrelated dirty files | `git status --porcelain` paths outside `context/` | ⏸ info |
| Dirty context | uncommitted paths under `context/` | 👤 / orchestrator commit |
| Leftover scaffold | `.bootstrap-scaffold/` | 👤 |
| Several active changes | more than one change with status `implementing` | ⏸ info |

## Blocking scope of human items

Every 👤 item carries a **Blocks** scope — what cannot proceed until a human acts:

| 👤 item | Blocks |
|---|---|
| Foundation step owned by 👤 (shape, tech stack, stack assess) and not done | `foundation` — every later foundation step, the roadmap, and every change |
| Bootstrap blockers (stale scaffold dir, failed CLI, starter swap, populated cwd) | `foundation` |
| Change in `blocked` status, implement run blocked (`replan-needed`, `verification-failed`, `commit-hook-failed`, `pending-steps`), impl review `REJECTED`, plan/review loop (> 2 `plan-v<N>.md`), `archived` status inside `changes/` | `change:<id>` |
| Archive pre-flight failure for a change (uncommitted change files, staged changes, dirty roadmap, destination exists) | `change:<id>` — or `all` when the cause is repo-wide (staged changes, dirty roadmap) |
| Roadmap item `blocked` (Unknown with `Block: yes`) | `change:<that item's Change ID>` |
| Only `blocked` roadmap items left (Part C step 4) | `next-change` |
| Drift: status ↔ Progress mismatch for a change | `change:<id>` |
| Drift: roadmap ↔ archive mismatch, dirty `context/foundation/` | `all` |
| Human edits in progress: uncommitted paths in a change folder or a foundation artifact that the next 🤖 step would write | the scope of that step |

⏸ items (low-confidence decisions, pending manual checks, open follow-ups, optional infra research / frame / research) **never** block.

## Priority of the single next action

A candidate 🤖 action is **eligible** only if no 👤 item's Blocks scope covers it:

- `all` covers every action;
- `foundation` covers foundation steps, `/10a-roadmap`, and every change action;
- `change:<id>` covers every action with that change-id (including starting it from the roadmap);
- `next-change` covers starting a new change from the roadmap.

Pick `NEXT` from **eligible** actions only, in this order:

1. 🤖 finish in-flight changes first: `implementing` → `impl_reviewed`/`implemented` → `plan_reviewed` → `planned` → `preparing`/`new` (most advanced first; tie → most recently updated).
2. 🤖 the next foundation step in Part A order (if the foundation frontier is 👤, nothing here is eligible).
3. 🤖 the next roadmap item (Part C).

If no eligible 🤖 action exists, `NEXT: none — waiting for human: <the 👤 item blocking the highest-priority candidate>`.

The order is strict. If the highest-priority candidate is blocked by a 👤 item, **do not skip to a lower-priority agent action**: `NEXT` is `none — waiting for human`. Finishing or unblocking in-flight work comes before starting anything else. The one exception is a blocked change that the flow lets work continue around: a roadmap item blocked by an Unknown (`change:<id>` scope) does not stop *other* ready roadmap items in step 3.
