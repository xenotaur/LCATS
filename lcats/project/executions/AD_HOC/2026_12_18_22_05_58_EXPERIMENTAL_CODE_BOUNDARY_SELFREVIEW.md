---
execution_id: 2026_12_18_22_05_58_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW)[2026-12-18T22:05:51+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_18_03_41_29_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-18T22:05:58+00:00
agent: claude-code
instruction_source: https://github.com/xenotaur/LCATS/pull/569
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This was round 6 of a PR-mode `/lrh-self-review` of PR #569, at head `f75194de`. It was the fresh review signal for the round-5 fixes. A cold `general-purpose` subagent did the review, given the PR URL, the head SHA, the local checkout and a list of what the latest commit changed.

# Result

The subagent judged the PR safe to merge as it stood. It reported two Low findings and two nits. The invoking session re-checked both Low findings against the files, and both hold.

1. **Low.** Decision 4 contradicted itself. The round-5 commit widened the guard rule to strings used to run or load code, but the next bullet still ignored any string not "used to build or open a path".
2. **Low.** "No such run or load exists today" was not strictly true. `git_revision` in `experiments/08_visualize_dogfood/generators/make_worldcon_sf_overlap.py:62-65` passes an experimental path to `git log` through `subprocess`. It runs no experimental code, and the file is already allowlisted.
3. **Nit.** `upgrade_to_lcats_standards/` also has a `v2`, which has no tests.
4. **Nit.** The Background counts "projects" as top-level folders, unlike Decision 3's definition, and one of the five `test_conservative_parser.py` copies is nested deeper than "sibling folders" suggests.

The owner chose to fix the two Low findings. Those fixes go in the same commit as this record. The nits are left for work item 2.

# Validation

- `lrh validate`: 0 errors.
- CI at `f75194de`: coverage, lint and both test jobs passed.
- A search of the guarded folders for Python files that use these calls and also name `experimental` found only the `experiments/08` generator and one unrelated docstring.

# Follow-up

- The next head needs a CI check and a review signal before the merge verdict.
- Work item 2 picks up the two nits.
