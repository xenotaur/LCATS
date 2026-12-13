# Does a fresh gather reproduce the assessed story files?

Status: investigation result for `WI-PROMOTE-0135` (workstream
`WS-SIDECAR-SAFE-PROMOTION`), measured on 2026-12-12. It records evidence and
options. It decides nothing and changes no gatherer, baseline, evidence file,
`corpora/` content or runbook step.

**Short answer: no.** A release run as the runbook describes would stop at the
step 3b seed dry run, because three seeded sidecars have no story to go to. Past
that, the binding check would fail. In the cold run, after one follow-up of its two
network failures, 60 of the 146 stories were byte-identical to the assessed files,
83 differed and 3 were no longer produced under their assessed id. (The cold run
on its own gave 51, 82 and 13 not produced.)

Runner, commands and per-story rows:
[`experiments/11_gather_reproducibility/`](../../../experiments/11_gather_reproducibility/README.md).

## What was run

| Run | What it did | Rows |
|---|---|---|
| A | Offline replay from a copy of the shared cache | `results/run_a_replay.jsonl` |
| B | Cold gather into an empty cache and data directory, targeted (below) | `results/run_b_cold.jsonl` |
| B follow-up | Gathered `lovecraft` and ebook 495 once more in the run B directory after network failures | `results/run_b_followup.jsonl` |

The owner approved network access for run B in the executing session, after a
check that the Gutenberg hosts were answering.

**Departures from the work item.** It asked for a gather "as a release would". Run
B gathered only the assessed `mass_quantities` ids, plus ebook 1918, one process
each, instead of all 5492 ids. The gather code was unchanged. This avoided
thousands of downloads from a volunteer mirror. The one list-order effect known to
matter, two ids claiming one slug, was checked separately (`results/slug_claims.json`).
Other effects of a full run were not measured.

The work item also allows one copy of the shared cache, for run A. It was copied
twice, both times read-only at the source. The first replay ran the plain
`lcats gather mass_quantities`, which aborted at its first cache miss
(`results/run_a_full_collection_abort.txt`); the replay was then repeated, from a
second copy, one ebook at a time.

The work item asks for source hashes with the results. Only `mass_quantities`
stories produced under their assessed id record a source identity; curated rows do
not, and only the grimm source hashes were saved.

## Results

Run B with its follow-up:

| Collection | Stories | Identical | Differs | Not produced under assessed id |
|---|---|---|---|---|
| anderson | 18 | 18 | 0 | 0 |
| chesterton | 12 | 12 | 0 | 0 |
| grimm | 2 | 0 | 2 | 0 |
| london | 8 | 8 | 0 | 0 |
| lovecraft | 10 | 10 | 0 | 0 |
| mass_quantities | 84 | 0 | 81 | 3 |
| wodehouse | 12 | 12 | 0 | 0 |
| **Total** | **146** | **60** | **83** | **3** |

Run A: the 62 curated stories were all identical. Of the 84 `mass_quantities`
stories, 81 were cache misses and 3 were produced under new ids, so the current
cache cannot replay this collection.

The binding check reports 86 problems for run B after the follow-up
(`results/run_b_followup_binding_check.txt`): 83 `changed` and 3 `missing`.

### What differs

- **All 81 produced `mass_quantities` files** have a new `url`
  (`https://www.gutenberg.org/ebooks/<id>.txt.utf-8`) and an added
  `metadata.gettenberg` block. For 69 of them that, plus in one case `name`, is all:
  the body is identical. `url` is part of what the assessment was shown, so an
  effective-input hash over `author`, `url` and body would flag all 81.
- **12 bodies differ.** Over all 84 stories, 72 bodies are identical (69 above and
  the 3 renamed ones).

  | Ebook | Difference in the new body |
  |---|---|
  | 2712, 23330 | only quote style and whitespace |
  | 23364, 23366, 23367, 23368, 23369, 23329 | restored accented letters and ligatures (`naive` to `naïve`, `ae` to `æ`), curly quotes |
  | 867 | `11` corrected to `ll`, curly quotes |
  | 23059, 23365 | **the body now ends with an "End of Project Gutenberg's ..." footer** (next section); 23059 also has restored accents |
  | 2730 | **a different source text**, ebook 1918 (next section) |

- **The 2 grimm bodies** differ only in whitespace. Run A, from the cached HTML,
  was identical, and the freshly downloaded HTML for ebook 2591 is about 7 KB
  smaller than the cached copy, so the upstream file changed
  (`results/grimm_source_hashes.txt`).

### Why the `mass_quantities` bodies differ

