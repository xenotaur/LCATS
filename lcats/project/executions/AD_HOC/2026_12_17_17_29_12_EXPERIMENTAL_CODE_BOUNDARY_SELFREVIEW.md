---
execution_id: 2026_12_17_17_29_12_EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY_SELFREVIEW)[2026-12-17T17:28:59+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_17_00_59_40_EXPERIMENTAL_CODE_BOUNDARY
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-17T17:29:12+00:00
agent: claude-code
instruction_source: https://github.com/xenotaur/LCATS/pull/569
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This was a PR-mode `/lrh-self-review` of PR #569 at head `8de5188a`. It ran from `/lrh-confirm-fixes` Step 8 as the substitute review signal, because neither Codex nor Copilot had reviewed any commit after `7f10cd8f`. A cold `general-purpose` subagent did the review, given only the PR URL, the head SHA and the local checkout. It did not see this session's context.

# Result

The subagent reported 3 findings and judged the PR safe to merge once CI finishes. All three are plain-text findings with no review thread, so they go to `/lrh-confirm-fixes` Step 3.

1. **Medium.** Open Question 4 in the proposal, and the fourth open question in the PR body, rest on a false premise. They say the installed `lcats` package "may take precedence over" backmatter's copy of the parser. But `lcats/src/lcats/gatherers/mass_quantities/` contains no `parser.py`, either at this head or on `origin/main`. As set up, the backmatter test cannot import at all.
2. **Low.** Decision 1 cites `experimental/backmatter/tests/mass_quantities/terminal_editorial_test.py:5` as an example of experimental code needing the `lcats` package. That import resolves only to backmatter's own copy, so it is the wrong example.
3. **Info.** The `model_comparison` link's real dependency is a set of bare-name imports that the `sys.path` insert enables. The guard catches it under both its `sys.path` rule and its path-string rule. No change needed.

Independent re-verification of finding 1 by the invoking session, which is mandatory:
- `git ls-tree` at HEAD and at `origin/main` lists only `__init__.py`, `gatherer.py` and `storymap.py` in that folder.
- Running `from lcats.gatherers.mass_quantities import parser` from `lcats/experimental/backmatter/`, with this worktree's `src` on `PYTHONPATH`, fails with `ImportError: cannot import name 'parser'`.

The finding holds.

This skill applied no fixes. In PR-mode it only reports.

# Validation

- The subagent checked every file:line citation in the proposal. All held except the two above.
- Its repo-wide search outside `lcats/experimental/` and `lcats/project/` found no runtime link beyond the seven listed.

# Follow-up

- With the owner's approval, fix findings 1 and 2. Because they have no review thread, the next head then needs a fresh review signal.
