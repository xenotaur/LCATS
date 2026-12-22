---
id: WI-PACKAGING-0142
title: "Limit package version tags to v release tags"
type: deliverable
status: resolved
priority: high
owner: xenotaur
contributors:
  - xenotaur
assigned_agents: []
related_focus: []
related_roadmap: []
related_workstreams:
  - WS-EXPERIMENT-NOTEBOOK-LIFECYCLE
related_design:
  - project/design/proposals/adopted/experiment-and-notebook-lifecycle/00_proposal.md
  - project/work_items/resolved/WI-PACKAGING-0035.md
depends_on: []
blocked_by: []
blocked: false
blocked_reason: null
resolution: "Merged in PR #582 (3ac5d543): only v tags set the package version, setuptools-scm >= 10.1 is required, the release helper rejects other tags, and tests cover archive tags. 10.1.1 is confirmed as the lowest working release on PyPI."
expected_actions:
  - edit_file
  - create_file
  - run_tests
  - create_pr
forbidden_actions:
  - force_push
  - delete_branch
  - create_or_push_repository_tags
  - close_pr_524
  - modify_ci_pipeline
  - publish_package
acceptance:
  - "The version lookup works with an archive tag on a commit in main's history, and the new test fails if the prefix setting is removed"
  - "The newest v release tag still sets the version"
  - "The release helper rejects a tag that does not start with v, with a test"
  - "A clean pip install of LCATS works with the lowest setuptools-scm version the build requirement allows"
  - "The full package test suite passes and lrh validate reports 0 errors"
required_evidence:
  - test_output
  - lrh_validate
artifacts_expected:
  - pyproject.toml
  - src/lcats/dev/versioning.py
  - tests/dev_tests/versioning_test.py
  - "a test of the version lookup under tests/dev_tests/"
---

## Summary

Make `setuptools_scm` use only tags that start with `v`, so that archive tags
cannot break or change the package version. This is item 1 of
`WS-EXPERIMENT-NOTEBOOK-LIFECYCLE`. Experiment 10's commits cannot be tagged
safely until it lands.

## Problem / Context

`setuptools_scm` treats any tag containing a digit as a possible version. An
archive tag on a commit in `main`'s history therefore makes the version lookup
fail with `ValueError`.

Tested on 2026-12-22 in a scratch clone, with setuptools-scm 10.2.1 and
vcs-versioning 2.2.2:

| Tags present | Current config | `prefix = "v"` |
|---|---|---|
| `v0.1.0` only | Works | Same base version |
| Plus `archive/10_gettenberg_qualification/runner-335855c0` | `ValueError` | Works |
| Plus `archive/x/v1.2-run` | `ValueError` | Works |
| An archive tag and `v0.2.0` on the same commit | `ValueError` | Uses `v0.2.0` |

A release tag without the `v`, such as `0.9.0`, is ignored without a message
once the prefix is set.

Alternatives considered:

- `strict = true` alone still fails on `archive/x/v1.2-run`.
- A custom `git describe` command works but is longer, and its older spelling,
  `git_describe_command`, is deprecated.

### Prior art check

- Duplication: `WI-PACKAGING-0035` set up the current versioning. No existing work
  item covers tag matching. Proceed.
- Demand: requested by item 1 of the workstream and Decision 3 of the proposal.

## Scope

The version configuration, its build requirement, the release helper's tag check,
and tests for them.

## Required Changes

1. In `lcats/pyproject.toml`, add `[tool.setuptools_scm.tag]` with
   `prefix = "v"`.
2. Raise the build requirement from `setuptools-scm>=8` to `>=10.1`. The project's
   changelogs suggest 10.1.0 is the first release with this setting, because it is
   the first to require vcs-versioning 2.x, but none says so. Confirm it, and use
   the correct minimum if it differs.
3. In `lcats/src/lcats/dev/versioning.py`, reject release tags that do not start
   with `v`, with a clear message.
4. Add a test that builds a temporary git repository, uses the real
   `pyproject.toml` settings, and checks the cases in the table above. The
   `test` and `dev` extras do not list `setuptools-scm`, so add it to one of them
   for CI to run the test instead of skipping it.

## Non-Goals

- Creating or pushing any tag in the real repository. Archive tags are item 2 of
  the workstream.
- Changing the release process or CI workflows.

## Acceptance Criteria

As listed in the frontmatter.

## Validation

From `lcats/`, in the project environment:

```bash
python -m unittest tests.dev_tests.versioning_test
scripts/test
scripts/lint
lrh validate
```

Also install LCATS into a clean environment with the lowest allowed
`setuptools-scm`, and check that `lcats --version` reports a version based on
`v0.1.0`.

## Risk Notes

- Make test tags only inside a temporary repository. A tag pushed to the real
  repository by mistake could break installs from `main` until it is removed.
- PR #524 and its branch must stay in place until item 2 is done.
