# Experiment 11: gather reproducibility (WI-PROMOTE-0135)

Does a fresh `lcats gather` produce the story files the 146 seeded genre sidecars
were assessed against? The findings and options are in
[`lcats/project/design/gather-reproducibility.md`](../../lcats/project/design/gather-reproducibility.md).

## Files

| File | Purpose |
|---|---|
| `run_gather.py` | Gathers the seven collections that have sidecars into an isolated work directory, by offline replay or from an empty cache. |
| `gather_one_ebook.py` | Runs `lcats gather mass_quantities` for one ebook id, with the gather code unchanged. |
| `compare.py` | Compares a gathered data root with the assessed `corpora/` stories. |
| `slug_claims.py` | Lists full-list ids that produce the same slug as a baseline story. |
| `gather_reproducibility_test.py` | Tests, also run by `lcats/tests/experiment_gather_reproducibility_test.py`. |
| `results/` | Per-story rows for each run, binding-check output and slug claims. |

## Commands

From the repository root, with the LCATS environment's `python` first on `PATH`.
`<work>` must be a new or empty directory outside the repository.

Run A, offline replay from a copy of an existing cache (no network; the copy needs
as much free disk as the cache, about 5 GB here):

```bash
python experiments/11_gather_reproducibility/run_gather.py replay --work-dir <work> --cache-source <cache>
```

Run B, cold gather (downloads the Gutenberg catalog, the curated HTML pages and
the listed ebooks):

```bash
python experiments/11_gather_reproducibility/run_gather.py cold --allow-network --extra-ebooks 1918 --work-dir <work>
```

`results/run_b_followup.jsonl` adds one later attempt, in the same work
directory, at two network failures (the `lovecraft` collection and ebook 495):
`lcats gather lovecraft --yes` with `LCATS_DATA_DIR` and `--cache-dir` pointing
into `<work>`, and `gather_one_ebook.py 495 --cache-dir <work>/cache --yes`.

Add `--mass-quantities full` to gather all 5492 `mass_quantities` ids as a release
does. That was not run here.

Then, for either run:

```bash
python experiments/11_gather_reproducibility/compare.py --data-root <work>/data --log-dir <work>/logs/gather --output experiments/11_gather_reproducibility/results/<run>.jsonl
```

```bash
cd lcats && python tools/check_genre_story_binding.py --root <work>/data
```

Slug claims need a ready catalog in the given cache:

```bash
PYTHONPATH=lcats/src python experiments/11_gather_reproducibility/slug_claims.py --cache-dir <work>/cache --output experiments/11_gather_reproducibility/results/slug_claims.json
```

## Behavior and limits

- **Network:** only `cold` uses it. Ebooks come from `gutenberg.pglaf.org`, the
  catalog and curated pages from `www.gutenberg.org`. There are no retries, and a
  cold run stops the `mass_quantities` pass after 5 failed ebooks in a row.
- **Failures:** each collection, and by default each baseline ebook, has its own
  process, so one failure does not hide the rest. `run_gather.py` exits 0 when
  the run finishes, including after that early stop, whose untried ebooks are
  recorded as not attempted; the per-process codes are in the work directory.
  `compare.py` exits 2 if a `corpora/` story no longer matches the baseline.
- **Writes:** only under `<work>` and `results/`. The shared `data/` and cache are
  read once, to copy the cache for run A.
- **Reproducibility:** upstream text and the catalog can change, so each new story
  `mass_quantities` row for a story produced under its assessed id records the
  source identity from its provenance block. Curated and renamed rows do not;
  `results/grimm_source_hashes.txt` holds the hashes behind the grimm finding.
- **Platform:** run on macOS with the LCATS conda environment.
- **Targeted `mass_quantities`:** by default only the baseline ids (plus any
  `--extra-ebooks`) are gathered. A full run could differ where another id claims
  a slug first; `slug_claims.py` checks that case.
