---
execution_id: 2026_12_17_17_02_04_EXPERIMENTAL_CODE_BOUNDARY_REVIEW
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY_REVIEW)[2026-12-17T16:57:05+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_17_00_59_40_EXPERIMENTAL_CODE_BOUNDARY
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-17T17:02:04+00:00
agent: claude-code
instruction_source: https://github.com/xenotaur/LCATS/pull/569
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This round answered the first review of PR #569, which adds `PROP-EXPERIMENTAL-CODE-BOUNDARY`. Codex left 1 inline thread and Copilot left 3. The owner confirmed the triage before any edits.

# Result

All 4 threads passed the presence, validity and feasibility checks, and each finding was checked against the code. They reduce to three fixes:

- **A seventh runtime link.** Codex and Copilot both flagged it. `experiments/08_visualize_dogfood/generators/make_worldcon_sf_overlap.py:30-35` defaults its data folder to a folder under `science_fiction_analysis_trial/results/`, and lines 178-180 read the `science-fiction.json` files there. The proposal now counts seven links. The allowlist starts with seven, and implementation item 6 repoints the generator. The original execution record's summary now says seven as well.
- **A runner exception.** From Copilot. `scripts/test_experimental` and its implementation module get a narrow, permanent exception from Decision 1, which lets them read declarations and start tests in subprocesses. Decision 4 keeps it as a separate list from the shrink-only allowlist.
- **Citations pass the guard.** From Copilot. Decision 4 now flags only runtime uses: imports, `sys.path` changes, and path strings that are used to build or open a path. It ignores docstrings, and comments never appear in the parsed code. The docstring at `run_pilot_test.py:326-332` is named as a case the guard's own tests must not flag.

Nothing was skipped. The fixes went out as commit `75495e7e`, and the PR description now says seven links and mentions the runner exception.

# Validation

- `scripts/version tools`: Python 3.11.9, ruff 0.15.0, black 25.11.0 (LCATS conda env).
- `scripts/format --check`: 304 files unchanged. `scripts/lint`: all checks passed.
- `scripts/test`: 3303 tests passed, with `PYTHONPATH` pointing at this worktree's `src`. The first run used the shared editable install, which resolves to an older sibling checkout, and failed with 4 failures and 42 errors. Those came from the `heinlein_temporal` symbols added in PR #568, not from this docs-only change.
- `lrh validate`: 0 errors.

# Follow-up

- Run `/lrh-confirm-fixes` on PR #569 to check these fixes against the diff and resolve the 4 threads.
- The `WS-EXPERIMENTAL-CODE-BOUNDARY` draft in this session already has the seven-link correction. It is not yet written.
