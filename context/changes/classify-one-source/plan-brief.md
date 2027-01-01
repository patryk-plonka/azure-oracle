# Classify One Source — Plan Brief

> Full plan: `context/changes/classify-one-source/plan.md`
> Roadmap item: `S-03: operator can run the workflow with the coding-agent option against one source and see its extracted, classified, and rejected findings`
> Planned autonomously by /10a-plan, with no interview. Review "Key Decisions" first.

## What & Why

The refresh run gets its first real body. It fetches one listed source page, has the operator's Claude Code session extract and classify the limitations on it, and validates every finding: full provenance, known field values, and a quote that is actually on the page. It then shows the accepted findings and the rejected ones with reasons. Nothing is applied yet, so extraction quality can be judged before S-04 lets any record change or be deleted.

## Starting Point

`run_refresh` already guards, records and finishes a run around an empty body seam (`refresh/workflow.py:20`). The source list exists in `refresh_sources`, and `RunSummary` already carries `rejected` reasons. There is no fetcher, classifier interface or finding model yet.

## Desired End State

`uv run python -m refresh --source-url <listed url> --min-interval-hours 0` runs `claude -p` headless with no tools or MCP servers and prints the source, the accepted findings (marked "not applied") and the rejected findings with reasons. The run row is `succeeded` with the findings in `summary_json`. `sources` and `limitations` are untouched, and a test proves it.

## Key Decisions

| Decision | Choice | Why (1 sentence) | Alternatives not taken | Source | Confidence |
| -------- | ------ | ---------------- | ---------------------- | ------ | ---------- |
| Scope boundary [D] | Fetch, classify, validate and report for one source. No writes to `sources`/`limitations`, no migration; GitHub-specific fetch paths left to S-05 | Roadmap S-03 outcome: "Nothing is applied yet"; reconcile/apply is S-04 | Also apply accepted findings — collapses S-03 into S-04 and loses the read-only quality check | Roadmap | high |
| Coding-agent integration [S] (roadmap Unknown) | Headless `claude -p --output-format json --json-schema … --tools "" --safe-mode --strict-mcp-config --system-prompt … --no-session-persistence`, page via stdin, temporary cwd, env stripped of application secrets, behind a `Classifier` protocol. The binary is resolved inside the `claude-code` backend factory | Fully scriptable and testable with a fake runner. No built-in tools and no MCP servers means page content cannot make it act. Uses the operator's existing session auth (`--bare` would not) | Interactive hand-off (write prompt file, operator pastes the answer back) — not automatable, breaks unattended runs; Claude Agent SDK — new dependency for the same subprocess; `--tools ""` as the only isolation — user MCP tools still load | Review (F1, F2) | high |
| Source selection [D] (roadmap Unknown) | `--source-url` required on a run and must be on the list (checked before a run row exists). Recommended first target: Azure Firewall known-issues page | One explicit page per run is the smallest form of "one source". The Firewall page is a small Learn page that avoids the huge subscription-limits table and the GitHub layouts | Default to the first listed source — silent, order-dependent choice; process all sources — that is S-05 | Plan | medium |
| Validation rules [S] | Strict per-finding Pydantic (no coercion). Required: `source_url`, `quote`, `confidence`, `verification_state`. `source_url` must equal the fetched URL; `verification_state` must be `verified`; quote must be at least 15 characters and appear in the page text (NFKC + whitespace-collapsed, case-sensitive); database column lengths enforced; exact duplicates rejected. Enums copied from the existing dataset; `confidence` ∈ {high, medium} | AGENTS.md "reject (do not coerce)" plus the PRD provenance guardrail. The API serves only `verified` (`main.py:472`). Per-finding results give FR-009 its reasons | Validate the whole response at once — one bad finding loses all; case-insensitive / fuzzy quote match — weakens the only write gate S-04 will have; no minimum quote length or column limits | Review (F3, F4, F9) | high |
| Fetch & page text [S] | httpx GET (30 s, streamed ≤ 5 MB, https on every hop, same host after redirects), stdlib `HTMLParser` text from `<main>` with each table row on one line, cells joined by ` | `. Over 400k chars or any HTTP/content error **fails the run** instead of truncating. The same text feeds both the prompt and the quote check | No new dependency. Failing instead of truncating protects S-04's delete-if-missing from a partial page | BeautifulSoup/readability — new dependency for little gain; truncate large pages — partial findings would later delete valid records; checking only the final URL's scheme | Review (F7, F8) | medium |
| Run recording [S] | A classification run is an ordinary `succeeded` run that counts for the guard. Accepted findings, rejections and source go into `summary_json` (new defaulted `RunSummary` fields). No `--dry-run` flag, no new status. README says to use `--min-interval-hours 0` for previews | Reuses S-01's lifecycle and needs no migration. The S-01 README already uses the same workaround | New `preview` status — needs a check-constraint migration; `--dry-run` that skips recording — breaks "every run is recorded" | Plan | medium |
| Testing approach [S] | Fake `Classifier`, fake subprocess runner, respx for HTTP. PostgreSQL CLI run with SQL capture asserting only `refresh_runs` is written and a `sources`/`limitations` snapshot is unchanged | AGENTS.md: tests never call a real LLM or fetch real pages, and the quote check is unit-tested. Follows the S-01/S-02 boundary-test pattern | Recorded real LLM responses — brittle and drift-prone | Plan (AGENTS.md) | high |

