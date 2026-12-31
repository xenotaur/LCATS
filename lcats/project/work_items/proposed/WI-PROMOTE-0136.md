---
id: WI-PROMOTE-0136
title: "Re-measure gather reproducibility against the parser changes, then record the owner's choice of release fix"
type: investigation
status: proposed
priority: high
owner: xenotaur
contributors: []
assigned_agents: []
related_focus: []
related_roadmap: []
related_workstreams:
  - WS-SIDECAR-SAFE-PROMOTION
related_design:
  - project/design/gather-reproducibility.md
  - project/design/genre-sidecar-story-binding.md
  - project/design/backlog.md
  - docs/reference/prepare-corpora-release.md
  - docs/how-to/gettenberg-gather.md
  - tools/check_genre_story_binding.py
  - experiments/11_gather_reproducibility/README.md
  - project/work_items/resolved/WI-PROMOTE-0135.md
depends_on:
  - WI-PROMOTE-0135
blocked_by: []
blocked: false
blocked_reason: null
resolution: null
expected_actions:
  - read_files
  - create_file
  - edit_file
  - run_tests
  - use_network
  - create_pr
forbidden_actions:
  - force_push
  - delete_branch
  - edit_corpora
  - modify_baseline_or_evidence
  - change_gatherer_or_cleanup_code
  - write_to_shared_data_or_cache
  - modify_or_comment_on_pr_555
  - implement_release_fix
acceptance:
  - "Every one of the 146 baseline stories has a recorded outcome against a named gather-code commit: identical, differs, skipped as a duplicate, or not produced, each difference classified and each missing story given a cause"
  - "The measurement uses the gather code in PR #555 if it is still open (its head commit recorded), or main if it has merged, with Standard Ebooks gathered first so that duplicate skipping takes effect"
  - "The findings note states which of its earlier findings and option costs still hold and updates the four options, without implementing any of them"
  - "Network access, including Standard Ebooks, was approved by the owner in the executing session before any download, and the shared data/ and cache/ were not written other than one copy of the cache if a replay is run"
  - "The owner's chosen option is recorded in the findings note"
  - "lrh validate reports 0 errors, and changed experiment paths are passed explicitly to format, lint and the experiment tests"
required_evidence:
  - test_output
  - manual_review
  - lrh_validate
