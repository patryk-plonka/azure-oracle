<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Verifiable Railway Releases from Main

- **Plan**: context/changes/deploy-pipeline/plan.md
- **Scope**: Full plan (4 of 4 phases)
- **Date**: 2026-12-31
- **Reviewer**: /10a-impl-review (autonomous triage)
- **Reviewed commits**: da72575, 0ba31d5, 4d2fbc1
- **Verdict**: NEEDS ATTENTION
- **Verdict after fixes**: NEEDS ATTENTION
- **Findings**: 0 critical, 6 warnings, 2 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | WARNING |
| Scope Discipline | PASS |
| Safety & Quality | WARNING |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | WARNING |

## Success criteria

- Automated (run before any fix, against disposable PostgreSQL 16):
  - `uv run ruff check .` and the Phase 1 file subset — pass
  - `uv run mypy .` and the Phase 1 file subset — pass
  - `uv run pytest tests/ -v --cov --cov-branch` — pass, 221 tests, 89% coverage (floor 88%). Run as four parallel shards, one database each, with coverage combined.
  - `git check-ignore --no-index .github/workflows/deploy-production.yml` returns nonzero — pass
  - No active Fly.io or manual-deploy handoff statements; one `## Progress` section — pass
- Automated, after fixes: all of the above pass; 244 tests, 90% coverage. actionlint is clean on both workflows.
- Manual (pending human verification): none; every Manual row is `[x]`. Rows 4.4-4.8 have no recorded evidence, see F6.

## Findings

### F1 — Re-running a failed release can never pass

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Safety & Quality
- **Location**: verify_release.py:115-129
- **Detail**: GitHub reuses the same SHA on a re-run, so a second Railway deployment gets the same `cliMessage`. The verifier requires exactly one match before it looks at status, so FAILED + SUCCESS and REMOVED + SUCCESS both end in `railway_deployment_ambiguous`. The re-run has already deployed and migrated by then. The plan asks to cross-check "the newest service deployment". Railway CLI 5.30.1 prints no deployment ID in attached JSON mode (`src/commands/up.rs`), so the ID cannot be used instead.
- **Fix A ⭐ Recommended**: Select the newest deployment whose message is the SHA; stay ambiguous on a timestamp tie or when another match is also `SUCCESS`.
  - Strength: Matches the plan's wording and keeps the existing two-SUCCESS test unchanged. Sound because `up` must report success for this attempt and releases are serialized.
  - Tradeoff: Correlation now also depends on `createdAt`.
  - Confidence: HIGH — uses only fields already seen in production.
  - Blind spot: If Railway still lists the replaced deployment as `SUCCESS` when the list is read, a re-run stays red.
- **Fix B**: Put the run ID and attempt into the deployment message.
  - Strength: Exact per-attempt match.
  - Tradeoff: Changes the provider record format.
  - Confidence: MED — whether Railway stores a longer message untruncated is unverified, and truncation would fail every release.
  - Blind spot: Only a production release can prove it.
- **Decision**: FIXED (Fix A ⭐, auto)
- **Applied edit**: verify_release.py — newest match by `createdAt`, ambiguous on a tie or a second `SUCCESS`; re-run tests added; deploy-plan.md step 7 and plan addendum updated

### F2 — Re-running an old run can put older code back in production

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Safety & Quality
- **Location**: .github/workflows/deploy-production.yml:22-26
- **Detail**: Nothing compares the triggering SHA with current `main`. If run A fails, B deploys, and A is re-run, A's code replaces B's. Today F1 usually turns that run red, but only after the old code is live; fixing F1 alone would make it green.
- **Fix**: On `github.run_attempt > 1`, stop before the upload unless the SHA is still the head of `main`.
  - Strength: Closes the gap F1 would widen; works with the existing `contents: read`.
  - Tradeoff: An old run can no longer be used as a rollback. The runbook already uses the Railway dashboard for that.
  - Confidence: MED — logic tested locally with a stub `gh`; not run on a GitHub runner.
  - Blind spot: A push landing between the check and the upload is not caught, but that push then deploys next.
- **Decision**: FIXED (auto)
- **Applied edit**: deploy-production.yml — `Refuse to re-run a superseded release` step before the upload; contract test, runbook triage step and plan addendum added

### F3 — No timeouts, so one hang can block releases for hours

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Safety & Quality
- **Location**: .github/workflows/deploy-production.yml:18, .github/workflows/pr-quality.yml:12-46
- **Detail**: No job or step sets `timeout-minutes`, and `railway up` has no overall limit. A hang lasts until GitHub's 6-hour job limit while holding the `railway-production` group, so a hotfix would wait behind it. The three hosted deploy jobs took 60-75 seconds and quality jobs under 50 seconds.
- **Fix**: Add `timeout-minutes`: `railway up` 20, correlate 5, verify 5, deploy job 40, each quality job 15; assert them in tests.
- **Decision**: FIXED (auto)
- **Applied edit**: deploy-production.yml, pr-quality.yml — `timeout-minutes` on jobs and Railway/verifier steps; tests and plan addendum added

### F4 — Evidence omits the deployment ID when Railway reports a failure

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Adherence
- **Location**: verify_release.py:333-336
- **Detail**: On `failed` or `crashed`, `_load_up_status` raises before the deployment list is read, so the evidence has no Railway record. That is the likeliest failure (a crashing migration), and the runbook then sends the operator to that deployment.
- **Fix**: When `up` reported a terminal status, record the matching deployment first, then fail with the same code. Record nothing when `up` gave no terminal status, because the newest match could belong to an earlier attempt.
- **Decision**: FIXED (auto)
- **Applied edit**: verify_release.py — a failed or crashed `up` records its deployment before failing with the same code; tests added

