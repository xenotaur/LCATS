---
execution_id: 2026_12_22_05_40_25_EXPERIMENT_AND_NOTEBOOK_LIFECYCLE
prompt_id: PROMPT(AD_HOC:EXPERIMENT_AND_NOTEBOOK_LIFECYCLE)[2026-12-18T23:37:06+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/LCATS/pull/573
commit: 886ead5cd265b6c77c09792a84a3e0e99e29e809
created_at: 2026-12-22T05:40:25+00:00
agent: claude_app
instruction_source: project/design/proposals/proposed/experiment-and-notebook-lifecycle/00_proposal.md
session_transcript: claude-app:c95d610d-7bb7-4980-911a-a94301f08f6e
---

# Summary

Planning record for an experiment lifecycle and notebook placement. The owner asked for a durable design after PR #555 raised the question of how experiment 10 keeps working when parser functions are removed. The design was discussed first, then drafted with `/lrh-proposal` and approved by the owner before any file was written.

# Result

Added `PROP-EXPERIMENT-AND-NOTEBOOK-LIFECYCLE` with status `proposed`, in PR #573 (commit `ff7c9875`). No code, notebook, experiment or tag was changed.

- Stated by the owner: active until final data, then frozen; final data from a commit on `main`, with protected tags as the exception; task notebooks in the package and pure examples in `lcats/examples/`; no code in docs without a strong case; a proposal separate from PR #569.
- Suggested by the agent and approved only as part of the draft: `experiment.json` and its check, the dependency rules in Decision 5, the classification of existing experiments, and the placement of each notebook.

After approval, only references to PR #569 were updated, because it merged on the day of writing.

Later on 2026-12-22 the owner asked for Decision 5 to be rewritten, before any human review. Experiment logic now goes in the tested library by default, each new runner has a dry run, and package CI never loads experiment code. Related lines in the Summary, Decisions 1, 2, 4 and 7, the Non-Goals and the Implementation Plan were updated to match.

The owner then confirmed the state of each experiment: 03, 05, 08, 09 and 11 are active, and 01, 02, 04, 06, 07 and 10 are frozen. The first draft had listed 08 and 09 as frozen, which open work contradicted.

The owner also decided that all four `lcats/KMo/` files move to `lcats/experimental/`, one folder each, including `genre.py`, whose tests move with it. This is recorded as Decision 8. Kenny Moorman confirmed the folder names, as the owner reported. The move landed separately in PR #577 (`62c9b87f`), so Decision 8 is marked done.

The owner then reported that Kenny Moorman had finished reviewing the proposal, and asked for it to be landed.

# Validation

- `lrh validate`: 0 errors, and no warnings for the new file.
- Archive tags tested in scratch clones with setuptools_scm 10.2.1. A tag with a digit in its name, on a commit in `main`'s history, makes the version lookup fail. Limiting tag matching to `v[0-9]*` fixes it.
- On 2026-12-22, `335855c0`, `6a873b61`, `1488c69a` and `b1254805` were confirmed to be outside `main`'s history and inside PR #524's branch.
- The claims about experiments that no longer run come from static checks and small probes. No experiment was rerun. For the first draft no tests were run, since no code changed.
- For the Decision 5 rewrite, the experiments' 26 unit-test files were run against `main` at `d3ed1640` in a scratch copy, from the repository root. `measure_model_tiering_test.py` and `test_terminal_notice_candidate.py` fail there, and the other 24 pass. `02_llm_backend_comparison/smoke_test.py` was not run.
- Before landing, an independent review of `294c3ee4` found no blocking defects and seven minor ones: stale or wrong counts and citations, an unlisted package test of experiment 05, the wrong `implementation_status`, and the unmentioned question about frozen experiments and the boundary work. Each was checked and fixed.

# Follow-up

- Amend `PROP-EXPERIMENTAL-CODE-BOUNDARY`, whose Decision 1 lets `main` reach code in `experiments/` through a bridge.
- Resolve the proposal's four remaining open questions.
- Keep PR #524 open and its branch in place until experiment 10's commits are tagged. Do not create the tags until version matching is limited to release tags.
- If the proposal is adopted, create the workstream described in its Implementation Plan.
