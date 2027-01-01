# Implementation log: classify-one-source

## Run 2027-01-01 14:54 — phases 1–3

- Result: `RESULT: implemented classify-one-source (phases: 3/3, commits: 3, adaptations: 5, manual-pending: 1, warnings: 3)`

### Adaptations
- Phase 1: Expected: test fakes defined inside the test files. Found: three test modules need the same valid payload and page. Why this matters: copies would drift. Action: adapted — shared helper `tests/refresh_fakes.py` (not in the plan's file list).
- Phase 2: Expected: `FetchContentError` for an unsupported type or undecodable body only. Found: a page whose text comes out empty (for example, rendered by script) would be classified as "no limitations". Why this matters: S-04 would then delete every record of that source. Action: adapted — a page without text also raises `FetchContentError`.
- Phase 2: Expected: `resolve_claude_binary` returns what `shutil.which` finds. Found: the CLI runs in a temporary directory, where a relative path does not resolve. Why this matters: a relative `REFRESH_CLAUDE_BIN` would pass the pre-flight check and then fail the run. Action: adapted — the absolute path is returned.
- Phase 3: Expected: `--tools ""`, `--safe-mode` and `--strict-mcp-config` isolate the session. Found: Claude Code still expands `@/some/path` in the prompt, so a page could bring a local file into the session (a canary file was reported 2 of 2 times). Why this matters: anyone can comment on the listed GitHub issues, and S-04 will publish findings. Action: adapted — the child environment sets `CLAUDE_CODE_DISABLE_ATTACHMENTS=1` and the argv adds `--settings {"permissions": {"deny": ["Read"]}}`; afterwards the canary was reported 0 of 2 times. Changes `refresh/claude_code.py` from Phase 2. `--disallowedTools Read` and the permission modes do not prevent it.
- Phase 3: Expected: README says `--min-interval-hours 0` on a preview keeps it from blocking the next run. Found: the guard uses the interval of the run being started, so a preview blocks later default runs for 24h whatever its own interval was. Why this matters: the first S-04 run would be skipped unexpectedly. Action: adapted — README states the actual rule. The same wrong statement remains in the plan (Phase 3 §4) and the brief (Key Decisions, Open Risks).

### Manual verification pending (human checklist)
- 3.8 Real classification smoke run against the Azure Firewall known-issues page on a disposable database

Observed by the agent for 3.8 (the row stays open for a human): disposable PostgreSQL 16 with the 93 curated records, Claude Code 2.1.358, default model. Exit 0 in 109 s; 64 findings accepted, 0 rejected; run row `succeeded` with a 48,951-character summary; `sources` and `limitations` identical before and after; no database URL, password or prompt text in the output. The isolation check (item 8) printed `"tools":[]` and `"mcp_servers":[]`. Still to do by a human: item 3, comparing findings with the page in a browser, and a run on the operator's own machine.

### Warnings
- 13 of the 64 accepted quotes span table cells and contain the ` | ` separator. They match the extracted text, but searching for them in a browser finds nothing. Decide in S-04 whether such quotes may be stored.
- 2 of the 64 findings are labelled `supported` although they state a limit ("scales up to a maximum of 20 instances") or an upcoming block. The prompt may need tuning before S-04 applies findings.
- Nothing measures which limitations the classifier misses. S-04 deletes records that are missing from a run.