### F5 — Workflow contract tests miss mistakes the plan says they cover

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Adherence
- **Location**: tests/test_pr_workflows.py:109-125, 301-321
- **Detail**: The current workflow is correct, but the guards have holes. `release.json` is not in the trackable list, so ignoring it would pass tests and ship `unknown`. The forbidden list names `GITHUB_CLIENT_SECRET`, while the real variable is `GITHUB_OAUTH_CLIENT_SECRET` and is not matched. A job-level `RAILWAY_TOKEN`, a mutable `setup-uv` in the deploy job, and `continue-on-error` on the verifier also passed all tests.
- **Fix**: Add assertions for each of the five cases.
- **Decision**: FIXED (auto)
- **Applied edit**: tests/test_pr_workflows.py — assertions for all five cases; each was confirmed to fail when the mistake is introduced

### F6 — Manual rows 4.4-4.8 are ticked with no recorded evidence

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Success Criteria
- **Location**: context/changes/deploy-pipeline/plan.md (Progress 4.4-4.8), context/deployment/deploy-plan.md:183-200
- **Detail**: Phase 4 is "complete only after the human records the non-secret evidence". No SHA, run URL, deployment ID, or rollback record is in the repository, and all nine runbook checklist boxes are open. GitHub shows three release runs: da72575 failed, 0ba31d5 and 4d2fbc1 passed. The rows were ticked at 16:19 UTC on 2026-08-26, before the second green run started at 17:07 UTC. No evidence artifact is listed any more.
- **Fix**: Record the operator's evidence for 4.4-4.8 in a plan addendum and tick the runbook checklist.
  - Strength: Restores the audit trail the change was built to provide.
  - Tradeoff: Needs facts only the operator and Railway have.
  - Confidence: HIGH — the gap itself is verifiable.
  - Blind spot: The checks may well have been done and simply not written down.
- **Decision**: WAIVED by the owner on 2026-12-31 — no evidence was recorded (triage had left it NOT APPLIED)
- **Follow-up**: follow-ups/review-fixes.md

### F7 — Some malformed inputs crash the verifier and leave no evidence

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Safety & Quality
- **Location**: verify_release.py:52-68, 213-216
- **Detail**: Only `VerificationError` writes evidence. A non-UTF-8 `/version` body raises `UnicodeDecodeError`, a bad port in `APPLICATION_URL` raises `ValueError`, and a trailing newline raises `httpx.InvalidURL`. A valid URL with an explicit `:443` is wrongly rejected as cross-origin.
- **Fix**: Parse the base URL with `httpx.URL`, map its errors to `invalid_base_url`, and catch `ValueError` on JSON decoding, as `pr_review.py` does.
- **Decision**: FIXED (auto)
- **Applied edit**: verify_release.py — `httpx.URL` parsing mapped to `invalid_base_url`, `ValueError` on decoding; tests added

### F8 — Docs promise a release per push, and one line contradicts the runbook

- **Severity**: 👁 OBSERVATION
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Plan Adherence
- **Location**: README.md:41-45, README.md:164, context/deployment/deploy-plan.md:22-27, 99-104
- **Detail**: GitHub keeps one pending run per concurrency group and cancels older pending ones, so three quick pushes skip the middle one. The README and runbook say every push deploys. README line 164 says Railway receives only `DATABASE_URL`, contradicting lines 67-68. The runbook says the deploy job enters the concurrency group; the whole workflow does.
- **Fix A ⭐ Recommended**: Correct the docs and record the behaviour in a plan addendum.
  - Strength: No production behaviour change; the newest commit already contains the skipped one.
  - Tradeoff: A skipped commit has no release evidence of its own.
  - Confidence: HIGH — documented GitHub default.
  - Blind spot: None significant.
- **Fix B**: Set `queue: max` so every push deploys in order.
  - Strength: Meets the plan's literal wording.
  - Tradeoff: Slower delivery of the newest commit after a burst.
  - Confidence: MED — not exercised here.
  - Blind spot: Migrations then run once per queued commit.
- **Decision**: FIXED (Fix A ⭐, auto)
- **Applied edit**: README.md, deploy-plan.md — queue behaviour, concurrency scope and database variable wording; plan addendum added

## Considered, not raised

- If the Railway log or status stream drops, `up` may report no terminal status and a live release is marked failed. The plan requires a terminal status, and after F1 a re-run recovers it.
- httpx timeouts apply per read, so a slow response can outlast the 90-second budget. The F3 step timeout bounds it.

## Lesson candidates

- F6 — recording evidence next to ticked manual rows; extends the existing "Make Manual Checks Explicit" lesson.

## Warnings

- The unmerged branches `docs/deploy-pipeline-handoff` and `docs/refresh-run-guard-plan` already archive this change (121a697, 2026-12-06) without an implementation review.
- No implementation-log.md exists, so no adaptations were logged.
- Progress SHAs are pre-squash commits that are not in `main` history.
- F6 not applied: it needs evidence only the operator and Railway have.
- The workflow changes (F2, F3) have not run on GitHub. The first push to `main` after merging exercises F3; F2 runs only on a re-run.
- Merging with `docs/refresh-run-guard-plan` now also conflicts in README.md, deploy-plan.md and verify_release.py. Its new `audit` job needs `timeout-minutes: 15` to pass the F3 test.
