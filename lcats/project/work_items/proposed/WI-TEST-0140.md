---
id: WI-TEST-0140
title: "Write the experimental-code boundary rule and add its guard test"
type: deliverable
status: proposed
priority: medium
owner: unassigned
contributors: []
assigned_agents: []
related_focus: []
related_roadmap: []
related_workstreams:
  - WS-EXPERIMENTAL-CODE-BOUNDARY
related_design:
  - project/design/proposals/proposed/experimental-code-boundary/00_proposal.md
  - STYLE.md
depends_on: []
blocked_by: []
blocked: false
blocked_reason: null
resolution: null
expected_actions:
  - read_files
  - create_file
  - edit_file
  - run_tests
  - create_pr
forbidden_actions:
  - force_push
  - delete_branch
  - edit_experimental_code
  - remove_existing_links
  - modify_pr_555
  - modify_pr_548
acceptance:
  - "The one-way rule is in STYLE.md section 2 with a pointer in section 8, experimental/README.md and tests/AGENTS.md, and in AGENTS.md unless it defers to the tests file"
  - "The guard runs under scripts/test and passes on main with an allowlist of exactly the seven files the proposal names"
  - "With the allowlist emptied, the guard reports all seven files and no others"
  - "Tests cover each forbidden form in Decision 4, and the allowed citations, docstrings and prose"
  - "The guard fails when an allowlisted file no longer needs its entry"
  - "scripts/test, scripts/lint and lrh validate pass"
required_evidence:
  - test_output
  - lrh_validate
artifacts_expected:
  - tests/dev_tests/experimental_boundary_test.py
  - STYLE.md
  - experimental/README.md
  - tests/AGENTS.md
  - AGENTS.md
---

# Work Item: WI-TEST-0140

## Summary

Write down that main code, tests and experiments must not depend on
`lcats/experimental/`, and add a test that fails when a new dependency appears.

## Problem / Context

Five main test modules and two experiments depend on `experimental/`, so a change
there can break the main suite, as happened with PR #565. Nothing states or checks
the rule. `experimental/README.md` (PR #576) already says not to do this and points
to the proposal.

### Duplication search

No existing check covers this. The proposal rules out import-only linters, because
four of the seven links are file reads. Recommendation: proceed.

### Demand search

Requested by the owner; item 1 of `WS-EXPERIMENTAL-CODE-BOUNDARY`.
Recommendation: proceed.

## Scope

The rule text and the guard, as Decisions 1 and 4 of the proposal define them,
with one exception. Leave out Decision 1's route through `experiments/` "reached
through a bridge". Decision 5 of the adopted
`PROP-EXPERIMENT-AND-NOTEBOOK-LIFECYCLE` replaces it: shared code goes in the
library, or its tests stay with the experiment and out of package CI.

## Required Changes

1. Add the rule to the files listed in the acceptance criteria. Make
   `experimental/README.md` link to `STYLE.md` as the rule in force.
2. Add `tests/dev_tests/experimental_boundary_test.py`. Find the repository from
   the file's own location, not the current directory. Parse `.py` files in `src/`,
   `tests/`, `tools/`, `scripts/` and the repository-root `experiments/`, and check
   shell scripts in `scripts/` as plain text.
3. Flag the forms Decision 4 lists. Report the file, line and form, with a pointer
   to the rule. A file that cannot be parsed is a failure, not a skip.
4. Add the seven-file allowlist, which may only shrink.
5. Add a separate, empty list for the test-runner exception. WI-TEST-0141 fills it.
6. Test the guard on small source samples, including parts joined with `/` across
   several strings, as in `text_segmenter_test.py`, and the
   `run_pilot_test.py:326-332` docstring.

## Non-Goals

- Does not remove any of the seven links; items 4 to 6 of the workstream do.
- Does not decide whether frozen experiments are exempt.
- Does not scan `.github/workflows/` or `notebooks/`.

## Acceptance Criteria

As listed in the frontmatter.

## Validation

- `scripts/test tests/dev_tests/experimental_boundary_test.py`
- `scripts/test`
- `scripts/format --check --diff`
- `scripts/lint`
- `lrh validate`

## Risk Notes

- Item 3 of `WS-EXPERIMENT-NOTEBOOK-LIFECYCLE` also edits `STYLE.md` section 2. Do
  not edit it at the same time.
- The guard reads its own file, so its samples must not trip it.
