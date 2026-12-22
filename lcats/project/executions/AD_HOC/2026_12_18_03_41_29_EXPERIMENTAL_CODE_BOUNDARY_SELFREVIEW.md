---
execution_id: 2026_12_18_03_41_29_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW)[2026-12-18T03:41:26+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_18_02_00_28_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-18T03:41:29+00:00
agent: claude-code
instruction_source: https://github.com/xenotaur/LCATS/pull/569
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This was round 5 of a PR-mode `/lrh-self-review` of PR #569, at head `41d7a1b5`. It was the fresh review signal for the round-4 fixes. A cold `general-purpose` subagent did the review, given only the PR URL, the head SHA and the local checkout.

# Result

The subagent judged the PR safe to merge as it stood and found no false claim. It reported three findings and one nit.

1. **Medium.** Open Question 4 covered only `backmatter`, but `upgrade_to_lcats_standards/v3` and `v4` have the same layout and the same import failure. `v1`'s `_paths.py` points at `v1/lcats/gatherers/mass_quantities/`, which does not exist, so the pattern the proposal suggested as a fix is broken. The invoking session re-checked this: `v3` and `v4` each ship `lcats/gatherers/mass_quantities/parser.py` with no `lcats/__init__.py`; the import fails with `ImportError: cannot import name 'parser'` from `v4/` (and earlier from `v3/`); `v1/` has no `lcats/` folder, and `_paths.py:4` uses `parents[2]`, which is `v1/`. The finding holds.
2. **Low.** The proposal did not define a project. `improved_mass_parser/` holds five copies of `test_conservative_parser.py` in sibling folders, and `upgrade_to_lcats_standards/` holds `v1`, `v3` and `v4`, so one command per top-level folder would bring back the name clash Decision 3 rules out.
3. **Low.** The guard's "used to build or open a path" rule did not cover path strings passed to `subprocess`, `spec_from_file_location` or `runpy`, and `.github/workflows/` was outside its scope. No such use exists today.
4. **Nit.** The `experiments/03` assignment spans lines 190-191, not just 190.

The invoking session recommended deferring these into the work items. The owner chose to fix them first. These fixes go in the same commit as this record:

- Open Question 4 now covers all four projects, and item 3 says they stay undeclared until fixed.
- Decision 3 defines a project as the folder holding a declaration; Open Question 2 now includes whether one declaration may list several folders.
- Decision 4's rule now covers `subprocess`, `os.system`, `spec_from_file_location` and `runpy`, and states that `.github/workflows/` is out of scope.
- The `experiments/03` citation is now `:190-191`.
- The PR body's open-questions list matches.

# Validation

- `lrh validate`: 0 errors.
- CI at `41d7a1b5`: coverage, lint and both test jobs passed.

# Follow-up

- These were plain-text findings, so the next head needs a review signal and a CI check before the merge verdict.
