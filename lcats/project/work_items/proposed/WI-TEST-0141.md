---
id: WI-TEST-0141
title: "Add scripts/test_experimental, its declaration format and an advisory workflow"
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
  - tests/smoke/run.py
depends_on:
  - WI-TEST-0140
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
  - edit_experimental_projects
  - add_project_declarations
  - change_main_test_discovery
  - modify_pr_555
  - modify_pr_548
acceptance:
  - "scripts/test_experimental runs each declared folder in its own Python process, from that folder, and exits non-zero if any fails"
  - "A declared folder fails on a failing test, a non-zero exit, a timeout, zero tests run, or an invalid declaration, and later folders still run"
  - "Two declared sibling folders with the same test file name both run and pass"
  - "With no declarations it says so and exits 0; naming a folder that has none is an error"
  - "The workflow runs only on pull requests that touch lcats/experimental/ and on demand, and tests.yml is unchanged"
  - "The guard lists only the script and its implementation module as exceptions"
  - "scripts/test, scripts/lint and lrh validate pass"
required_evidence:
  - test_output
  - lrh_validate
artifacts_expected:
  - scripts/test_experimental
  - tools/run_experimental_tests.py
  - tests/dev_tests/run_experimental_tests_test.py
  - tests/dev_tests/experimental_boundary_test.py (exception list only)
  - .github/workflows/test-experimental.yml (repository root)
  - experimental/README.md
  - project/design/proposals/proposed/experimental-code-boundary/00_proposal.md
---

# Work Item: WI-TEST-0141

## Summary

Add a command and a separate workflow that run the tests of experimental projects
that ask for it, without making them part of the main suite.

## Problem / Context

`experimental/` holds 36 test files that nothing runs (counted at `62c9b87f`, after
PR #577 added one). They cannot share one
process: `test_conservative_parser.py` exists in five folders, and tests import
sibling modules by bare name.

### Duplication search

`scripts/smoke` and `tests/smoke/run.py` run child processes with timeouts, logs
and receipts, but are specific to NLP models. Reuse the approach, not the module.
Recommendation: proceed.

### Demand search

Requested by the owner and raised by Kenny Moorman; item 2 of
`WS-EXPERIMENTAL-CODE-BOUNDARY`. Recommendation: proceed.

## Scope

The runner, declaration format, workflow and documentation, as Decision 3 of the
proposal defines them.

## Required Changes

1. **Declaration:** `experimental_tests.json` in the folder to run from, at any depth
   under `experimental/`, including `users/`. Fields:
   - `unittest_args` (required): the arguments after `python -m unittest`, for example
     `["discover", "-s", "tests", "-t", ".", "-p", "*_test.py"]`;
   - `timeout_seconds` (optional);
   - `opt_in_env` (optional): environment variables that enable slow tests, for
     documentation only. The runner never sets them.

   Unknown fields are an error. One declaration covers one folder.
2. **Runner:** `tools/run_experimental_tests.py`, started by `scripts/test_experimental`.
   Use the current interpreter. Count tests from unittest's own result, not the exit
   status, and report skipped tests. Accept folder names to run a subset, and `--list`.
   Never import experimental code or read anything there except declarations.
3. **Workflow:** separate, advisory, read-only permissions, with a job timeout.
4. **Guard:** add the script and the module to the exception list.
5. **Documentation:** explain declarations in `experimental/README.md`. In the
   proposal, answer Open Question 2, use "project" in one sense, mention
   `upgrade_to_lcats_standards/v2`, and drop `lcats/KMo/` from the non-goals, since
   PR #577 moved it into `experimental/`.

## Non-Goals

- Does not declare any existing project; item 3 of the workstream does, with Kenny
  Moorman's agreement.
- Does not fix imports in existing projects.
- Does not change `scripts/test`, `tests.yml` or `scripts/smoke`.

## Acceptance Criteria

As listed in the frontmatter.

## Validation

- `scripts/test tests/dev_tests/run_experimental_tests_test.py`
- `scripts/test_experimental --list`
- `scripts/test_experimental`
- `scripts/test`
- `scripts/format --check --diff`
- `scripts/lint`
- `lrh validate`

## Risk Notes

- The runner's own tests use temporary folders, so real projects first exercise it in
  item 3.
- Experimental tests run code from the pull request, so the workflow needs no secrets
  and must not be given any.