For all 12, the shared cache still holds the old original, `cache/texts/<id>.txt`
(dated 2026-07-17, before the assessment). Each is pure ASCII and contains the
assessed body, ignoring whitespace. The new gather reads the UTF-8 file
(`pg<id>.txt`). That accounts for the accents and curly quotes. Whether the two
upstream files also differ in wording, such as 867's `11`, was not traced.

The retained footer is a cleanup gap that the UTF-8 file exposes. The end-notice
pattern in `src/lcats/gettenberg/cleanup.py` (`_END_NOTICE`) matches only the
ASCII apostrophe in `Project Gutenberg's`, and the UTF-8 files for 23059 and
23365 write it with a typographic apostrophe.

### What is not produced, and what takes its place

- **Three renamed stories.** Leading digits are now spelled out, so
  `30deg_cattywonkus__bell`, `6_frightened_men__silverberg` and
  `8_million_dollars_from_mars__marks` appear as `thirty_degrees_...`,
  `six_...` and `eight_million_...`. Their bodies are unchanged, but the title
  the model is shown comes from the directory name, so their assessed input does
  change. Their sidecars would have no story to sit beside.
- **One slug collision.** Ebooks 1918 and 2730 are two Project Gutenberg versions
  of *Long Odds* and give the same slug. The full list is walked in ascending
  order, so 1918 writes `long_odds__haggard` first and 2730 reuses it. The sidecar
  assessed on 2730 would sit beside 1918's text.

### Network failures

In run B one `www.gutenberg.org` read timed out at 10 seconds and aborted the
`lovecraft` collection with 9 of its 10 stories missing. Ebook 495 failed with a
truncated download from the mirror. Both succeeded on the single follow-up. A
release that meets either would be incomplete until gathered again.

## Predictions

| Prediction in the work item | Outcome |
|---|---|
| All 84 `mass_quantities` files differ | **Held**: 81 differ and 3 are renamed |
| Their `url` differs | **Held** |
| Six bodies gain a suffix of about 100 to 140 characters (2345, 2347, 3183, 8525, 23329, 25057) | **Did not hold.** Five bodies are identical; 23329's differs only in accents and quotes. A retained footer does appear, on two other ebooks (23059, 23365) |
| Ebooks 3699 and 3724 are not produced | **Did not hold.** Both were produced with identical bodies |
| The 62 curated stories are unknown | 60 identical, 2 (grimm) differ in whitespace |

## Options

None is implemented here. They can be combined.

| Option | What it fixes | Cost and risk |
|---|---|---|
| **1. Pin or carry forward the assessed story files** (copy the 146 tracked `corpora/` stories over the gathered ones before seeding) | All 86 binding problems, the collision and the renames. No re-assessment | A release is no longer a pure regeneration for these stories. Upstream corrections (accents, `ll`) are not picked up. New renamed or duplicate directories would need removal. Needs a tool and a runbook step |
| **2. Change what `gather` writes** (keep the old `url`, move provenance out of `story.json`) | The `url` and provenance difference on the 69 stories with identical bodies, only if serialization and `url` form match exactly | Changes the Gettenberg provenance design. Does not fix the `name` change on 3615, the 12 changed bodies, the renames, the collision or the grimm files. Byte equality would need to be re-measured |
| **3. Accept harmless differences and re-baseline** | The provenance, `url`, quote, accent and whitespace differences | Needs a recorded owner decision that the assessments stay valid although `url` changed. The footer and 1918 cases are not harmless. The baseline becomes a hash of files that were never assessed, so it should keep the original hashes too |
| **4. Re-assess the affected stories** | Gives current assessments for the new files | Up to 84 model assessments (and 2 for grimm), with their cost and possible changes of result; sidecars must be rebuilt and promoted. Does not stop the next upstream change |

Options 3 and 4 carry a further cost. Tests in
`tests/dev_tests/check_genre_story_binding_test.py`, and
`archive_checkpoints.py verify`, require the tracked `corpora/` stories to match
the baseline, and the baseline to match the archived checkpoints. Promoting changed
stories, with or without a new baseline, breaks them unless that design changes too.

Whatever is chosen, three problems are defects in their own right:

1. The end-notice pattern that misses a typographic apostrophe (23059, 23365).
2. The `long_odds__haggard` collision, which silently picks a different source.
3. The renamed slugs, which orphan existing sidecars.

## Limits

- One cold run on one day. Upstream files can change again.
- The old and new originals were not compared line by line, so upstream wording
  changes beyond the encoding are not ruled out.
- The slug check covers the baseline slugs and the three new ones, not every slug
  a full run would write.
- Only the seven collections with sidecars were gathered.
- A full 5492-id run was not made.
