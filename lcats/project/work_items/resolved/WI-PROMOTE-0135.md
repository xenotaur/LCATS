---
id: WI-PROMOTE-0135
title: Measure whether a fresh gather reproduces the story files the genre sidecars were assessed against
type: investigation
status: resolved
priority: high
owner: unassigned
contributors: []
assigned_agents: []
related_focus: []
related_roadmap: []
related_workstreams:
  - WS-SIDECAR-SAFE-PROMOTION
related_design:
  - project/design/genre-sidecar-story-binding.md
  - project/design/backlog.md
  - project/development/gettenberg-post-adoption-backlog.md
  - docs/reference/prepare-corpora-release.md
  - docs/how-to/gettenberg-gather.md
  - tools/check_genre_story_binding.py
  - experiments/05_metadata_genre_prefilter/results/full_scan/story_hash_baseline.jsonl
  - project/work_items/resolved/WI-PROMOTE-0133.md
depends_on:
  - WI-PROMOTE-0133
blocked_by: []
blocked: false
blocked_reason: null
resolution: 'Measured and merged in PR #563: a fresh gather does not reproduce the assessed stories. In the cold run plus one follow-up of its two network failures, 60 of 146 were byte-identical, 83 differed and 3 were renamed. Findings and options are in project/design/gather-reproducibility.md and the runner and per-story rows in experiments/11_gather_reproducibility/. Departures: run B gathered only the assessed mass_quantities ids plus 1918; the shared cache was copied twice for run A; source hashes were not saved for the curated collections apart from the grimm HTML. The choice among the options and the three defects found are left to the owner and recorded in the backlog.'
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
acceptance:
  - "Every one of the 146 baseline stories has a recorded outcome for each run: identical, differs, or not produced"
  - "Each difference is classified by what changed (body, author, url, year, added or removed metadata keys, serialization only), and each story that is not produced has its cause recorded"
  - "Run A replays offline from a copy of the current cache and records every cache miss. Run B gathers into an empty cache and an empty data directory, and only after the owner approves network access in the executing session"
  - "A findings note states which of the predictions in this work item held, and sets out the options with their costs for the owner without implementing any of them"
  - "Neither run reads from or writes to the shared data/ or cache/ directories other than copying the cache once for run A"
  - "lrh validate reports 0 errors, and the experiment paths are passed explicitly to format, lint and the experiment tests"
required_evidence:
  - test_output
  - manual_review
  - lrh_validate
artifacts_expected:
  - experiments/11_gather_reproducibility/ (runner with tests, README, per-story results)
  - project/design/gather-reproducibility.md (findings and options)
  - project/design/backlog.md (follow-up entry pointed at the results)
---

# Work Item: WI-PROMOTE-0135

## Summary

Find out whether the story files a release regenerates are the ones the 146 seeded
genre sidecars were assessed against. `tools/check_genre_story_binding.py`
(`WI-PROMOTE-0133`) compares them byte for byte; nobody has yet measured what a
fresh `lcats gather` produces.

## Problem / Context

A release runs `lcats clean`, which removes `data/` and the caches, then
`lcats gather`, then seeds the sidecars and runs the binding check before
`replace`. The baseline holds the sha256 of each `story.json` as it was assessed on
2026-08-21. The gather path for `mass_quantities`, which holds 84 of the 146
stories, was rebuilt in October 2026.

Predictions to test, from reading code and existing files on 2026-12-11 (no gather
was run for this):

- **All 84 `mass_quantities` files differ.** `gatherers/parser.py` adds a
  `metadata.gettenberg` provenance block to every story it writes, and the 84
  baseline files in `corpora/` have only `author`, `name`, `url` and `year` under
  `metadata`.
- **Their `url` differs.** It is taken from the catalog's source URI. The 14 files
  in the main checkout's `data/mass_quantities` dated 2026-10-26 carry
  `https://www.gutenberg.org/ebooks/<id>.txt.utf-8`; the baseline uses
  `.../cache/epub/<id>/pg<id>.txt`. `url` is one of the inputs the assessment saw,
  so an effective-input hash over `author`, `url` and body would flag them too.
