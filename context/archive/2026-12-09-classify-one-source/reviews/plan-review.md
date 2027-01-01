<!-- PLAN-REVIEW-REPORT -->
# Plan Review: Classify One Source

- **Plan**: context/changes/classify-one-source/plan.md
- **Mode**: Deep
- **Date**: 2026-12-31
- **Reviewer**: /10a-plan-review (autonomous triage)
- **Verdict**: REVISE
- **Verdict after fixes**: SOUND
- **Findings**: 1 critical, 5 warnings, 4 observations

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| End-State Alignment | PASS |
| Lean Execution | PASS |
| Architectural Fitness | WARNING |
| Blind Spots | FAIL |
| Plan Completeness | WARNING |

## Grounding

Grounding: 12/12 paths ✓, 14/14 symbols ✓ (two line numbers off by one after 94ff62b, corrected), brief↔plan ✓, Progress↔Phase ✓.

Checked by running it, not only by reading:
- Claude Code 2.1.358 returns the schema-constrained object under `structured_output`, with `is_error` alongside. This also works when started from inside another Claude Code session. The plan had this as an unproven assumption.
- The recommended Azure Firewall page answers 200 `text/html`, has one `<main>`, and yields about 23,000 characters of text.
- One trial of the revised contract on that page (Haiku, isolation flags, full `Finding` schema, capped at 12 findings) took 12 seconds. All 12 findings passed the schema, and every quote was on the page. This shows the approach works; it does not measure how many limitations are missed.
- All 15 listed sources answer 200 without redirects and are under both size limits (largest: 1.5 MB, 203,000 characters).

## Findings

### F1 — `--tools ""` does not isolate the classifier

- **Severity**: ❌ CRITICAL
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Current State Analysis, Key Discoveries, Phase 2 §2, manual step 3.8
- **Detail**: The plan relies on "no tools, so untrusted page content cannot make it act". `--tools ""` removes built-in tools only. Run with the plan's exact flags, the session loaded 25 user-level MCP servers and offered 4 MCP tools, including `mcp-exec` and `code-mode-run`, with `permissionMode: bypassPermissions` taken from user settings. It also read the operator's personal `CLAUDE.md`. A page containing injected instructions could therefore run tools as the operator.
- **Fix**: Add `--safe-mode` and `--strict-mcp-config` to the argv, assert them in tests, strip the application's other secrets from the child environment, and add an isolation check to manual step 3.8.
  - Strength: Tested here: no MCP servers, no MCP tools, no personal `CLAUDE.md`, structured output still works. An older CLI without the flag exits non-zero, so it fails closed.
  - Tradeoff: Needs a CLI recent enough to have `--safe-mode`.
  - Confidence: HIGH — measured before and after.
  - Blind spot: Admin-managed settings still apply in safe mode.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §2 argv gains `--safe-mode` and `--strict-mcp-config`, never retried without them; env also drops `TOKEN_HASH_SALT`, `GITHUB_OAUTH_*` and `RAILWAY_TOKEN`; argv and env tests extended; manual 3.8 step 8 (isolation check) added; Current State, Key Discoveries, README contract and brief updated.

### F2 — The `claude` binary check sits outside the backend

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Architectural Fitness
- **Location**: Phase 2 §2, Phase 3 §3
- **Detail**: `main()` calls `resolve_claude_binary` for every run, before the injected `classifier_builder`. Tests that inject a fake classifier would still need `claude` installed: they pass on the operator's machine and exit 2 in CI. The S-06 hosted backend would need the binary too, although the plan says S-06 only adds a factory branch.
- **Fix**: Resolve the binary inside the `claude-code` branch of `build_classifier(backend, env)`; `main()` calls the builder first and maps `ClaudeCodeUnavailable` to exit 2.
  - Strength: Keeps the "no run row on a missing binary" rule and makes the fakes sufficient.
  - Tradeoff: None beyond the changed signature.
  - Confidence: HIGH — confirmed against the current CLI tests.
  - Blind spot: None significant.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 3 §3 → `build_classifier(backend, env)` resolves the binary in its `claude-code` branch; `main()` maps `ClaudeCodeUnavailable` to exit 2; tests with fakes must pass without `claude`.

### F3 — Allowed values never reach the JSON schema

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Phase 1 §1
- **Detail**: Enums are enforced by field validators, so `model_json_schema()` emits a plain `{"type": "string"}` and `--json-schema` does not constrain them. Bad values would only surface as rejections. A `StrEnum` is not an alternative: strict mode rejects plain strings for it. The planned test "the enum sets equal `seed.SUPPORTED_VALUES`" cannot pass as worded, because that is a dict with four keys.
- **Fix**: Declare the fields as `Literal[...]`, derive the sets from them, test that the schema lists the values, and compare with `seed` per key.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 1 §1 → `Literal` types with derived sets; tests compare with `seed` per key and check `enum` in the schema.

