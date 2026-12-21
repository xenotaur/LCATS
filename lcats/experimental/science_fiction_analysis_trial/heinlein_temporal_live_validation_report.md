# Live validation of the date-aware Heinlein stage (WI-SF-0131)

**Recommendation: revise. Do not use `sf_heinlein_temporal` output from
`gpt-oss:20b` as an analysis result.** The software did its job: it anchored or
set aside every premise, and the date-aware stage never failed a story it
reached. The model's answers are the
problem. They are not stable across trials, they usually treat the story's own
say-so as real-world evidence, and they get The Blue Cross and the
historical-fiction control wrong in every trial.

This is a small set: nine hand-picked stories, one local model, three trials
with two distinct outputs. It is not a corpus sample, and it does not validate
the design or the model. The comparisons below are one rater's (Claude's)
reading. The owner accepted the hand-trial readings on 2026-12-19.

## What was run

| | Pre-fix trial 1 | Trial 1 | Trial 2 | Trial 3 |
|---|---|---|---|---|
| Output root, under `results/worldcon_spike/heinlein_temporal_validation/local/` | `trial-1/` | `post-wi-sf-0137/trial-1/` | `post-wi-sf-0137/trial-2/` | `post-wi-sf-0137/trial-3/` |
| Start (UTC) | 2026-12-14 19:59 | 2026-12-17 18:41 | 2026-12-18 03:42 | 2026-12-18 17:39 |
| Stories completed | 9 of 9 | 7 of 9 | 7 of 9 | 9 of 9 |
| Date-aware records completed | 1 of 9 | 7 of 7 reached | 7 of 7 reached | 9 of 9 |
| Story latency, total | 3,929 s | 6,423 s | 3,833 s | 3,829 s |

Settings: `gpt-oss:20b` (digest `17052f91a42e`) on Ollama 0.32.5, a private
server on `127.0.0.1:11435`, context 32,768, temperature 0, `--max-tokens 8192`,
analysis date 2026-12-14, and dates for all nine stories from
`heinlein_temporal_validation_dates.json`. Trials 1 to 3 ran at commit
`c869feac`. No paid call was made.

The pre-fix trial is kept as evidence of the defect that WI-SF-0137 fixed. It
used the earlier prompt and quote matching, so it is **not** one of the three
trials.

**Gap against the work item.** Sunburn and Cthulhu have one date-aware result
each, not three, so the "three trials each" criterion is not met for them. In
trials 1 and 2 their evidence stage was cut off twice and the date-aware stage
never ran. Sunburn hit the token limits, 8,192 and then 16,384. Cthulhu's second
attempt stopped at 14,144 output tokens, where input plus output reached the
32,768-token context, so a higher token limit alone would not fix it. The owner
accepted this gap on 2026-12-19, so the stability of these two stories is unknown.

**Partial successes.** "Completed" includes stories where another stage failed.

- The five-criterion stage failed for 2 B R 0 2 B and The Blue Cross in trials 1
  and 2, and for Brown Wolf and He Walked Around the Horses in trial 3. Each
  response was malformed or lacked required evidence.
- In trial 3, The Blue Cross has no Knight result: the server could not parse the
  model's tool call on either attempt. Its evidence stage was also cut off once
  and succeeded on retry.

### Isolation and sleep checks

- **Sleep:** the macOS power log shows no sleep during any of the three trials.
- **Isolation, trials 2 and 3:** each server log shows one model load, the target
  model, and no requests other than the runner's and this session's two status
  checks.
- **Request counts:** trial 2 has 39 request records against 39 successful and 2
  failed (HTTP 500) chat calls. Trial 3 has 47 records against 45 successful and
  8 failed. The OpenAI client's own retries account for the
  difference; each record can cover up to three calls.
- **Isolation, trial 1:** counts noted at the time were 41 successful responses
  of any kind and 4 failed ones, for 39 request records. That server log was not
  kept, so neither the counts nor the model-load check can be repeated.
- The server logs are outside the repository and are not committed.
- Trial 1 took 107 minutes and trial 2 took 64 for identical output. The cause is
  unknown, so latency is not comparable between trials.

## Stability: not stable

| Pair | Model responses in both | Identical |
|---|---|---|
| Trial 1 and trial 2 | 35 | 35 |
| Trial 1 and trial 3 | 34 | 0 |
| Trial 2 and trial 3 | 34 | 0 |

