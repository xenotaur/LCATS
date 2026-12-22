---
execution_id: 2026_12_17_18_38_58_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW)[2026-12-17T18:38:47+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_17_17_29_12_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-17T18:38:58+00:00
agent: claude-code
instruction_source: https://github.com/xenotaur/LCATS/pull/569
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This was round 2 of a PR-mode `/lrh-self-review` of PR #569, at head `2afe4866`. Round 1's two findings had no review thread, so `/lrh-confirm-fixes` Step 8 needed a fresh review signal on the head that fixed them. A cold `general-purpose` subagent did the review, given only the PR URL, the head SHA and the local checkout.

# Result

The subagent confirmed both round-1 fixes and re-checked every file:line claim in the proposal. It judged the PR safe to merge, and reported three new findings:

1. **Low.** A declared project can pass while running nothing. Running `python -m unittest discover -s tests -p '*_test.py'` from `experimental/backmatter/` prints "Ran 0 tests ... OK". `tests/` has no `__init__.py`, so discovery never reaches the broken test.
2. **Low.** The guard's path-string rule would miss `"lcats/experimental"` with no trailing slash, and imports done by name at run time, such as `importlib.import_module`.
3. **Info.** The Summary said "nothing outside" `experimental/`, but the guard does not scan `lcats/KMo/` or `lcats/notebooks/`.

The invoking session re-ran the discovery command for finding 1 itself, from `experimental/backmatter/` with this worktree's `src` on `PYTHONPATH`, and got "Ran 0 tests ... OK". The finding holds.

The owner chose to fix all three in the proposal rather than defer them. The fixes go in the same commit as this record:

- Decision 3: a declared project fails if it runs zero tests.
- Decision 4: the guard also flags imports by name at run time, and treats `experimental` as a whole path segment.
- The Summary names the folders the guard checks, and a new non-goal excludes `KMo/` and `notebooks/`. Neither refers to `experimental/` today.

# Validation

- `lrh validate`: 0 errors.
- CI at `2afe4866`: coverage, lint and both test jobs passed.

# Follow-up

- These were plain-text findings with no review thread, so the next head needs another review signal and a CI check before the merge verdict.