- **Six bodies gain a suffix of about 100 to 140 characters**, per the migration
  ledger under
  `experiments/10_gettenberg_qualification/results/gettenberg-causal-yield-20261023/`
  (ebooks 2345, 2347, 3183, 8525, 23329, 25057).
- **Two stories are not produced.** Ebooks 3699 and 3724 are recorded as refused by
  cleanup in `project/development/gettenberg-post-adoption-backlog.md`. If they are
  still refused, the runbook's seed step would reject them and the release would
  stop there.
- **The 62 stories in the six curated collections** (anderson 18, chesterton 12,
  grimm 2, london 8, lovecraft 10, wodehouse 12) are unknown.

The existing `data/` matches the baseline 146 of 146, but its assessed files date
from 2026-08-01, before the assessment, so it is not evidence about regeneration.

Prior art check:

- **Duplication search:** partial overlap only. The Gettenberg qualification
  compared old and new story bodies for `mass_quantities`. It did not compare whole
  files with the sidecar baseline, and did not cover the curated collections.
- **Demand search:** the backlog entry "Story-binding check follow-ups" asks for
  this measurement; the binding note and `WI-PROMOTE-0133` record it as unmeasured.

## Scope

1. The seven collections that have seeded sidecars: anderson, chesterton, grimm,
   london, lovecraft, mass_quantities and wodehouse.
2. Isolated directories for every run, set with `--cache-dir` and `LCATS_DATA_DIR`,
   outside the repository and outside the shared `data/` and `cache/`.
3. Run A: offline replay (`--offline`) from a copy of the current cache.
4. Run B: gather into an empty cache and data directory, as a release would.
5. Classification of every difference, and a findings note with options.

## Required Changes

- Add `experiments/11_gather_reproducibility/`: a runner that, given a gathered
  data root, compares each baseline story with its `corpora/` file and records the
  hash, outcome, differing fields and source identity; tests for the
  classification; a README with the exact commands; and the per-story results of
  both runs. Wire the tests through a bridge test under `lcats/tests/` as the
  other experiments do.
- Write `project/design/gather-reproducibility.md`: the results against each
  prediction, and options with costs, covering at least: pin or carry forward the
  assessed story files; change what `gather` writes so `url` is preserved and
  provenance is stored elsewhere; accept the differences that do not affect the
  assessment and re-baseline; re-assess the affected stories.
- Point the backlog follow-up entry at the results.

## Non-Goals

- No change to any gatherer, cleanup rule, override or the binding check.
- No change to the baseline, the evidence files, `corpora/` or the runbook.
- No effective-input hash, no re-assessment and no sidecar changes.
- No coverage of collections without seeded sidecars.

## Acceptance Criteria

- Each of the 146 stories has an outcome for each run.
- Each difference is classified, and each missing story has a cause.
- Run B ran only after network approval in the executing session.
- The findings note covers every prediction and lists the options without
  implementing any.
- The shared `data/` and `cache/` are not written.
- `lrh validate` reports 0 errors; experiment paths are checked explicitly.

## Validation

- `python -m unittest` on the new bridge test, from `lcats/`
- `python tools/check_genre_story_binding.py --root <isolated data root>` from `lcats/`, once per run, with its output saved in the results
- `black --check` on the experiment and bridge test paths
- `ruff check` on the experiment and bridge test paths
- `lrh validate`

## Risk Notes

- Run B downloads the Gutenberg catalog and many books. Keep its cache, do not
  retry in loops, and stop on repeated failures. The run time is not known.
- Upstream text can change between runs, so record source hashes with the results.
- Run A may fail on cache misses, especially for `mass_quantities`; record them and
  continue to the next collection.
- Copying the current cache needs several gigabytes of free disk.