### F4 — Findings have no length limits, but the database does

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 1 §1
- **Detail**: `service`, `environment`, `region`, `sku_tier`, `auth_mode` and `network_mode` are `String(255)` (`models.py:45,51-55`). `Finding` has no maximum. An overlong value would pass the gate that S-04 relies on as its only check, then fail the insert.
- **Fix**: Add `max_length=255` to those six fields, with a test.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 1 §1 → `max_length=255` on the six fields; 256-character test added.

### F5 — Model-controlled text reaches rejection reasons and the terminal

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 1 §2 and §3
- **Detail**: The plan says error `loc` never contains input. With `extra="forbid"`, the `loc` of an unexpected key is that key's name, which the model chooses. `service` and `quote` are also printed raw, so escape sequences would reach the terminal. `onboarding_cli.py:24-26,84-86` already strips them, but `refresh/` may not import it.
- **Fix**: Report unknown keys as `unexpected field`, add a small `safe_terminal_text` helper in `refresh/summary.py` for printed values and `<service>`, and extend the sentinel test to keys.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 1 §2 rule 1 → fixed text `unexpected field`; `safe_terminal_text` added to §3 and used for `service` and `quote`; sentinel test covers a value and a key; escape-sequence tests added.

### F6 — The CLI test rework is understated

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Phase 3 §5
- **Detail**: Six existing tests in `tests/test_refresh_cli.py` call `main()` without a subcommand (lines 66, 80, 103, 123, 168, 210/213). Passing `--source-url` and fakes is not enough: `_no_db` (`:31`) raises when `get_source` opens a session, `fake_run_refresh` (`:41`) takes no `body`, and the database test needs the URL listed because `clean_test_database` empties `refresh_sources`. `captured_sql` also listens only to the test engine and must be cleared after pre-populating.
- **Fix**: List the tests and these traps in Phase 3 §5.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 3 §5 → the six tests by line, the `_no_db`, `fake_run_refresh` and source-list traps, and the `captured_sql` engine and clear rules.

### F7 — Table rows on the target page would be split across lines

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Phase 2 §1
- **Detail**: Block elements end a line, and cells are joined with ` | `. The plan does not say what happens to blocks inside a cell. On the recommended page, which is mostly tables, a prototype of the contract produced no single-line rows.
- **Fix**: State that source whitespace collapses to a space and that block elements inside a cell become a space, so each row is one line. Cover both in the fixture.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §1 → source whitespace collapses, blocks inside a cell become a space, one line per row; fixture extended. A prototype of this rule gives 64 single-line rows for the page's 64 rows.

### F8 — Fetch checks look only at the final URL and the finished body

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 2 §1
- **Detail**: An intermediate `http://` hop goes unnoticed, and a redirect to another host would be recorded as evidence under the listed URL. The size limit does not say it applies while reading.
- **Fix**: Require https on every hop and the listed host on the final URL, and stop reading the streamed body at the limit.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §1 → https on every hop, same host, streamed read that stops at the limit; redirect tests extended. None of the 15 listed sources redirects today, so none is broken by this.

### F9 — A one-word quote passes the provenance gate

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Blind Spots
- **Location**: Phase 1 §2
- **Detail**: Any substring of the page counts as a quote, so `Azure` would be accepted as evidence. The shortest quote in the 93 curated records is 25 characters.
- **Fix**: Reject quotes under 15 characters after normalization, within rule 4.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 1 §2 rule 4 → `MIN_QUOTE_CHARS = 15` with its own reason; test added.

### F10 — Two details the implementer would have to guess

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Plan Completeness
- **Location**: Phase 2 §2 (`SYSTEM_PROMPT`), Phase 3 §4
- **Detail**: The prompt's confidence rule skips `github_docs_repo`; the curated data rates all five such records `high`. The README also has run commands without `--source-url` (lines 27-28) and an exit-code list (line 41) that the plan does not name.
- **Fix**: Give the confidence rule per `source_type`, and name the README passages to update.
- **Decision**: FIXED (auto)
- **Applied edit**: Phase 2 §2 → confidence rule per `source_type`; Phase 3 §4 → README passages named, plus the `setx` restriction that `tests/test_onboarding_cli.py:635` enforces.

## Warnings

- For S-04, not fixed here: alias search needs an exact service name (`main.py:475`, `query.py:8-10`), and the prompt gives no service vocabulary. A variant name would be stored but missed by alias searches.
