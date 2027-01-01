# Implementation log: classify-one-source

## Run 2027-01-01 — phases 1–3

- Result: in progress (phases 1–2 done)

### Adaptations
- Phase 1: Expected: test fakes defined inside the test files. Found: three test modules need the same valid payload and page. Why this matters: copies would drift. Action: adapted — shared helper `tests/refresh_fakes.py` (not in the plan's file list).
- Phase 2: Expected: `FetchContentError` for an unsupported type or undecodable body only. Found: a page whose text comes out empty (for example, rendered by script) would be classified as "no limitations". Why this matters: S-04 would then delete every record of that source. Action: adapted — a page without text also raises `FetchContentError`.
- Phase 2: Expected: `resolve_claude_binary` returns what `shutil.which` finds. Found: the CLI runs in a temporary directory, where a relative path does not resolve. Why this matters: a relative `REFRESH_CLAUDE_BIN` would pass the pre-flight check and then fail the run. Action: adapted — the absolute path is returned.
