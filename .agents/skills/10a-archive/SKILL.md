---
name: 10a-archive
description: "Archive a completed change by moving its folder into context/archive/ and stamping change.md with archived status. Non-interactive: never prompts; soft issues are recorded as warnings, unsafe states hard-stop with a machine-readable result."
---

# /10a-archive — Close a Change (autonomous)

Move a completed change folder from `context/changes/<change-id>/` to `context/archive/<created-date>-<change-id>/`, stamp `change.md` with `status: archived` + `archived_at`, use `git mv` so file history follows, and — if `context/foundation/roadmap.md` carries a roadmap item whose `Change ID` equals `<change-id>` — close that item too: flip its `Status` to `done` and append an entry to the roadmap's `## Done` section.

This skill is designed to run inside an autonomous workflow. It **never asks the user anything and never waits for input**. Every run ends with exactly one result line (see "Result line") so the calling orchestrator can branch on the outcome.

The gate has two levels:

- **Hard stops** — unsafe repository states that would mix unrelated work into the archive commit or overwrite existing data. The skill changes nothing, prints `RESULT: blocked`, and exits. Resolving them is the orchestrator's (or a human's) job; this skill never commits, stashes, unstages, or deletes work it did not create.
- **Soft warnings** — signals that the change may not be fully done (incomplete Progress, missing impl-review, unexpected status, missing SHAs). They never block. The skill archives anyway and records every warning in its output and in the archive commit body.

After archiving, every other 10a skill refuses to write inside `context/archive/<...>/` (each guarded skill checks the resolved path prefix and aborts with a fixed message). Archived folders are read-only by convention.

## Result line

The last line of output is always exactly one of:

```
RESULT: archived <change-id> -> <DEST> (warnings: <N>)
RESULT: blocked <reason-code> <change-id>
RESULT: error <reason-code> <change-id>
```

`blocked` = a hard stop fired before anything was modified. `error` = invalid input or an unexpected failure. Reason codes are listed with each check below. When the change-id could not be determined, use `-` in its place.

## Argument Parsing

Take the first whitespace-delimited token. Normalize:

1. Strip a leading `@` if present.
2. Strip a trailing `/` if present.
3. If the result contains `/`, take the last non-empty path segment.

The result is `<change-id>`.

If no argument was provided, print:

```
error: /10a-archive requires a change-id (kebab-case slug) or path, e.g. `/10a-archive oauth-login` or `/10a-archive @context/changes/oauth-login/`.
RESULT: error missing-argument -
```

and STOP. Do not prompt or wait for input.

## Resolution

1. Resolve `<change-id>` to `context/changes/<change-id>/`. If that path does not exist:
   - Check `context/archive/` for a directory whose name ends with `-<change-id>` — if found, print `error: change "<change-id>" is already archived at <path>.` then `RESULT: error already-archived <change-id>` and STOP.
   - Otherwise print `error: no change folder at context/changes/<change-id>/.` then `RESULT: error not-found <change-id>` and STOP.
2. Read `context/changes/<change-id>/change.md` frontmatter (`status`, `created`).
   - If `created` is missing or not `YYYY-MM-DD`, print `error: change.md.created is missing or malformed; cannot derive archive folder name.` then `RESULT: error bad-created <change-id>` and STOP.
3. Compute the archive destination (used by the hard stops and by "Move and stamp"):
   - `CREATED=$(awk '/^created:/ {print $2; exit}' context/changes/<change-id>/change.md)` (date prefix, e.g., `2026-04-29`).
   - `DEST="context/archive/${CREATED}-<change-id>"`.

## Hard stops

Run **all** of the checks below before modifying anything. Collect every one that fires, then — if at least one fired — print them all at once:

```
✗ Cannot archive <change-id>:

  - <reason-code>: <message>
    <detail lines, indented>
  - ...

No files were modified.
RESULT: blocked <first-reason-code> <change-id>
```

and STOP. Do not attempt to fix any of these states (no commit, stash, `git reset`, `git checkout`, delete, or rename).

1. **`status-archived-in-changes`** — `change.md.status` is `archived` but the folder is still under `context/changes/`. Message: `change.md says status: archived but the folder is still under context/changes/.`
2. **`dest-exists`** — `$DEST` already exists. Message: `archive destination "<DEST>" already exists.`
3. **`uncommitted-change-folder`** — `git status --porcelain "context/changes/<change-id>/"` produces output. Message: `context/changes/<change-id>/ has uncommitted changes.` Detail: one line per path from that output.
4. **`staged-changes`** — `git diff --cached --quiet` exits non-zero. Message: `pre-existing staged changes would be bundled into the archive commit.` Detail: output of `git diff --cached --name-only`.
5. **`roadmap-dirty`** — `context/foundation/roadmap.md` exists **and** `git status --porcelain context/foundation/roadmap.md` produces output. Message: `context/foundation/roadmap.md has uncommitted changes; the roadmap close cannot be committed cleanly.` Detail: that output. (Checked even if no roadmap item will match — the file must be clean before the archive touches it.)