**The evidence stage varies on identical input.** Saved input hashes
(`fingerprint.inputs` in each stage checkpoint) show the same payload, system
prompt, tool schema and settings on the first request for all nine stories in all
four runs, including the pre-fix trial. The hashes do not cover retries: in trial
3, The Blue Cross succeeded only on a retry at 16,384 tokens, so its answer is not
an identical-settings comparison. Trials 1 and 2 gave the same answers; the pre-fix trial and
trial 3 each gave different ones. That is three distinct outputs in four runs.

**The date-aware stage varies on nearly identical input.** It reads the story
text, not the evidence records. From the evidence stage it receives only an
opaque evidence-set ID, plus the `human` status and source ID from the
five-criterion record. For three stories that ID string is the only input that
changed between trials 1 and 3, and the verdict changed for all three:

| Story | Trial 1 | Trial 3 |
|---|---|---|
| Bell | does not qualify | qualifies |
| A Bad Day for Sales | qualifies | indeterminate |
| The Perfect Tribute | indeterminate | qualifies |

The payloads are not byte-identical, so these runs cannot separate the effect of
the changed ID from variation in the server. Neither is a good reason for a
verdict to change. The Knight, Suvin and five-criterion stages do read the
evidence records, so some of their variation is a knock-on effect.

**Cause not found.** Trial 3's server differed from trial 2's in free memory
(12.5 GiB against 7.7 GiB), timings and ports. Its errors began after its
answers had already diverged.

**Results by story.** Trial 2 equals trial 1. "Kept" and "set aside" count
premises. "Shared" is my matching of kept claims by meaning.

| Story | Trial 1: kept / set aside, category, verdict | Trial 3: kept / set aside, category, verdict | Shared |
|---|---|---|---|
| 2 B R 0 2 B | 9 / 5, evergreen, indeterminate | 9 / 0, undetermined, indeterminate | 7 |
| Bell | 0 / 6, not applicable, does not qualify | 5 / 1, evergreen, qualifies | 0 |
| The Blue Cross | 1 / 4, evergreen, indeterminate | 4 / 2, evergreen, qualifies | 1 |
| Brown Wolf | 3 / 3, not applicable, indeterminate | 4 / 6, undetermined, does not qualify | 2 |
| A Case of Sunburn | not reached | 5 / 3, undetermined, indeterminate | |
| A Bad Day for Sales | 7 / 5, evergreen, qualifies | 2 / 4, undetermined, indeterminate | 2 |
| The Call of Cthulhu | not reached | 4 / 2, undetermined, indeterminate | |
| The Perfect Tribute | 6 / 2, undetermined, indeterminate | 4 / 1, evergreen, qualifies | 2 |
| He Walked Around the Horses | 3 / 4, undetermined, indeterminate | 3 / 4, undetermined, indeterminate | 1 |
| **Total** | **29 / 29** | **40 / 23** | **15 of 29** |

The verdict agrees on 2 of the 7 stories with both results, and the category on
2 of 7. Vonnegut shows that wording is not the main issue: seven claims recur,
but trial 1 calls them `ordinary` and `supported` and trial 3 calls them
`counterfactual_divergence` with no timeline.

## Why the answers are wrong

**1. The story is used as evidence for itself.** A timeline should say how a
claim stood in the real world. In trial 1, "All diseases were conquered" is
`supported` for all time, with the source given as "story". Of the premises with
a timeline, 13 of 22 in trial 1 and 10 of 13 in trial 3 cite the story or the
author's invention as support. This makes impossible or invented claims look
plausible and `evergreen`.

**2. Otherwise the timeline is often missing.** It is empty for 7 of 29 premises
in trial 1 and 27 of 40 in trial 3. The stage then correctly reports
`undetermined`. No premise in any trial has a `dated_prediction`, even where the
story states a year.

**3. Fictional people and events are counted as new facts about the world.**
"Valentin is the head of the Paris police" is marked novel, so `different`
becomes `present` for a realist detective story. The same happens in *The
Perfect Tribute*.

**4. Quotes are still altered.** Of the premises set aside in trials 1 and 3:

| Reason | Trial 1 | Trial 3 |
|---|---|---|
| Words, capitals or punctuation changed | 10 | 13 |
| Only dash or quotation-mark style, the spacing around dashes, or a non-breaking space differs; right paragraph | 7 | 5 |
| Real quote, wrong paragraph | 4 | 3 |
| Shortened with an ellipsis | 2 | 2 |
| Stray `date` key (all in Bell) | 6 | 0 |
| **Total** | **29** | **23** |

One trial 1 quote in the wrong-paragraph row also differs in typography. The
changed quotes are near-copies, not inventions, but the changes can matter. In
Sunburn the model replaced "amplifies the magnetic field of Mars" with "and an
auxiliary power station", which removed the claim that depends on the date.

