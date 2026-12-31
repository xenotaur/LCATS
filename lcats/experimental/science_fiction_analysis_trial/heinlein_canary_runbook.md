# Heinlein Live Canary Runbook

This runbook describes the experiment-local, no-cost live canary of the
optional `sf_heinlein` stage, governed by `WI-SF-0111`. It is a run procedure,
not a paid-run approval, not a claim of theoretical accuracy, and not
Phase 2 validation. The Knight/Suvin canary runbook
(`contract_canary_runbook.md`) is a separate procedure and is not changed by
this one.

## Purpose

Verify, against a real local model and with every artifact persisted, that the
Heinlein stage:

- returns exactly the five criteria (different, essential, human, causal,
  plausible) with valid evidence for every `present` decision;
- has Python derive the verdict and interval, with dependency-rule violations
  quarantined and never repaired;
- never alters Knight or Suvin results, and degrades to a recorded partial
  success when it fails;
- renders correctly, including as `Unavailable` with a warning after a failure.

## Cases and expectations

The manifest `manifests/heinlein_canary_manifest.json` holds exactly two canary
stories. Each carries an operational expectation, loaded by the runner as data,
included in the manifest fingerprint, and copied into every trial's output root
as `manifest_snapshot.json`, so a trial shows which expectations were evaluated.
These are operational checks written before any trial. They are not gold labels
and not evidence of theoretical accuracy.

| Role | Story ID | Operational expectation |
| --- | --- | --- |
| Expected positive | `mass_quantities/2_b_r_0_2_b__vonnegut` | Verdict is `qualifies` or `indeterminate`; none of `different`, `essential`, `human`, `causal` is `absent` |
| Negative control | `anderson/bell` | Verdict is `does_not_qualify` or `indeterminate`, never `qualifies` |

Rationale for each case is recorded in the manifest. `qualifies` is allowed but
not demanded for the positive case because a single local-model run varies.
The control is the same story used as the negative control in the Knight/Suvin
canary, which keeps the two canaries comparable. If either expectation is
changed, the manifest fingerprint changes and a resumed run is refused.

## Preconditions

1. A local Ollama server started with `ollama serve`, reached through a
   **loopback** URL such as `http://localhost:11434/v1`. The runner treats an
   `openai-compatible` endpoint as no-cost only when its host is loopback
   (`localhost` or a loopback IP address). Any other host takes the paid path,
   and `--include-heinlein` is then rejected. For a canary, use the private
   server described under "Private server and preflight" below, not a shared one.
2. Model: `gpt-oss:20b` by default. It is the most vetted local candidate in the
   repository and matches the earlier Knight/Suvin trial. `qwen3:30b-a3b` may be
   run as a separate, clearly labeled candidate. One canary uses one model.
3. Record, before the first trial: the model digest (`ollama list`) and the
   context length the server reports (`ollama ps` once the model is loaded).
   The repository docs do not state a context length, and a small default would
   silently truncate long inputs.
4. Canonical corpora available in the checkout, and the pinned black, ruff and
   test tooling used by CI.
5. Use `--max-tokens 8192` in every local command. At the default 4096-token
   cap the evidence stage has been observed to truncate on its first attempt and
   succeed only on the runner's doubled-limit retry.

## Private server and preflight

The WI-SF-0116 rerun shared its Ollama server with another local agent, which
loaded a different model into the same server during the run, and the machine
slept for about 90 minutes inside one trial. Both obscure latency and can
disturb a stochastic run, so a canary should run on a server of its own and be
checked for both afterwards. The commands below are macOS examples, not
requirements.

### Procedure

1. Pick a loopback port that is not the default `11434` (this runbook uses
   `11435`) and confirm nothing is listening on it; no output means it is free:

   ```bash
   lsof -nP -iTCP:11435 -sTCP:LISTEN
   ```

2. Start a dedicated server in its own terminal, with its output kept in a
   file outside the repository. These are the settings the WI-SF-0116 rerun
   used, with the port changed:

   ```bash
   OLLAMA_HOST=127.0.0.1:11435 OLLAMA_NO_CLOUD=1 ollama serve > /tmp/ollama-canary-11435.log 2>&1
   ```

   A second server alongside the default one shares the same model directory
   (`~/.ollama/models` by default) and competes with it for GPU and unified
   memory, so do not load models in both at once.