Checks 3–5 need git. If `git` is not available or the directory is not a git repository, skip checks 3–5, queue the soft warning `Not a git repository — uncommitted/staged-change checks skipped, no archive commit created.`, and continue. (Archive still works without git; it loses history-preservation via `git mv` and skips the commit step.)

## Soft warnings (non-blocking)

Collect the following warnings. They never stop the archive and never prompt. Keep the list as `WARNINGS` — it is printed in the confirmation and written to the archive commit body.

1. **Status check**: if `change.md.status` is NOT in `{implemented, impl_reviewed}`, queue: `Status is "<status>"; expected "implemented" or "impl_reviewed".`
2. **Pending Progress check**: parse the `## Progress` section of `context/changes/<change-id>/plan.md` (if `plan.md` exists). For each `### Phase N:` block, identify its `#### Automated` and `#### Manual` subsections and count `- [ ]` rows under each separately. Let `<X>` = total automated pending across all phases, `<Y>` = total manual pending across all phases, `<N>` = `<X> + <Y>`.

   - **If the plan uses Auto/Manual subsections** (any `### Phase N:` block contains a `#### Automated` or `#### Manual` heading) and `<N> > 0`, queue: `<N> Progress items still pending (<X> automated, <Y> manual): <comma-separated list of "N.M <title>" tokens, truncated to 5 with "…" if longer>.` Order the combined token list by automated items first (in document order), then manual items (in document order); the truncation cap of 5 applies to the combined list.
   - **Legacy fallback**: if no `### Phase N:` block in Progress contains either `#### Automated` or `#### Manual` heading, count `- [ ]` lines under `### Phase` sub-headers; if any remain, queue: `<N> Progress items still pending: <comma-separated list of "N.M <title>" tokens, truncated to 5 with "…" if longer>.` (no parenthetical breakdown).
   - If `plan.md` is missing, queue: `No plan.md found in change folder.` and skip the Progress count.
3. **Missing impl-review check**: glob for `context/changes/<change-id>/reviews/impl-review*.md`. If none match, queue: `No impl-review found at reviews/impl-review*.md.`
4. **Missing-SHA check**: parse the `## Progress` section of `plan.md` (if it exists). Count `- [x]` rows whose line does NOT end with ` — <sha>` where `<sha>` is 7+ hexadecimal characters (i.e., the regex ` — [0-9a-f]{7,}$` does not match). If the count is non-zero, queue: `<N> Progress rows missing SHA suffix: <comma-separated "N.M <title>" tokens, truncated to 5 with "…" if longer>.` SHA-less rows are legitimate for empty-diff phases and for plans that completed before the SHA contract shipped. Skip silently if `plan.md` is missing.

If at least one warning was queued, print them before proceeding:

```
⚠ /10a-archive warnings for <change-id> (archiving anyway):

  - <warning 1>
  - <warning 2>
```

Then proceed directly to "Move and stamp".

## Move and stamp

1. **Stamp `change.md`** (in place, before the move):
   - Set `status: archived`.
   - Set `archived_at: <ISO-8601 datetime, today, UTC>` — produced by `date -u +"%Y-%m-%dT%H:%M:%SZ"`.
   - Set `updated: <today as YYYY-MM-DD>`.
   - Modify the file to update each of the three frontmatter lines. Do NOT touch any other field; in particular, leave `created` and `change_id` alone.

2. **Move the folder**:
   - Prefer running a bash command `git mv "context/changes/<change-id>" "$DEST"` so history follows.
   - If `git mv` fails (not a git repo, or git refuses for some reason), fall back to running bash commands `mkdir -p context/archive` then `mv "context/changes/<change-id>" "$DEST"`. Queue the warning `git mv failed; folder moved with plain mv (history not preserved).` if the fallback was used.
   - Confirm post-move by checking if `[ -d "$DEST" ] && [ ! -d "context/changes/<change-id>" ]`. If either check fails, print a diagnostic, then `RESULT: error move-failed <change-id>` and STOP.

3. **Stage the stamp into the rename.** The modification in step 1 modified `change.md` in the working tree, but `git mv` only stages the rename with the file's HEAD content. Run a bash command `git add "$DEST/change.md"` so the frontmatter stamp lands in the same commit as the rename.

