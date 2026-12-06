# Refusal protocol

Every condition under which bootstrapper refuses, blocks, or skips — what each prints and which result line it ends with. Single source for this copy so strings stay consistent.

The skill never prompts. Three categories:

- **ERROR** — the skill cannot do its job with the given input (missing hand-off, unknown starter, no cwd). Prints the message, ends with `RESULT: error <code>`, changes nothing.
- **BLOCK** — the repository is in a state where scaffolding could damage or confuse existing work. Prints the message, ends with `RESULT: blocked <code>`, changes nothing. Resolving it is the orchestrator's or a human's job; the skill never deletes, moves, or overwrites existing files to get past a block.
- **SKIP** — the work is already done. Prints the message, ends with `RESULT: skipped <code>`, changes nothing.

Guards run in Step 0 in this order: (a) → (b) → (c) → (f) → (d). Guard (e) runs at Step 4.

## (a) Missing hand-off — ERROR `handoff-not-found`

**Trigger**: `test -f <handoff-path>` returns non-zero.

**Print**:

```
Bootstrapper requires a tech-stack hand-off at `<handoff-path>`. Produce it with /10m-tech-stack-selector, then re-run /10a-bootstrapper.
RESULT: error handoff-not-found
```

No fallback. The conversation transcript is not a substitute — the contract is the file on disk.

## (b) `starter_id` not in registry — ERROR `registry-drift`

**Trigger**: hand-off frontmatter `starter_id` does not match any key under `starters:` in `../10m-tech-stack-selector/references/starter-registry.yaml`.

**Print** (substitute `<id>`):

```
Registry drift detected: `<id>` is not in the starter registry. Either the hand-off was hand-edited, or the registry changed after the hand-off was written. Regenerate context/foundation/tech-stack.md against the current registry, or add the starter to the registry in /10m-tech-stack-selector (bootstrapper consumes that registry; it does not own it).
RESULT: error registry-drift
```

Do not attempt to resolve the `starter_id` to anything else.

## (c) Missing cwd — ERROR `no-cwd`

**Trigger**: the current working directory does not exist or is not writable. Bootstrapper scaffolds INTO cwd; it never creates a parent project directory. In chain-mode this is practically unreachable (the hand-off lives in cwd). Defensive check only.

**Print**:

```
Bootstrapper scaffolds into the current working directory, which does not exist or is not writable.
RESULT: error no-cwd
```

## (f) Leftover scaffold directory — BLOCK `stale-scaffold-dir`

**Trigger**: `.bootstrap-scaffold/` exists in cwd (left in place by an earlier failed run for inspection).

**Print**:

```
A `.bootstrap-scaffold/` directory from an earlier failed run is still present. Inspect it (see the latest context/changes/bootstrap-verification/verification.md), remove it, then re-run /10a-bootstrapper.
RESULT: blocked stale-scaffold-dir
```

Do not delete it automatically — it is the evidence of the earlier failure.

## (d) Populated cwd — SKIP `already-bootstrapped` or BLOCK `populated-cwd`

**Trigger**: cwd already contains a scaffold-shaped fingerprint. Detect by checking for any of:

- `package.json` (JS family)
- `Cargo.toml` (Rust)
- `Gemfile` (Ruby)
- `pyproject.toml` or `requirements.txt` (Python)
- `go.mod` (Go)
- `pom.xml` or `build.gradle` (Java)
- `composer.json` (PHP)
- `*.csproj` (anywhere in cwd, .NET)
- `pubspec.yaml` (Dart)

`context/` contents never count as fingerprints. If no fingerprint is found, the guard passes.

If a fingerprint is found, read `context/changes/bootstrap-verification/verification.md` (if present):

- **Log exists with `phase_3_status: ok` AND its `starter_id` equals the hand-off's `starter_id`** → SKIP:

  ```
  This directory was already bootstrapped with <starter_id> (log: context/changes/bootstrap-verification/verification.md, <bootstrapped_at>). Nothing to do.
  RESULT: skipped already-bootstrapped <starter_id>
  NEXT: /10a-roadmap
  ```

- **Otherwise** (no log, a `failed` log, or a different `starter_id`) → BLOCK:

  ```
  This directory already contains project files (<files>) that were not produced by a successful bootstrap of <starter_id>. Scaffolding a starter on top of an existing project would leave a tangle of `.scaffold` siblings. Bootstrap into an empty directory, or remove the existing project files deliberately, then re-run /10a-bootstrapper.
  RESULT: blocked populated-cwd
  ```

  If the log names a different `starter_id`, add the line `Previously bootstrapped starter: <old_starter_id>. Swapping starters in place needs a human decision.` before the result line.

## (e) `verification.md` already exists — KEEP and continue (Step 4)

**Trigger**: at Step 4, `context/changes/bootstrap-verification/verification.md` already exists (in practice: an earlier run failed, since a successful same-starter run is caught by (d) as a skip).

**Action**: move the existing file to the next free `verification-vN.md` in the same folder (N starts at 2; never overwrite an existing file), then write the new log at `verification.md` so the latest log always lives at the fixed path. Queue the warning `Prior verification log kept as verification-v<N>.md.` No prompt, no abort path.

## CLI failure is HARD-STOP — ERROR `scaffold-failed`

When the scaffold CLI exits non-zero in Step 2:

- Leave `.bootstrap-scaffold/` in place for inspection.
- Write a partial `verification.md` with `phase_3_status: failed` and the captured CLI output.
- End with `RESULT: error scaffold-failed`.

Detail in `scaffold-merge.md`. A re-run is then blocked by (f) until the leftover directory is inspected and removed.

## Why these are the only stops

Every other surface is WARN-AND-CONTINUE:

- Stale starter (pre-scaffold verification): warn, scaffold proceeds.
- CRITICAL audit findings: warn, scaffold proceeds — the orchestrator or a human decides what to do about vulnerabilities; counts are in the result line.
- Audit tool unavailable for this language family (`java`, `php`, `dart`, `multi`): log a "no built-in audit" note, proceed.

The principle: stop only when bootstrapper genuinely cannot do its job, or when proceeding could damage existing work. Otherwise, inform and record.