3. Keep the first line of that log (`msg="server config"`). It lists the
   settings in effect, including `OLLAMA_KEEP_ALIVE`, `OLLAMA_MAX_LOADED_MODELS`
   and `OLLAMA_CONTEXT_LENGTH`, and belongs in the canary report.
4. Record the model digest and context length from the preconditions against
   the private server by pointing the `ollama` command at it, for example
   `OLLAMA_HOST=127.0.0.1:11435 ollama list` and, once the model is loaded,
   `OLLAMA_HOST=127.0.0.1:11435 ollama ps`.
5. Point the runner at it with `--base-url http://localhost:11435/v1` in every
   command below. Host `localhost` is loopback, so the run stays no-cost.
6. For a long run, keep the machine awake by wrapping the runner command in
   `caffeinate -i`, for example `caffeinate -i env OPENAI_API_KEY=ollama
   PYTHONPATH=src python experimental/science_fiction_analysis_trial/run_worldcon_spike.py ...`.
   `caffeinate` does not prevent every sleep (for example closing the lid on
   battery), so the sleep check below still applies.
7. After the run, check the server log for other clients (see below) and the
   system log for sleep (see below), and write both outcomes into the report.
8. When finished, stop only the server you started, by the process ID of that
   `ollama serve`. Never stop the default server on `11434`: another session may
   be using it.

### Isolation check after the run

`ollama ps` is necessary but not sufficient. It lists the models loaded at the
moment you run it, not who sent requests or what ran in between: in the
WI-SF-0116 rerun its before and after rows were identical while the server log
showed `gemma4:12b` swaps in the middle. The isolation check is the server log,
reviewed for the whole run window:

- **Model loads.** Each model load logs one `msg="template selection"` line
  that names the model (`model=registry.ollama.ai/library/<name>`). In the
  window, every such line must name the target model. A line for any other
  model means another client used the server.
- **Requests.** Each request logs a `[GIN]` line with its method and path.
  The runner sends only `POST /v1/chat/completions`, and since WI-SF-0120 it
  writes one request record per attempt (`request-<stage>[-attempt-N].json`,
  see the inspection checklist). Runs made before WI-SF-0120, such as the
  WI-SF-0116 rerun, have no request records, so this count cannot be checked
  for them. The OpenAI client the backend builds also retries failed requests
  (the installed SDK retries twice by default, including on HTTP 500 and
  connection errors), so one runner attempt can send up to three requests to
  the server and still write one record. The number of
  `POST /v1/chat/completions` lines in the window should therefore be at least
  the number of request records. A higher count is expected when the server
  returned errors that the client retried (the WI-SF-0116 log has 17 `500`
  responses among its 46 chat lines), so use the count as a
  cross-check, not an equality, and look at the status column. A count below
  the number of records needs an explanation (a call that failed before it
  reached the server can have a record and no log line).
  Any `POST /api/chat` or `POST /api/show` line was not sent by the runner. In
  the WI-SF-0116 server log such lines coincide with the `gemma4:12b` loads,
  which the report attributes to another local agent; the log itself does not
  say who sent them, and your own `ollama show` or `ollama run` would produce
  them too. `GET` lines (`/api/tags`, `/api/ps`, `/api/version`, `HEAD /`) can
  come from your own `ollama list` and `ollama ps` or from tools that poll the
  server; note them, and treat them as a signal only if you cannot account for
  them.
- **Limits of the check.** Every client appears as `127.0.0.1`, so client
  identity cannot be proven. A request count that fits the request records (at
  least as many chat lines as records, with any extras explained by retried
  errors) and no foreign model loads is evidence of isolation, not proof, and the private port with its own
  `OLLAMA_HOST` is the actual control. A private server also does not remove
  run-to-run variation in the model's output.

### Sleep check

