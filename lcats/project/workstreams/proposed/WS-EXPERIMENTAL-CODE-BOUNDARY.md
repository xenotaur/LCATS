---
id: WS-EXPERIMENTAL-CODE-BOUNDARY
kind: planning_node
title: "Experimental code boundary and test tier"
status: proposed
stage: designed
origin: design_review
summary: "Stop main code and tests from depending on lcats/experimental/, and give experimental code its own lighter, separate way to run tests."
related_focus: []
related_roadmap: []
related_design:
  - project/design/proposals/proposed/experimental-code-boundary/00_proposal.md
  - STYLE.md
  - experimental/README.md
work_items:
  - WI-TEST-0140
  - WI-TEST-0141
exit_criteria:
  - "The one-way rule is written in the places Decision 4 of the proposal names"
  - "The guard test runs in the main suite and fails on a new dependency on lcats/experimental/"
  - "scripts/test_experimental and its advisory workflow run every declared project, and fail a declared project that runs zero tests"
  - "Each existing experimental project that has tests is either declared or recorded as deliberately undeclared, with the reason"
  - "The guard's allowlist is empty, or holds only experiments covered by a recorded owner decision on frozen experiments"
  - "All work items are resolved and lrh validate reports 0 errors"
---

# Workstream: Experimental code boundary and test tier

## Purpose

Carry out `PROP-EXPERIMENTAL-CODE-BOUNDARY`. Main tests and two experiments
depend on files in `lcats/experimental/`, so a change there can break the main
suite, as happened with PR #565. This workstream removes those links, stops new
ones, and lets experimental code be tested without meeting the main standard.

## Scope

- The written rule and the guard test.
- `scripts/test_experimental`, its declaration format and its workflow.
- Declarations for the existing experimental projects.
- Removing the seven links on the guard's starting allowlist.

## Prior Art Check

### Duplication search
- In-repo: no workstream covers this. `scripts/smoke` is the model for the
  runner. `PROP-EXPERIMENT-AND-NOTEBOOK-LIFECYCLE` (adopted) and
  `WS-EXPERIMENT-NOTEBOOK-LIFECYCLE` cover experiments and notebooks, and leave
  `lcats/experimental/` to this work.
- External libraries: none adopted; the proposal records why.
- Recommendation: proceed.

### Demand search
- Requested by the owner after PR #565. No existing work item covers it.
- Recommendation: proceed.

## Work Items

Items 1 and 2 are filed. Items 3 to 6 are planned, not yet filed.

1. **Rule and guard test** (`WI-TEST-0140`), with the seven-file allowlist. Can
   start now.
2. **Runner, declaration format and workflow** (`WI-TEST-0141`). Depends on item 1,
   because the guard's exception list names the runner. One declaration covers one
   folder and lists only `unittest` arguments. Also tidies the proposal's two uses
   of "project" and its mentions of `upgrade_to_lcats_standards/v2` and
   `lcats/KMo/`.
3. **Declarations for existing projects.** Depends on item 2 and needs Kenny
   Moorman's agreement. `backmatter` and `upgrade_to_lcats_standards` `v1`, `v3`
   and `v4` stay undeclared until their imports work. `genre_counts` (PR #577)
   also has a test.
4. **Fixtures for `text_segmenter_test` and `rendering_test`.** Depends on item 1
   and the owner's answer on fixture copies.
5. **`model_comparison_harness_test` and the `experiments/03` read.** Depends on
   item 1, the destination decision and the frozen-experiment decision.
6. **Graduate `science_fiction_analysis_trial`.** Depends on item 1, the
   destination decision, the frozen-experiment decision, and the open work in
   that trial: WI-SF-0130, WI-SF-0132, and WI-SF-0138 (PR #572, not merged).

## Open Decisions

- **Fixture copies** (owner): may main fixtures copy recorded outputs? Needed by
  item 4.
- **Destinations** (owner): where do `model_comparison` and the science-fiction
  trial go? Needed by items 5 and 6.
- **Frozen experiments** (owner): `PROP-EXPERIMENT-AND-NOTEBOOK-LIFECYCLE` lists
  03 and 08 as active, so neither is frozen yet. A frozen runner is not edited,
  so its link could not be removed later.
  Either the guard exempts frozen experiments, or 03 and 08 are changed before
  they freeze. An exemption also needs a change to the proposal, which says the
  allowlist ends empty. Needed by items 5 and 6.
- **Declarations and imports** (Kenny Moorman): needed by item 3.

## Coordination

- Item 3 of `WS-EXPERIMENT-NOTEBOOK-LIFECYCLE` also edits `STYLE.md` §2, so item 1
  and that work should not edit it at the same time.
- PRs #555 and #548 are not touched by this workstream.

## Exit Criteria

As listed in the frontmatter.

## Non-Goals

- No lint, format or coverage requirements for experimental code.
- No change to `scripts/test`, `tests.yml` or main test discovery.
- No rules for experiments or notebooks; `WS-EXPERIMENT-NOTEBOOK-LIFECYCLE` covers
  those.
- No adoption of the proposal; that is decided at closeout.
