# Worldcon Knight/Novum Spike Report

- Report version: `worldcon-knight-novum-spike-report-v1`
- Work item: `WI-SF-0131`
- Mode: `canary`
- Backend: `openai-compatible`
- Model: `gpt-oss:20b`
- Status: `failed`
- Decision: `proceed_with_limitations`
- Stories complete: `7/9`
- Input tokens: `395955`
- Output tokens: `129564`
- Latency seconds: `6423.239`
- Estimated cost USD: `0.0`
- Cumulative estimated cost USD: `0.0`

## Go/No-Go Note

Stop/revise: the spike did not complete structurally.

## Stories

### mass_quantities/2_b_r_0_2_b__vonnegut

- Title: 2 B R 0 2 B
- Status: `complete`
- Knight interval: `5/5`
- Qualified novum count: `0`
- Dominant novum: `None`
- Heinlein temporal category: `evergreen`
- Heinlein temporal verdict as written: `indeterminate`
- Heinlein temporal premises: `9` kept, `5` quarantined
- Sidecar: `experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_temporal_validation/local/post-wi-sf-0137/trial-1/mass_quantities/2_b_r_0_2_b__vonnegut/science-fiction.json`

### anderson/bell

- Title: Anderson - The Bell
- Status: `complete`
- Knight interval: `0/1`
- Qualified novum count: `0`
- Dominant novum: `None`
- Heinlein verdict: `does_not_qualify`
- Heinlein temporal category: `not_applicable`
- Heinlein temporal verdict as written: `does_not_qualify`
- Heinlein temporal premises: `0` kept, `6` quarantined
- Sidecar: `experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_temporal_validation/local/post-wi-sf-0137/trial-1/anderson/bell/science-fiction.json`

### chesterton/blue_cross

- Title: Chesterton - The Blue Cross
- Status: `complete`
- Knight interval: `3/3`
- Qualified novum count: `0`
- Dominant novum: `None`
- Heinlein temporal category: `evergreen`
- Heinlein temporal verdict as written: `indeterminate`
- Heinlein temporal premises: `1` kept, `4` quarantined
- Sidecar: `experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_temporal_validation/local/post-wi-sf-0137/trial-1/chesterton/blue_cross/science-fiction.json`

### london/brown_wolf

- Title: London - Brown Wolf
- Status: `complete`
- Knight interval: `0/0`
- Qualified novum count: `0`
- Dominant novum: `None`
- Heinlein verdict: `indeterminate`
- Heinlein temporal category: `not_applicable`
- Heinlein temporal verdict as written: `indeterminate`
- Heinlein temporal premises: `3` kept, `3` quarantined
- Sidecar: `experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_temporal_validation/local/post-wi-sf-0137/trial-1/london/brown_wolf/science-fiction.json`

### mass_quantities/a_case_of_sunburn__fontenay

- Title: A Case of Sunburn
- Status: `failed`
- Knight interval: `None/None`
- Qualified novum count: `None`
- Dominant novum: `None`
- Sidecar: `None`

- Failure kind: `TruncatedResponseError`
- Failure message: OpenAI response for model 'gpt-oss:20b' was truncated at the max_tokens limit (16384) before the tool call for 'record_science_fiction_evidence' finished generating; its arguments may be incomplete or invalid JSON.

### mass_quantities/a_bad_day_for_sales__leiber

- Title: A Bad Day for Sales
- Status: `complete`
- Knight interval: `5/5`
- Qualified novum count: `0`
- Dominant novum: `None`
- Heinlein verdict: `qualifies`
- Heinlein temporal category: `evergreen`
- Heinlein temporal verdict as written: `qualifies`
- Heinlein temporal premises: `7` kept, `5` quarantined
- Sidecar: `experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_temporal_validation/local/post-wi-sf-0137/trial-1/mass_quantities/a_bad_day_for_sales__leiber/science-fiction.json`

### lovecraft/the_call_of_cthulhu

- Title: The Call of Cthulhu by H. P. Lovecraft
- Status: `failed`
- Knight interval: `None/None`
- Qualified novum count: `None`
- Dominant novum: `None`
- Sidecar: `None`

- Failure kind: `TruncatedResponseError`
- Failure message: OpenAI response for model 'gpt-oss:20b' was truncated at the max_tokens limit (16384) before the tool call for 'record_science_fiction_evidence' finished generating; its arguments may be incomplete or invalid JSON.

### mass_quantities/the_perfect_tribute__andrews

- Title: The Perfect Tribute
- Status: `complete`
- Knight interval: `0/0`
- Qualified novum count: `0`
- Dominant novum: `None`
- Heinlein verdict: `does_not_qualify`
- Heinlein temporal category: `undetermined`
- Heinlein temporal verdict as written: `indeterminate`
- Heinlein temporal premises: `6` kept, `2` quarantined
- Sidecar: `experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_temporal_validation/local/post-wi-sf-0137/trial-1/mass_quantities/the_perfect_tribute__andrews/science-fiction.json`

### mass_quantities/he_walked_around_the_horses__piper

- Title: He Walked Around the Horses
- Status: `complete`
- Knight interval: `3/3`
- Qualified novum count: `0`
- Dominant novum: `None`
- Heinlein verdict: `indeterminate`
- Heinlein temporal category: `undetermined`
- Heinlein temporal verdict as written: `indeterminate`
- Heinlein temporal premises: `3` kept, `4` quarantined
- Sidecar: `experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_temporal_validation/local/post-wi-sf-0137/trial-1/mass_quantities/he_walked_around_the_horses__piper/science-fiction.json`

