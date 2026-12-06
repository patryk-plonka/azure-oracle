---
name: 10a-new
description: "Initialize a new change folder under context/changes/<change-id> with a change.md identity file. Non-interactive: never prompts; ends with a machine-readable result line and a suggested next skill."
---

# /10a-new — Start a New Change (autonomous)

Bootstrap a new change folder under `context/changes/<change-id>/`. Creates a tiny identity file (`change.md`) and reports the suggested next skill.

A "change" is a single unit of work end-to-end — research, planning, implementation, and review all live inside one folder keyed by `<change-id>`.

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Every run ends with exactly one result line (see "Result line") so the calling orchestrator can branch on the outcome.

## Result line

The last lines of output are always one of:

```
RESULT: created <change-id> -> context/changes/<change-id>/change.md
NEXT: /10a-<plan|research|frame> <change-id>
```

```
RESULT: error <reason-code> <change-id>
```

On error nothing is created. Reason codes are listed with each check below. When the change-id could not be determined, use `-` in its place.

## Argument Parsing

If no argument was provided, print:

```
error: /10a-new requires a change-id (kebab-case slug), optionally followed by freeform intent, e.g. `/10a-new oauth-login add Google sign-in so users skip the email-password step`.
RESULT: error missing-argument -
```

and STOP. Do not prompt or wait for input.

Otherwise split the raw argument string on the first run of whitespace:

- **First token** = the change-id reference. Normalize it:
  1. Strip a leading `@` if present (`@context/changes/feature-x/` → `context/changes/feature-x/`).
  2. Strip a trailing `/` if present.
  3. If the result contains `/`, take the last non-empty path segment (`context/changes/feature-x` → `feature-x`).
  4. The result is `<change-id>`.
- **Everything after the first token** = freeform intent. May be empty. May be a sentence or a paragraph. **Do not** treat it as a literal title to insert verbatim.

Examples:

| Raw input | `<change-id>` | Intent |
|-----------|---------------|--------|
| `feature-x` | `feature-x` | (empty) |
| `oauth-login add Google sign-in for faster onboarding` | `oauth-login` | `add Google sign-in for faster onboarding` |
| `@context/changes/oauth-login/` | `oauth-login` | (empty) |
| `@context/changes/oauth-login/ revisit the token-refresh edge case` | `oauth-login` | `revisit the token-refresh edge case` |
| `My Feature add OAuth` | `My` (fails the kebab-case check) | `Feature add OAuth` |

The change-id is never invented, corrected, or re-cased by this skill. If it is invalid, fail with an error; choosing a valid id is the caller's job.

## Validation

Before creating anything, run the checks in order and STOP at the first failure:

1. **`not-kebab-case`** — `<change-id>` must match `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` (starts with a letter, segments of lowercase + digits separated by single hyphens, no leading/trailing hyphen, no double hyphens).
   - On failure, print `error: change-id "<id>" is not kebab-case. Use lowercase letters, digits, and single hyphens only (e.g., "oauth-login", not "OAuth Login").` then `RESULT: error not-kebab-case <id>`.

2. **`not-initialized`** — `context/changes/` must exist.
   - If missing, print `error: context/changes/ not found — run /10a-init first.` then `RESULT: error not-initialized <change-id>`. (Do NOT auto-create the parent; initialization is `/10a-init`'s job.)

3. **`already-exists`** — none of the following may exist:
   - `context/changes/<change-id>/`
   - `context/archive/<change-id>/`
   - any directory in `context/archive/` whose name matches `^[0-9]{4}-[0-9]{2}-[0-9]{2}-<change-id>$` (the folder name `/10a-archive` produces).
   - On collision, print `error: change "<id>" already exists at <path>.` then `RESULT: error already-exists <id>`.

## Creation

1. Create directory `context/changes/<change-id>/`.
2. Derive the `<title>`:
   - If the intent string is empty, humanize the change-id: replace hyphens with spaces and capitalize the first letter (e.g., `multi-course-access` → `Multi course access`).
   - If the intent string is non-empty, write a concise human-readable title (≤ 80 chars, sentence case, no trailing period) that captures what the change is about. The intent is *guidance*, not a literal — feel free to rephrase. Don't dump a paragraph into the title.
3. Derive the `## Notes` body:
   - If the intent string is empty, emit the hint comment: `<!-- Free-form notes for this change: links, ad-hoc context, decisions that don't belong in research/frame/plan. -->`
   - If the intent string is non-empty, drop it verbatim as the Notes body — the caller's words are the seed. Do not also emit the hint comment in that case.
4. Write `context/changes/<change-id>/change.md` with this exact shape (the `<notes-body>` slot is what step 3 produced):

```markdown
---
change_id: <change-id>
title: <title>
status: new
created: <YYYY-MM-DD>
updated: <YYYY-MM-DD>
archived_at: null
---

## Notes

<notes-body>
```

`<YYYY-MM-DD>` is today's date (use `date +%Y-%m-%d`).

If writing the directory or file fails, print the diagnostic then `RESULT: error write-failed <change-id>` and STOP.

See `references/change-md.md` for the full schema reference (allowed status values, transitions, what is intentionally NOT in `change.md`).

This skill does not commit. The new folder is left untracked in the working tree for the next skill or the orchestrator to commit.

## Next-step suggestion

Pick exactly one next skill and report it on the `NEXT:` line. It is a recommendation for the orchestrator; this skill never invokes it.

The default is `/10a-plan <change-id>` — most changes go straight to planning. The other two are situational:

- `/10x-research <change-id>` when the parsed intent suggests the change requires meaningful codebase exploration before a plan can be written.
- `/10m-frame <change-id>` when the intent signals that the framing is suspect — either bug-shape ("fix", "bug", "broken", "why is", "root cause", "regression", "self-diagnosed solution") or scope/design-shape ("should we even", "is this the right", "what's actually broken", "rethink", "challenge the assumption").

Pick a situational option only when the signal is clear; otherwise default to `/10a-plan`. With empty intent, always use `/10a-plan`.

Then print:

```
✓ Created context/changes/<change-id>/change.md (status: new)
  title: <title>

Next-step rationale: <one line — why plan / research / frame was chosen>

RESULT: created <change-id> -> context/changes/<change-id>/change.md
NEXT: <next command>
```

## What this skill does NOT do

- Does not prompt, wait for input, or offer choices. Every outcome is reported through the result line.
- Does not invent or fix an invalid change-id.
- Does not invoke the next skill; it only reports it on the `NEXT:` line.
- Does not copy anything to the clipboard.
- Does not write `frame.md`, `research.md`, `plan.md`, or any other artifact — those come from their respective skills.
- Does not write to any state-file sidecar; the `## Progress` section in `plan.md` is the single source of truth for execution state.
- Does not enforce status transitions — `change.md` is record-only.
- Does not create the `context/changes/` parent directory; that is `/10a-init`'s job.
- Does not commit.
