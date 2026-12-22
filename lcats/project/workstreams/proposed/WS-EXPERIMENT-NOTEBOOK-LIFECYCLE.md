---
id: WS-EXPERIMENT-NOTEBOOK-LIFECYCLE
kind: planning_node
title: "Experiment lifecycle and notebook placement"
status: proposed
stage: designed
origin: design_review
summary: "Freeze finished experiments at commits that cannot be lost, keep the package independent of experiments, and place notebooks by purpose."
related_focus: []
related_roadmap: []
related_design:
  - project/design/proposals/adopted/experiment-and-notebook-lifecycle/00_proposal.md
  - project/design/proposals/proposed/experimental-code-boundary/00_proposal.md
  - STYLE.md
  - ../experiments/README.md
work_items:
  - WI-PACKAGING-0142
exit_criteria:
  - "Experiment 10's four off-main commits are reachable from protected archive tags, and the package version lookup still works"
  - "Every experiment has a valid experiment.json, and experiments 01, 02, 04, 06, 07 and 10 are frozen"
  - "Package CI no longer loads or runs experiment code"
  - "lcats/notebooks/ is empty, and output stripping covers every folder that holds notebooks"
  - "PROP-EXPERIMENTAL-CODE-BOUNDARY matches Decision 5 of the lifecycle proposal"
  - "All work items are resolved and lrh validate reports 0 errors"
---

# Workstream: Experiment lifecycle and notebook placement

## Purpose

Carry out `PROP-EXPERIMENT-AND-NOTEBOOK-LIFECYCLE`, adopted on 2026-12-22.
Nothing said when an experiment stops being maintained or how its commit is
kept, and `lcats/notebooks/` mixes user tasks, examples and personal work.
PR #555 exposed the gap. This workstream freezes finished experiments, removes
the package's dependence on experiment code, and gives each notebook a home by
purpose.

The proposal's `lcats/KMo/` move is already done (PR #577).

## Scope

- Version tag matching, and archive tags for experiment 10.
- The written rules, `experiment.json` and its check.
- Freezing finished experiments and removing package tests that run them.
- Moving notebooks, with output stripping in place first.
- Moving reusable logic from experiments 05 and 11 into the library.

## Prior Art Check

### Duplication search
- In-repo: `WS-EXPERIMENTAL-CODE-BOUNDARY` covers `lcats/experimental/` and
  leaves experiments and notebooks to this work. No other workstream overlaps.
- External libraries: none adopted; the proposal records why.
- Recommendation: proceed.

### Demand search
- Requested by the owner after PR #555. The backlog entry on librarizing
  notebooks and experiments was resolved by the proposal's adoption.
- Recommendation: proceed.

## Work Items

Item 1 is done. The others are planned, not yet filed.

1. **Limit version tag matching to release tags** (`WI-PACKAGING-0142`), with a
   test. Done in PR #582.
2. **Archive tags for experiment 10.** Depends on item 1, and on the owner
   setting up the GitHub ruleset that protects `archive/` tags.
3. **Written rules** in `STYLE.md` §2 and `experiments/README.md`. Must not
   overlap with `WI-TEST-0140` (PR #578), which edits the same section.
4. **`experiment.json`**: the format, its package check, and records for the
   existing experiments. Depends on items 2 and 3.
5. **Freeze experiments 01, 02, 04, 06, 07 and 10**, and move or retire the
   package tests that load or run them. Depends on item 4.
6. **Notebooks.** Widen output stripping in the pre-commit hook and CI check
   first, then move the notebooks and update references. Can start now.
7. **Reusable logic from experiments 05 and 11** moves into the library, and
   their bridges are removed. `check_genre_story_binding_test.py` is updated,
   and the package gets its own copy of the experiment 03 fixture. Depends on
   item 3. The bridge for 11 stays until `WI-PROMOTE-0136` no longer needs it.
8. **Amend `PROP-EXPERIMENTAL-CODE-BOUNDARY`** to match Decision 5. Can start
   now, and should land before that workstream moves code into `experiments/`.

Items 5 and 7 together remove every package test that runs experiment code.

## Open Decisions

- **Experiments 03 and 08** (owner): both use files in `lcats/experimental/`.
  Either those links are removed before they are frozen, or frozen experiments
  are exempt from the boundary rule. `WS-EXPERIMENTAL-CODE-BOUNDARY` lists the
  same decision. It does not block any item here, because both are active.

The proposal's other open questions, about notebooks in installed copies and
rerunning experiment 10, do not block this work either.

## Coordination

- **PR #524 stays open and its branch stays in place until item 2 is done.** It
  is the only thing keeping experiment 10's four commits reachable.
- **No archive tags before item 1.** A tag containing a digit on a commit in
  `main`'s history makes the version lookup fail.
- PR #555 does not wait for this work.
- PR #550 adds results to experiment 09, which stays active.

## Exit Criteria

As listed in the frontmatter.

## Non-Goals

- No repair of experiment 10's historical runners, and no edits to past results.
- No rerun of any experiment.
- No lint or format checks for `experiments/`.
- No rules for `lcats/experimental/` beyond the amendment in item 8.