## Comparison with the hand trial

The hand trial (`heinlein_temporal_premise_trial.md`) is one rater's reading of
six stories, not a gold standard. **On 2026-12-19 the owner accepted the hand
trial's reading for all six stories**, including that invented characters and
events do not by themselves make a story's world different from the author's. The
disagreements below therefore count as model errors.

| Story | Agreements | Disagreements |
|---|---|---|
| Bell | Trial 1's verdict, does not qualify, but only because no premise survived. Trial 3's `different: present`. | Neither trial keeps the holy bell and spirits, the hand trial's one counted premise. Trial 1 has `different: absent` (hand trial: `present`) and plausibility `present` (hand trial: `absent`). Trial 3 calls five fairy-tale events `supported`, including the owl explanation that the story offers as a rumor, and returns `qualifies` with plausibility `present`. |
| 2 B R 0 2 B | Cured aging and disease, the stable population and the volunteer-death law appear in both trials. `different` is present in both. Trial 1's plausibility is `present`. | Trial 1 says `supported` where the hand trial says `open`; trial 3 gives no timeline. Both miss the twenty-billion population and the year-2000 claim, so the expired date is not flagged. |
| A Bad Day for Sales | Trial 1 has the robot and the strike on Manhattan, both `open`, with plausibility `present`. This is the best match in the set. | Trial 1 also counts sales-patter details as premises. Trial 3 sets the strike aside over typography and gives no timelines. |
| A Case of Sunburn (trial 3 only) | The blue mist and the 1985 colony appear. `different` is present. | **The stage misses the one story whose answer depends on the date.** There is no 1965 change, no magnetic field and no expired 1985 or 2020 date. The category is `undetermined`; the hand trial has it plausible when written and not today. |
| The Blue Cross | Trial 3 has the Congress as `supported` and not novel. | Both trials give `different: present`; the hand trial says `absent` with no speculative premises. Trial 1 labels Valentin a `counterfactual_divergence`. Trial 3 returns `qualifies`. |
| Brown Wolf | `different: absent` in both. Trial 1 keeps the dog's travel speed and has no speculative premises. | Neither keeps the California setting. Trial 3 reports speculative premises only because its timelines are empty. |

## The two added controls

**The Perfect Tribute (expected `different: absent`): failed in all three
trials.** `different` is `present` each time, from scenes the author invented
about Lincoln and a wounded soldier.

- Trials 1 and 2 have one contradicted counted premise, but it is not the
  disputed-anecdote kind. The claim that Lincoln was President in 1863 is called
  contradicted before 1861 and after 1865, which confuses his term of office with
  the standing of the claim.
- Trial 3 calls the disputed story that Lincoln wrote the address on the train
  `supported`, with the source "Historical record".

**He Walked Around the Horses (expected `different: present` and a counted
`counterfactual_divergence`): passed as written in all three trials, but
weakly in trials 1 and 2.** In trials 1 and 2 the only such premise is Bathurst's 1809
disappearance, which really happened, so the label is wrong. Trial 3 keeps his
detention and shooting in the other history, though it also labels his real post
as British envoy a divergence. The clearest statement of the
changed history, Baron Stein as Minister of Agriculture rather than Chancellor,
was set aside in every trial because the quote was altered.

## Model-asserted dates against the fact table

The fact table (`facts/heinlein_fact_table.json`) matched **no premise in trials
1 to 3**, so this check found no disagreements because it had nothing to compare.
It holds three facts: a thick Martian atmosphere, a temperate Venus, and Mercury's
rotation. None covers Sunburn's blue mist or magnetic field, so it could not have
tested that story's key claims as the hand trial states them.

The only timeline dates the model asserted in trials 1 to 3 are 1861 and 1865,
for Lincoln's presidency in trials 1 and 2. The table does not cover them. As
years they fit his term, but they are misused, as described above.

## Comparison with the existing Heinlein record

`human` is copied from the five-criterion record by design, so it never
differs. It is `not_computed` where that stage failed: 2 B R 0 2 B and The Blue
Cross in trials 1 and 2, and Brown Wolf and He Walked Around the Horses in
trial 3. Those stories have no comparison for that trial.

Every `essential` and `causal` difference:

| Trial | Story | Criterion | Existing | Date-aware | Explained by the author-time frame? |
|---|---|---|---|---|---|
| 1, 2 | Bell | essential, causal | absent | ambiguous | No. Every supporting premise was set aside. |
| 1, 2 | The Perfect Tribute | essential, causal | absent | present | No. Invented scenes count as new conditions. |
| 3 | 2 B R 0 2 B | causal | not assessable | present | No. The existing stage cited no linking evidence. |
| 3 | Bell | essential, causal | absent | present | No. Story events count as premises. |
| 3 | The Blue Cross | essential, causal | absent | present | No. Characters and their actions count as premises. |
| 3 | A Bad Day for Sales | causal | present | ambiguous | No. Supporting premises were set aside. |
| 3 | The Perfect Tribute | essential | not assessable | present | No. Same cause as in trial 1. |
| 3 | The Perfect Tribute | causal | ambiguous | present | No. Same cause as in trial 1. |

**The author-time frame explains none of these differences.** `different` and
`plausible` also differ for several stories, and each sidecar lists them under
`comparison_with_existing`. I found no case there that the frame clearly
explains either. The closest is Brown Wolf in trial 1, where `different` moves
from present to absent, but the existing record's reasons are the wolf's
unusual speed and a misreading of a figure of speech about songs, not a
reader-time view.

## Operational expectations

The manifest set these before any run. They are checks, not gold labels, and for
the seven canary stories they apply to the **five-criterion** stage.

| Story | Trials 1 and 2 | Trial 3 |
|---|---|---|
| 2 B R 0 2 B | not testable, stage failed | met |
| Bell | met | met |
| The Blue Cross | not testable, stage failed | met |
| Brown Wolf | met | not testable, stage failed |
| A Case of Sunburn | not reached | met |
| A Bad Day for Sales | met | met |
| The Call of Cthulhu | no expectation set | no expectation set |
| The Perfect Tribute (date-aware) | **not met** | **not met** |
| He Walked Around the Horses (date-aware) | met, weakly | met |

The five-criterion stage returned `does_not_qualify` for Bell in all three trials
and for The Blue Cross in trial 3. The date-aware stage returned `qualifies` for
both in trial 3.

## Cost of the extra stage

One call per story that reaches the stage, with no runner retries. All runs were
local, so the money cost is $0.

| | Trial 1 | Trial 2 | Trial 3 |
|---|---|---|---|
| Calls | 7 | 7 | 9 |
| Input tokens (share of run) | 66,492 (17%) | 66,492 (17%) | 97,155 (20%) |
| Output tokens (share of run) | 32,059 (25%) | 32,059 (25%) | 40,435 (34%) |
| Stage time | 1,307 s | 990 s | 1,244 s |
| Mean per story | 187 s | 141 s | 138 s |

The run totals include cut-off attempts, whether or not a retry then succeeded.

## Recommended next steps

These need a new work item. Nothing here changes the stage, prompt or rubric.

1. **Redefine a premise and its standing in the prompt.** A premise is a claim
   about how the world works, not a character or plot event. A timeline records
   real-world evidence, never what the story says.
2. **Check the source in code.** Treat a timeline whose source is the story or
   the author's invention as unknown instead of `supported`.
3. **Repeat the stage on byte-identical input.** Fix or remove the IDs the model
   can see, then run it several times to measure its own variation.
4. **Fit long stories into the context.** Cthulhu's evidence stage needs a larger
   context or a shorter answer, not only a higher token limit.
5. **Decide whether to relax dash and quotation-mark style.** That alone would
   recover 6 of 29 premises in trial 1 and 3 of 23 in trial 3, or 7 and 4 if
   spacing around dashes is relaxed too. A fifth trial 3 premise also needs
   non-breaking spaces treated as spaces. It reverses a WI-SF-0137
   choice and does not fix the wrong answers, so it ranks below the first two.
6. **Try a stronger model** after items 1 and 2. These runs cannot separate the
   prompt's faults from the model's limits.

WI-SF-0132, which decides the five-criterion prompt, should not treat these runs
as support for the author-time frame. They do not test it fairly either way.

## Checking these figures

Verdicts, premises, timelines, reasons and comparisons are in each story's
`science-fiction.json` under `analyses.heinlein_temporal`. Calls, tokens and
timings are in `_raw/`, `worldcon_spike_summary.json` and
`worldcon_spike_run_log.jsonl`. Input hashes are in the stage checkpoints,
`<story>-<hash>/<stage>.json`. The server and power logs are not committed, so
claims that rest on them cannot be checked from this repository. The typography split normalizes dash and
quotation-mark style, spacing and emphasis marks, then looks for the quote in the
cited paragraph. The "shared" column and the hand-trial comparison are judgments.
