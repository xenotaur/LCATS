---
execution_id: 2026_11_28_18_16_28_WI_PROMOTE_0133_STORY_BINDING_CHECK_REVIEW
prompt_id: PROMPT(AD_HOC:WI_PROMOTE_0133_STORY_BINDING_CHECK_REVIEW)[2026-11-28T18:13:25+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_11_24_03_18_26_WI_PROMOTE_0133
pr: https://github.com/xenotaur/LCATS/pull/559
commit: 7ca28e7bde33071ec8bd8176403761a060319729
agent: claude_app
instruction_source: https://github.com/xenotaur/LCATS/pull/559
session_transcript: claude-app:6a2dbae2-adca-4a2a-92fe-2e95d3b2a4e0
created_at: 2026-11-28T18:16:28+00:00
---

# Summary

Review response for PR #559: two unresolved Copilot threads on commit 2ba045dd. The owner confirmed applying both fixes after seeing the triage (the stop-work condition had halted the run).

# Result

Both findings were reproduced before triage and judged valid. (1) Path.glob silently skips a directory it cannot list, so the unlisted-sidecar scan could miss a genre.json and the tool could print ok and exit 0. Fixed: scan with os.scandir, whose errors propagate to exit 2, and treat a file as absent only for ENOENT, ENOTDIR or ELOOP (Path.is_file does not promise to raise on permission errors across Python versions). The earlier cold self-review had called the glob point a nit; it was a real fail-open. (2) The $ anchor in the hash regex accepted a trailing newline, so a malformed baseline made an unchanged story read as changed. Fixed with fullmatch. Added five tests: listing-denied root and collection, an unexaminable story directory, and two baseline hash format cases, plus an exit-2 test for the newline hash. All five new failing cases were confirmed to fail against the pre-fix tool.

# Validation

Module tests: 34, OK. black 25.11.0, ruff 0.15.0, scripts/format --check --diff and scripts/lint: clean. scripts/test with PYTHONPATH pointing at this worktree: 3240 tests, OK. Tool on corpora/: ok, 146 stories, exit 0. lrh validate: 0 errors.

# Follow-up

Run confirm-fixes on the new head: CI, thread resolution and a fresh review of the fix commit.