If any stage took much longer than the measured runner latency (the run log's
stage start and end times against the story's `latency_seconds`), look for a
sleep interval before suspecting the server. On macOS:

```bash
pmset -g log | grep -E "Entering Sleep|Wake from"
```

The `Sleep` and `Wake` lines carry local timestamps. Compare them with the
run log's UTC timestamps. The pattern also matches `DarkWake from ...` lines:
those are brief wakes, and a full wake can be preceded by several of them.
In the WI-SF-0116 rerun the machine slept at 22:57:47 EDT and woke at
00:25:16 EDT, which is what made one stage appear to take 5710 seconds. Do not
use the latency of a stage that spans a sleep. Latency measured on a server
that other clients were using is likewise not comparable between runs.

## Required sequence

1. Run the deterministic test suite (`scripts/test`).
2. Run the fake-backend smoke with the flag. It must process both smoke stories
   and publish a Heinlein verdict for each; zero stories processed is a failure.
3. Run a **flag-off local baseline** on the two canary stories. It doubles as the
   evidence-stage precondition: an evidence-stage failure here is recorded as an
   infrastructure result, not a Heinlein result.
4. Run **three local trials** with the flag on, each in a new output root, with
   `--max-failures 3`. A single trial is not decision-grade.
5. Inspect every trial using the checklist below before starting the next.
6. For an interrupted trial, pass `--resume` with the same output root. A stage
   is reused only when its story, prompt, schema, backend/model, generation
   settings and payload fingerprint match a successful checkpoint, and a changed
   manifest is refused.
7. Apply the bounded retry policy: truncation is retried once with doubled
   `max_tokens`, transient provider or network failures once, content-filter
   failures never, and deterministic validation failures never. Every attempt and
   its usage must remain on disk.
8. Write `heinlein_canary_report.md` and decide proceed, revise, or stop.

## Commands

The commands below use the first canary's output roots,
`results/worldcon_spike/heinlein_canary/local/...`, and the default server
`http://localhost:11434/v1`. The runner creates an output root with `exist_ok`,
so running a command unchanged against an existing root writes into it and
would append to the first canary's persisted results. For a rerun, use a new,
empty root for every trial (the WI-SF-0116 rerun used
`results/worldcon_spike/heinlein_canary_v2/local/...`) and confirm it does not
exist before the run. Use the private server's `--base-url` as described above.

Fake-backend smoke (no model):

```bash
PYTHONPATH=src python experimental/science_fiction_analysis_trial/run_worldcon_spike.py --manifest experimental/science_fiction_analysis_trial/manifests/heinlein_canary_manifest.json --mode smoke --backend fake --include-heinlein --output-root /tmp/lcats-heinlein-canary-smoke
```

Flag-off local baseline:

```bash
OPENAI_API_KEY=ollama PYTHONPATH=src python experimental/science_fiction_analysis_trial/run_worldcon_spike.py --manifest experimental/science_fiction_analysis_trial/manifests/heinlein_canary_manifest.json --mode canary --backend openai-compatible --base-url http://localhost:11434/v1 --model gpt-oss:20b --max-tokens 8192 --max-failures 3 --output-root experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_canary/local/baseline
```

Local trial with the flag (change `trial-1` for each attempt):

```bash
OPENAI_API_KEY=ollama PYTHONPATH=src python experimental/science_fiction_analysis_trial/run_worldcon_spike.py --manifest experimental/science_fiction_analysis_trial/manifests/heinlein_canary_manifest.json --mode canary --backend openai-compatible --base-url http://localhost:11434/v1 --model gpt-oss:20b --include-heinlein --max-tokens 8192 --max-failures 3 --output-root experimental/science_fiction_analysis_trial/results/worldcon_spike/heinlein_canary/local/trial-1
```

The canary gate caps every invocation at two stories and authorizes no paid
calls.

## Inspection checklist

For every trial, read and record:

- the raw `sf_heinlein` response and every persisted attempt, and any
  quarantine record, under `_raw/` and `_quarantine/`;
- the request record of every model-call attempt, `request-<stage>.json` and
  `request-<stage>-attempt-N.json`, next to the raw responses under `_raw/`.
  Each holds the model, temperature, token cap, and the tool-forcing fields
  (tool schema with its `strict` value, and the `tool_choice` block). With the
  OpenAI-compatible backend `request_source` is `provider`, the request as
  built before it was sent, so these files show whether `strict` and a forced
  `tool_choice` were in the request. Other backends record `request_source:
  runner`, the runner-level call arguments only; a backend that supports
  capture also falls back to `runner` when a call fails before it builds the
  request. The records leave out the
  system prompt, the messages and the story text, and a stage reused from a
  checkpoint has none because it made no call. Commit them with the other
  persisted artifacts;
- `analyses.heinlein` in each sidecar: all five criteria present, the verdict
  and interval, and each rationale against its cited evidence;
- that no `present` decision lacks valid supporting evidence, and that none was
  filled in by the runner;
- dependency-rule violations (`essential` or `causal` present while a
  prerequisite is absent): each must be quarantined, and their frequency is a
  prompt-quality signal worth noting;
- that Knight and Suvin results are consistent with the flag-off baseline,
  allowing for ordinary model variation;
- for the date-aware stage: each premise's `anchor.match_notes`, every entry
  under `premise_quarantine` and `criterion_adjustments`, the
  `sf_heinlein_temporal-premises.json` quarantine files, and the kept and
  quarantined premise counts per story (a high quarantine rate is a
  prompt-quality signal, and a story whose premises were all quarantined is not
  the same as a story with no premises);
- `manifest_snapshot.json` is present and identical to the manifest used;
- the detailed rendering and comparison table of the trial's sidecars, with a
  failed story showing `Unavailable` and a warning, never a verdict.

## Resource note

Observed on one flag-off story with `gpt-oss:20b`: about 8 minutes per story,
so about 16 minutes for a two-story trial. Timings from a shared server, or from a
run that spanned a machine sleep, are not comparable (see "Private server and
preflight"). The Heinlein stage is expected to add
roughly 15 percent, so plan on 18 to 20 minutes per trial and about 80 minutes
for the baseline plus three trials. These figures come from a single uncommitted
probe and are planning estimates, not measurements.

## Per-trial output layout

```text
results/worldcon_spike/heinlein_canary/
  local/baseline/
  local/trial-1/ trial-2/ trial-3/
```

Each trial retains the manifest snapshot, raw stage responses, normalized
records, quarantine files, run log, checkpoints, validated sidecars, summary,
and report. Outputs stay outside `data/`, `corpora/`, and production promotion
paths.

## Stop conditions

- The corpora are unavailable, or the server is not reachable through a loopback
  URL.
- Any story fails structural sidecar assembly, or any output escapes the
  experiment output root.
- A `present` Heinlein criterion lacks valid supporting evidence, or a dependency
  violation is accepted without quarantine.
- A retry occurs without a persisted attempt artifact and usage record.
- Any paid model call would be made.
- A trial is not persisted before the next trial starts.
- Provider-wide or infrastructure failures make a trial uninterpretable.
- The runner's persisted stage decision is operational guidance only; it is not
  evidence of theoretical accuracy, human agreement, or production readiness.

## Report requirements

`heinlein_canary_report.md` must distinguish:

- structural contract success;
- results against the pre-set expectations for each case;
- partial successes, quarantined stages, and coercions or repairs;
- input and output token usage and latency;
- repeatability across the three trials and agreement with the baseline;
- evidence-stage failures, kept separate from Heinlein-stage results;
- a proceed, revise, or stop recommendation.

The canary must not be described as Phase 2 validation, human agreement, or
evidence of theoretical accuracy.

## Paid backends are excluded

The Heinlein stage adds one model call per story that no reviewed paid-run
estimate covers, so the runner rejects `--include-heinlein` whenever a paid call
would be made. Covering a fourth call in a paid run needs separate work: a
reviewed estimate, the Heinlein prompt and schema in the approval snapshot's
fingerprints, and an explicit relaxation of the rejection. `WI-SF-0016` is the
closest existing item.

## Invalidation

Results apply to the current `heinlein-five-v1` rubric wording. If a later
comparison finds a difference that changes the meaning of a condition and a
`heinlein-five-v2` rubric is minted, rerun the canary. A wording-only change to
the rubric text changes the Heinlein stage prompt, so earlier Heinlein
checkpoints are not reused.

## Date-aware stage (opt-in)

`--include-heinlein-temporal` adds a separate stage, `sf_heinlein_temporal`,
that extracts a story's material premises with their standing timelines and
judges `essential` and `causal` in the author's frame. It is governed by
`PROP-LCATS-HEINLEIN-TEMPORAL-REFERENCE` and implemented by `WI-SF-0127`. It
leaves the five-criterion stage, its prompt and its checkpoints untouched, and
its live validation is `WI-SF-0131`. That validation's first trial
(2026-12-14) failed the stage on eight of nine stories because premise quotes
were not exact copies; `WI-SF-0137` changed premise anchoring and added
per-premise quarantine (below), so trials run before it are not comparable
with later ones.

Inputs: `--analysis-date` (default today), `--model-knowledge-cutoff`, and an
owner-supplied composition interval with `--composition-earliest` and
`--composition-latest`. With no interval the stage records an unbounded one and
says so. For a run over several stories, `--composition-dates-file PATH` instead
gives each story its own interval from an owner-dates file
(`lcats-composition-dates-v1`, read by
`lcats.analysis.science_fiction.composition_sources`); a story with no entry gets
an unbounded interval with a caveat. The file cannot be combined with
`--composition-earliest` or `--composition-latest`, needs
`--include-heinlein-temporal`, and is checked for every selected story before any
model call. The run plan records its path and sha256 and lists the stories it
dates, the stories it does not, and any story IDs it names that are not in the
run. Each story's interval is part of that story's date-aware checkpoint, so a
changed entry reruns only that story's date-aware stage. `human` is copied from this run's Heinlein record when `--include-heinlein`
is also set and that record is complete and matches the story and evidence set;
otherwise it is `not_computed` and the stage still runs. The source analysis ID
is part of the stage checkpoint fingerprint.

After a record is built, its premises are audited against a small curated fact
table (`lcats.analysis.science_fiction.fact_table`; seeded with Mars, Venus and
Mercury cases whose cited sources were opened and read). A premise that matches
one entry and agrees on how the fact ended and when it changed has the periods
since that change labelled `table_confirmed`; a disagreement, an ambiguous match,
an empty timeline or a counterfactual premise (`not_comparable`) is recorded
under `fact_audit`; an unmatched or negated premise is untouched. The audit never
changes a derived status, and a record with nothing to report has no
`fact_audit` key. The table is a seed, not an authority, and matches on strict
term groups because the stage does not supply a stable fact identifier.

Premise anchoring (`WI-SF-0137`). A premise quote is matched only inside the
paragraph it cites: exactly, then ignoring differences in spaces and line
breaks, then the same after removing one pair of quotation marks wrapped around
it. Case, quotation-mark style and dashes are never relaxed, a quote shortened
with an ellipsis is never accepted, and a premise is never moved to another
paragraph. A paragraph ID written with fewer digits (`p003`) is read as the
padded ID (`p00003`) only when that paragraph exists. Each variation used is
recorded in the anchor's `match_notes`, and the stored quote is the paragraph's
own text at the stored offset. A premise that still fails, or has missing or
unexpected keys or invalid values, is quarantined by itself: the record lists
it under `premise_quarantine` with its reason, and the run writes
`_quarantine/<run>/<story>/sf_heinlein_temporal-premises.json` and a
`premises_quarantined` run-log event. References to a quarantined premise are
removed from `essential` and `causal` and listed under `criterion_adjustments`;
a `present` criterion left with no premise becomes `ambiguous`. A response that
is malformed as a whole still fails the stage. The summary and report give each
story's kept and quarantined premise counts.

Like the Heinlein stage it is rejected on any paid-call backend, with its own
message, because it adds a model call per story that no approved estimate covers.

Fake-backend smoke (no model):

```bash
PYTHONPATH=src python experimental/science_fiction_analysis_trial/run_worldcon_spike.py --manifest experimental/science_fiction_analysis_trial/manifests/heinlein_canary_manifest.json --mode smoke --backend fake --include-heinlein --include-heinlein-temporal --analysis-date 2026-11-10 --output-root /tmp/lcats-heinlein-temporal-smoke
```

It processes both smoke stories and publishes a `heinlein_temporal` record for
each. The fake response is a fixed placeholder, so its category and verdict say
nothing about the stage's quality.

The date-aware live validation (`WI-SF-0131`) uses
`manifests/heinlein_temporal_validation_manifest.json`: nine canary stories with
expectations the owner re-confirmed before the file was written, and the two
date-aware controls as its smoke stories. A fake-backend smoke of that manifest
with the controls' owner dates:

```bash
PYTHONPATH=src python experimental/science_fiction_analysis_trial/run_worldcon_spike.py --manifest experimental/science_fiction_analysis_trial/manifests/heinlein_temporal_validation_manifest.json --mode smoke --backend fake --include-heinlein --include-heinlein-temporal --analysis-date 2026-12-10 --composition-dates-file experimental/science_fiction_analysis_trial/heinlein_temporal_control_dates.json --output-root /tmp/lcats-wi-sf-0134-smoke
```

For the canary run, pass `heinlein_temporal_validation_dates.json` instead: it
dates all nine stories (the seven canary stories, each cited to sources opened
on 2026-12-11 and accepted by the owner, plus the two control entries copied
unchanged), so no story is left unbounded. The controls file stays as the
record of the controls' own dating. A fake-backend check of the full canary set
with that file:

```bash
PYTHONPATH=src python experimental/science_fiction_analysis_trial/run_worldcon_spike.py --manifest experimental/science_fiction_analysis_trial/manifests/heinlein_temporal_validation_manifest.json --mode canary --backend fake --include-heinlein --include-heinlein-temporal --analysis-date 2026-12-11 --composition-dates-file experimental/science_fiction_analysis_trial/heinlein_temporal_validation_dates.json --output-root /tmp/lcats-wi-sf-0131-canary-fake
```

The run plan's `composition_dates` entry should list nine stories with dates
and none without.

## Reasoning length and output split (WI-SF-0139)

In the `WI-SF-0131` trials the shared evidence stage ran out of output room on
long stories (The Call of Cthulhu and A Case of Sunburn in trials 1 and 2, and
The Blue Cross on its first trial-3 attempt) and saved empty content with no
tool call, although successful evidence answers are
only about 930 to 3,000 characters of JSON. The likely cause is the model's
hidden reasoning, but those trials recorded nothing that shows it.

**What every attempt now records.** Each raw response file
(`<stage>.json`, `<stage>-attempt-N.json`) and each failure file
(`<stage>-backend-error*.json`) has an `output_split`:

- `"unit": "tokens"` when the server's usage reports a reasoning token count
  (`usage.completion_tokens_details.reasoning_tokens`);
- otherwise `"unit": "characters"` when the message carries a reasoning field
  (`reasoning`, as Ollama names it, or `reasoning_content`), measuring the
  reasoning field and the answer (content plus tool-call arguments) the same way;
- otherwise `{"available": false}`. Treat that as unknown, not zero.

`source` names the field the numbers came from. A reported reasoning token
count of 0 is not used when the message carries reasoning text; the
characters are recorded instead. A failure file also keeps any
reasoning text in `reasoning_content`, apart from `raw_content`, so a truncated
attempt shows what filled it without changing what the runner parses as the
answer. Characters and tokens are not comparable with each other, or with
`output_tokens`; compare an attempt's reasoning against its own answer.

**The setting.** `--reasoning-effort low|medium|high` sends the chat
completions `reasoning_effort` parameter on every call. It is off by default and
accepted only with `--backend openai-compatible`; the runner refuses it for
every other backend. When set it is recorded in the run plan and in every stage
fingerprint, so all stages of that run are recomputed, and checkpoints from a
run without it are not reused (nor are its checkpoints reused by a run without
it). Runs without it keep their existing fingerprints.

**Which servers honor it.** Not yet checked in this repository: no live run has
used the setting. Ollama's OpenAI-compatibility documentation lists
`reasoning_effort` among the accepted parameters
(<https://docs.ollama.com/api/openai-compatibility>, checked 2026-12-31), but a
server may ignore it or reject an unsupported value, and a user reports
`gpt-oss:20b` still reasoning at length with `low`
(<https://huggingface.co/openai/gpt-oss-20b/discussions/28>, a single report,
not verified here). The request record
(`request-<stage>.json`) shows whether the parameter was sent; only the recorded
split shows whether it had an effect.

**Using it in the follow-up live run.** Rerun the long stories (Cthulhu,
Sunburn, Blue Cross) on a new empty output root, once without the setting and
once with `--reasoning-effort low`, on the private server as above. Keep
`--max-tokens 8192`; input plus a 16,384-token retry already fills the
32,768-token context for Cthulhu. For each evidence attempt read `output_split`:

- reasoning large and the answer near zero on a truncated attempt confirms that
  reasoning fills the output;
- if `low` brings the evidence stage to completion with the reasoning share
  clearly smaller, long stories fit with the setting;
- if the answer itself is long, the remedy is a separate item (an evidence
  cap), not this setting;
- if the split is unavailable, the server reports neither field and the run
  cannot decide the question.

A reasoning limit may also change answer quality, so compare verdicts with
the runs without it, not only completion. Follow the inspection checklist and
the stop conditions above.
