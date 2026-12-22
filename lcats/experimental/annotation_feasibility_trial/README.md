# Annotation feasibility trial

Tests whether `lcats annotate` is usable on a small, genre-balanced set of
stories (`WI-ANNOTATE-0054`).

- **Contact:** Anthony Francis (`xenotaur` on GitHub).
- **Status:** finished. Findings are in [stats_report.md](stats_report.md).

## Contents

| Path | What it is |
|---|---|
| `select_subset.py` | Copies 24 hand-picked stories, 3 for each of 8 genres, from `corpora/` |
| `subset_manifest.md` | The stories, with a provisional genre and reason for each |
| `source/trial/<story>/` | Each story and the output `lcats annotate` wrote for it |
| `collect_stats.py` | Compares detected genres with the provisional ones |
| `stats_report.md` | Results and data quality findings |

## Run

Run from `lcats/`, in the project environment:

```bash
python experimental/annotation_feasibility_trial/select_subset.py
lcats annotate --source experimental/annotation_feasibility_trial/source
python experimental/annotation_feasibility_trial/collect_stats.py
```

- **Cost and network:** the two scripts are offline and free. `lcats annotate`
  makes paid Anthropic API calls and needs a key. The recorded run took about
  18 minutes for 24 stories.
- **Overwrites:** `select_subset.py` rewrites each `story.json` and the
  manifest, and deletes the folder of any story no longer selected.
  `collect_stats.py` rewrites `stats_report.md`.

**Do not regenerate or move the recorded output yet.** Two other places read it:

- `lcats/tests/analysis_tests/text_segmenter_test.py`
- `experiments/03_cross_segment_relation_pilot/regression_test_fuzzy_matcher_against_real_segments.py`
