---
execution_id: 2026_12_17_19_13_54_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW)[2026-12-17T19:13:45+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_17_18_38_58_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-17T19:13:54+00:00
agent: claude-code
instruction_source: https://github.com/xenotaur/LCATS/pull/569
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This was round 3 of a PR-mode `/lrh-self-review` of PR #569, at head `16c783a0`. It was the fresh review signal for the round-2 fixes, which had no review thread. A cold `general-purpose` subagent did the review, given only the PR URL, the head SHA and the local checkout.

# Result

The subagent confirmed the round-2 fixes and every file:line citation in the proposal. It judged the PR safe to merge, and reported two low-severity findings:

1. The proposal said 36 experimental test files. There are 35 distinct files: `upgrade_to_lcats_standards/v1/tests/mass_quantities/test_source_style_test.py` matches both naming patterns.
2. The guard parses Python, but every top-level `lcats/scripts/*` command is bash. Only `scripts/utils/*.py` would be checked, so the runner exception pointed at a file the guard never reads.

The invoking session re-checked both directly:

- `git ls-files experimental` filtered to the two patterns gives 35 unique paths, and that one file matches both.
- Every top-level script's shebang is bash.
- No script in `scripts/` mentions `experimental` today.

Both findings hold.

The owner chose to fix both and run one final round. These fixes go in the same commit as this record:

- The count is now 35, with the overlap noted.
- Decision 4 says the guard parses `.py` files only, and adds a plain-text check that fails a shell script in `scripts/` that names `experimental` as a whole path segment. The orchestration exception covers `scripts/test_experimental` under that check.

# Validation

- `lrh validate`: 0 errors.
- CI at `16c783a0`: coverage, lint and both test jobs passed.

# Follow-up

- These were plain-text findings, so the next head needs a final review signal and a CI check. If that round finds only cosmetic issues, the plan is to defer them, not start another round.