artifacts_expected:
  - experiments/11_gather_reproducibility/ (runner change, tests, README and per-story results of the new run)
  - project/design/gather-reproducibility.md (updated findings and options, with the owner's choice)
  - project/design/backlog.md (follow-up entry updated)
---

# Work Item: WI-PROMOTE-0136

## Summary

Measure whether the gather code in the pending parser changes (PR #555), preferably
before they merge, reproduces the 146 story files the genre sidecars were assessed
against. Then update the options in `project/design/gather-reproducibility.md` and
record which one the owner chooses.

## Problem / Context

`WI-PROMOTE-0135` found that a fresh `lcats gather` does not reproduce the assessed
stories: 60 of 146 were identical, 83 differed and 3 were renamed, so a release stops
at the seed step. That measurement was of `main` as of 2026-12-12.

PR #555 ("Feature/fixed extractor issues", open since 2026-11-13, head `3a93f070` when
this was written, 2,507 files) changes the parser and most gatherers. From a read of
its diff on 2026-12-14, not a run:

- **Unchanged:** `mass_quantities` still records the new-style `url` and the
  `metadata.gettenberg` block, and builds file names the same way. The three renames
  and the `long_odds__haggard` collision would therefore likely remain.
- **New risk:** a registry skips a story whose title and author were already gathered,
  and Standard Ebooks runs first. Some of the 146 may no longer be produced at all.
- **Unknown:** extraction changes, per-story override files, and whether the new parser
  still leaves the "End of Project Gutenberg's" footer that `cleanup.py` misses for a
  typographic apostrophe (the PR does not change `gettenberg/cleanup.py`).

The earlier option costs, and the owner's choice among the four options, depend on
these results. The choice itself is a human decision.

Prior art check:

- **Duplication search:** none. `WI-PROMOTE-0135` measured `main` only, and its runner
  does not run Standard Ebooks or gather from another checkout.
- **Demand search:** the backlog entry "Story-binding check follow-ups" and the
  findings note both leave the choice of option open.

## Decisions and Answers Since Creation

Recorded 2026-12-18, after the owner talked with Kenny, the parser's author.

**Owner decision, *Long Odds*:** keep ebook 2730 and exclude ebook 1918. Both produce
`long_odds__haggard`, and the genre sidecar was assessed on 2730. This needs an explicit
rule: a duplicate skip that walks ebook IDs in ascending order would keep 1918 and drop
2730. Making that change is not part of this work item.

**Kenny's answers, as reported by the owner (not verified by a run):**

- Timing: the parser work is in progress, with a few issues still to be dealt with.
- Duplicates: stories in the old gather will be dropped if they are in Standard Ebooks.
- Footer: the new parser should drop the "End of Project Gutenberg" footer.

**Cause of the three renamed stories, traced 2026-12-22 (code and history read, not a
gather run):** the rename comes from the `gettenberg` migration (commit `546f03de`), not
from the parser work. Project Gutenberg's pages for ebooks 60862, 65446 and 66435 each
show a spelled-out title and a digit-form alternate title:

| Ebook | Title | Alternate title, matching the assessed story's name |
|---|---|---|
| 60862 | Thirty Degrees Cattywonkus | 30° Cattywonkus |
| 65446 | Six Frightened Men | 6 Frightened Men |
| 66435 | Eight Million Dollars From Mars! | 8 Million Dollars From Mars! |

- Before the migration, `gutenbergpy` stored titles and alternate titles together, and
  the gather code took `list(title)[0]` from an unordered set. Which one it got could
  change from one Python run to the next.
- `gutenberg_source.py` now takes the primary title whenever there is one, and uses an
  alternate only when there is none. That choice does not vary between runs.
- PR #555 changes neither `gutenberg_source.py` nor `utils/names.py`. It does change
  `gatherers/parser.py`, but at heads `3809ddf6` and `d6fa68ba` that file still takes
  `metadata.titles[0]`, so the renames are expected to remain. (Corrected 2026-12-31: this
  note first said the PR did not change `parser.py`, from a file listing that had been
  cut off.)

Limits: the current titles were read from the public pages through a summarizing fetch,
not from the catalog the gather uses. The `gutenbergpy` code read is the copy installed
on the owner's machine, which may not be the version that ran the old gather. How many
other stories have an alternate title has not been counted.

**Owner decision, 2026-12-24, names:** accept the primary-title names for ebooks 60862,
65446 and 66435, because the new code's choice is deterministic. The gather code does not
change. Left to do with the chosen release option, not in this work item:

- Rename the three `corpora/` story folders, and update their sidecars and the
  binding-check baseline to match. Past experiment results keep the old names, so record
  the relocation.
- Option 1 (carry the assessed files forward) must do this rename first, or it restores the
  old names.
- The rename alone does not make these stories pass the binding check, which compares the
  whole `story.json`.

PR #555's head was `3809ddf6` on 2026-12-18; its commits after `3a93f070` have not been
read.

## Scope

1. The seven collections that have seeded sidecars, plus Standard Ebooks, gathered
   first so that registry-based duplicate skipping happens as it would in a release.
2. The gather code of PR #555 at a recorded commit, or `main` if it has merged.
3. A new isolated run, set up as in `WI-PROMOTE-0135`, and compared with the 146
   assessed stories and with the earlier results.
4. Updating the findings and options, and recording the owner's choice.

## Required Changes

- Review the branch's gather code before running it, and note anything that writes
  outside the work directory.
- Let `experiments/11_gather_reproducibility/run_gather.py` gather from another
  checkout's source tree and run named collections in a stated order, with tests.
- Report a story skipped by the registry as its own cause in `compare.py`, with a test.
- Run the measurement, save per-story results and the binding-check output beside the
  earlier ones, and record the gather-code commit.
- Update `project/design/gather-reproducibility.md` with the new results, which earlier
  findings and costs still hold, and revised options; record the owner's choice.
- Report which of ebooks 1918 and 2730 is produced as `long_odds__haggard`, what
  title the gather code reads for ebooks 60862, 65446 and 66435, and whether the two
  footer cases (ebooks 23059 and 23365) are clean.
- Update the backlog follow-up entry.

## Non-Goals

- No change to any gatherer, cleanup rule, override, the binding check, the baseline,
  the evidence files, `corpora/` or the runbook.
- No comment on, push to or edit of PR #555.
- No implementation of the chosen option, no re-assessment and no sidecar changes.

## Acceptance Criteria

- Each of the 146 stories has an outcome against a named gather-code commit.
- Each difference is classified, and each missing or skipped story has a cause.
- Standard Ebooks ran first, or the note states why it could not.
- The note says which earlier findings still hold and sets out the options.
- The owner approved network access in the executing session before any download.
- The owner's chosen option is recorded.
- `lrh validate` reports 0 errors, and experiment paths are checked explicitly.

## Validation

- `python -m unittest tests.experiment_gather_reproducibility_test` from `lcats/`
- `python tools/check_genre_story_binding.py --root <isolated data root>` from `lcats/`, once per run, with its output saved in the results
- `black --check` on the experiment and bridge test paths
- `ruff check` on the experiment and bridge test paths
- `lrh validate`

## Risk Notes

- The duplicate skipping depends on what was gathered before a story, so a faithful
  measurement may need the whole `mass_quantities` list, thousands of downloads from a
  volunteer mirror. Decide this with the owner when the run is planned, and do not
  retry in loops.
- Standard Ebooks is another site to download from and needs its own approval.
- The branch can change after measurement. Record the commit, and say so in the note.
- If PR #555 merges first, measure `main` instead. If it is abandoned, close this work
  item with that reason.
- Running another author's gather code needs a prior read of what it writes and where.