(Source `Plan` = recommended option taken by this run from codebase evidence or as the conservative default. Every `low` row and every `[D]` row sourced `Plan` is also listed under Open Risks. To override a decision, edit the row, set Source to `Human`, and re-run after a plan review — `Human` rows are kept.)

## Scope

**In scope:**
- `refresh/findings.py` (finding model, enums, `Classifier` protocol, JSON schema)
- `refresh/validation.py` (per-finding validation, quote check)
- `refresh/fetch.py` (fetch + HTML-to-text)
- `refresh/claude_code.py` (headless backend)
- `refresh/classify_run.py` (run body)
- `RunSummary` `sources`/`findings` fields and rendering
- `get_source`
- CLI `--source-url` with pre-flight checks
- README and `.env.example`
- Unit, CLI and PostgreSQL tests, including the write boundary

**Out of scope:**
- Apply/reconcile/delete and `verified_at` updates (S-04)
- Multiple sources and GitHub-specific fetch (S-05)
- Hosted LLM backend (S-06)
- Schema changes, a dry-run flag, record matching or stable IDs

## Architecture / Approach

The CLI pre-flight step normalizes `--source-url`, builds the classifier (which resolves the `claude` binary) and looks up the source in `refresh_sources`, all before any run row exists. Then `run_refresh(…, body)` runs the body: `fetch_page` → `PageText`, then `ClaudeCodeClassifier.classify` → `RawClassification` (untrusted JSON), then `validate_findings` → accepted + rejected, then `RunSummary(sources, findings, rejected)`. That summary is stored in `summary_json` and rendered. Validation sits outside the backend, so the S-06 hosted backend inherits the same rules.

## Phases at a Glance

| Phase     | What it delivers       | Key risk                  |
| --------- | ---------------------- | ------------------------- |
| 1. Findings contract and validation | Finding model, enums, `Classifier` protocol, per-finding validation + quote check, summary fields | Enum or normalization drift from the existing dataset |
| 2. Fetcher and Claude Code backend | respx-tested page fetch/text extraction; fake-runner-tested `claude -p` backend | Real envelope key or page markup differs from what the fakes assume |
| 3. Run body, CLI, docs | `--source-url` run end-to-end, write-boundary proof, README | Existing S-01 CLI tests need updating for the now-required flag |

**Prerequisites:** S-01 (`refresh-run-guard`) and S-02 (`refresh-source-list`) are done and archived. For the manual smoke run: `claude` installed and logged in, and network access to `learn.microsoft.com`.
**Complexity:** MEDIUM. Several new modules and two external integrations (HTTP and a subprocess LLM), but no schema change and an established run lifecycle to plug into.

## Open Risks & Assumptions

- **Assumption [D]:** S-03 requires an explicit `--source-url`, and the first target is the Azure Firewall known-issues page. The roadmap left "which source page" to the user.
- **Assumption:** headless `claude -p` is an acceptable reading of "run its LLM steps through the operator's coding-agent session". The roadmap left the integration style to the user. An interactive hand-off was not chosen.
- The structured-output key (`structured_output`) was confirmed on Claude Code 2.1.358 during the plan review, but no automated test proves it. Manual step 3.8 re-checks it and gives the fix-up procedure.
- The isolation flags need a Claude Code version that has `--safe-mode`. An older CLI fails the run instead of running unisolated. Manual step 3.8 includes an isolation check.
- For S-04: alias search needs an exact service name (`main.py:475`, `query.py:8-10`), and the prompt gives no service vocabulary. A variant name would be stored but missed by alias searches.
- Learn tables become `cell | cell` text, and the LLM must quote that rendering verbatim. If it paraphrases table rows, many findings will be rejected as "quote not found". That is visible in the smoke run and tunable in the prompt.
- A classification run counts as `succeeded` for the 24h guard. Previews without `--min-interval-hours 0` delay the first S-04 applied run.
- GitHub-hosted sources are fetched as plain HTML here. Their quality is not judged until S-05.
- LLM output quality (missed or wrongly classified limitations) is judged by the operator in the smoke run. Nothing is applied, so a bad run is harmless.

## Warnings

- None.

## Success Criteria (Summary)

- The operator runs one command against a listed page and sees accepted findings with quotes, plus rejected findings with a reason each.
- Every accepted finding's quote is on the fetched page, and every finding without full provenance is rejected, never applied.
- The run is recorded with its findings, and `sources`/`limitations` remain unchanged, proven by an automated write-boundary test.