4. **Close the matching roadmap item** — best effort; this step never blocks, never rolls back, and never prompts. A roadmap is optional; most changes won't trace to one. (A dirty `roadmap.md` was already ruled out by the `roadmap-dirty` hard stop.)

   1. Check if `context/foundation/roadmap.md` exists. If absent, skip this step silently.
   2. Read `context/foundation/roadmap.md`. Look for `<change-id>` used as a `Change ID`:
      - in the `## At a glance` table — the row whose **Change ID** column cell equals `<change-id>` exactly;
      - and in the `## Foundations` / `## Slices` bodies — the `### <ID>: …` block that contains a `- **Change ID:** <change-id>` line.

      `<ID>` is that item's roadmap-local id (`F-NN` or `S-NN`); `<Outcome>` is the text of its `- **Outcome:**` line (keep a leading `(foundation) ` if present).
   3. **No match** → print `ℹ context/foundation/roadmap.md has no item with Change ID "<change-id>" — roadmap left untouched.` and skip the rest of this step. Match is exact-string only; a roadmap slice can spawn several changes, so a near-miss is intentionally *not* closed.
   4. **Match found** → apply the three edits below by modifying the file. Each is independent and best effort: if a target isn't where the `/10a-roadmap` template puts it (hand-edited roadmap, older format), skip that sub-edit, keep going, and queue a warning naming what was skipped — never abort the archive over roadmap shape. Touch only the fields named here; leave `Outcome`, `Prerequisites`, `Parallel with`, `Risk`, etc. alone.
      1. **`## At a glance`** — in the matched table row, set the **Status** column cell to `done`.
      2. **Item body** — in the `### <ID>: …` block, rewrite the `- **Status:**` line to `- **Status:** done`.
      3. **`## Done` section** — append one bullet under the `## Done` heading, in that section's documented format:

         ```
         - **<ID>: <Outcome>** — Archived <today> → `context/archive/<CREATED>-<change-id>/`. Lesson: —.
         ```

         `<today>` is `date -u +%F` (`YYYY-MM-DD`); `<CREATED>` is the value computed in "Resolution" step 3. If the roadmap has no `## Done` heading, append the heading and this bullet at the end of the file.
   5. Bump the roadmap frontmatter: set `updated: <today as YYYY-MM-DD>`. Leave every other key (`created`, `version`, `status`, `prd_version`, `main_goal`, `top_blocker`, …) untouched. If the file has no YAML frontmatter, skip this sub-step.
   6. If `git` is available, run a bash command `git add context/foundation/roadmap.md` so the roadmap close lands in the same commit as the rename + stamp.
   7. Remember `<ID>` and `<Outcome>` for the confirmation output.

5. **Commit the archive.** Author one commit by running a bash command.

   With no warnings:

   ```bash
   git commit -m "$(cat <<'EOF'
   chore(archive): close <change-id>
   EOF
   )"
   ```

   With warnings, add a body listing every entry of `WARNINGS` (including any queued during "Move and stamp"):

   ```bash
   git commit -m "$(cat <<'EOF'
   chore(archive): close <change-id>

   Archived with warnings:
   - <warning 1>
   - <warning 2>
   EOF
   )"
   ```

   Never pass `--no-verify` or signing-bypass flags. If a pre-commit hook fails, fix the underlying issue and create a NEW commit; if it cannot be fixed, print the hook output, then `RESULT: error commit-failed <change-id>` and STOP (the move and stamp stay staged).

   Skip this step entirely if `git` is unavailable or the repo is not a git repo.

6. **Print confirmation**:

```
✓ Archived <change-id>
  context/changes/<change-id>/  →  <DEST>/

change.md updated:
  status:       archived
  archived_at:  <ISO datetime>
  updated:      <today>

roadmap.md:     closed <ID> "<Outcome>"  →  Status: done, entry added to ## Done    ← print only when a roadmap item matched; omit this line otherwise

Warnings (<N>):                                                                      ← print only when WARNINGS is non-empty
  - <warning 1>
  - <warning 2>

Committed as: <short SHA> chore(archive): close <change-id>

RESULT: archived <change-id> -> <DEST> (warnings: <N>)
```

## Error handling

- Any unexpected filesystem error during the move leaves the source folder in place — the `change.md` stamp lands before the move, so on partial failure `context/changes/<change-id>/change.md` shows `status: archived` while the folder is still in `context/changes/`. `/10x-status` will surface this as a `status drift: archived in wrong folder` warning. Re-running `/10a-archive` is safe: the `status-archived-in-changes` hard stop detects it and blocks.
- Do NOT attempt rollback — the change.md edits are intent-marking, and partial state is recoverable by hand.
- The roadmap-close step ("Move and stamp" step 4) is isolated: any failure there is caught, recorded as a warning, and skipped. It never aborts the archive and never triggers rollback.

## What this skill does NOT do

- Does not prompt, wait for input, or offer choices. Every outcome is reported through the result line.
- Does not resolve hard-stop states (no commit, stash, unstage, checkout, or delete of pre-existing work).
- Does not append SHAs to Progress items — `/10a-implement` is the sole writer of the SHA suffix at phase end. The archive gate reports SHA-less rows as a warning only (soft-warning check 4); it never rewrites them.
- Does not run `pnpm test` / `pnpm build` / `pnpm ci:local` as a gate.
- Does not push. The archive commit lands locally; pushing is the orchestrator's call.
- Does not rewrite the roadmap beyond closing the one matched item. It flips only that item's `Status` (table cell + `### <ID>:` body line), appends one `## Done` bullet, and bumps the `updated:` date. It never reorders slices, recomputes the dependency graph, edits other items, or creates a roadmap that doesn't exist.
- Does not write to `context/archive/<...>/` after the move; archived folders are read-only by convention. Other 10a skills (`/10x-research`, `/10m-frame`, `/10a-plan`, `/10a-plan-review`, `/10a-implement`, `/10a-impl-review`, `/10x-tdd`, `/10x-goal-implement`) refuse when a resolved path starts with `context/archive/`.
- Does not unarchive. To revisit an archived change, open a new change with `/10a-new` and reference the archived folder for context.
