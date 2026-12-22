---
execution_id: 2026_12_17_17_26_14_EXPERIMENTAL_CODE_BOUNDARY_CONFIRM
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY_CONFIRM)[2026-12-17T17:13:51+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_17_00_59_40_EXPERIMENTAL_CODE_BOUNDARY
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-17T17:26:14+00:00
agent: claude-code
instruction_source: https://github.com/xenotaur/LCATS/pull/569
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This is the pre-merge confirm-fixes pass on PR #569 (`PROP-EXPERIMENTAL-CODE-BOUNDARY`). It checked the round-1 review fixes against the live diff at head `78c580d2`, not against the review record's claims. The review fixes were written in this session, so a cold subagent given only the diff and the comment bodies did the classification.

# Result

All 4 unresolved review threads were Clear-satisfied, and all 4 were resolved, leaving 0 unresolved:

- **`PRRT_kwDOKlhIbM7FU6k6`** (Codex, bot): the `experiments/08` generator is now a seventh runtime link and is in migration item 6.
- **`PRRT_kwDOKlhIbM7FU-tV`** (Copilot, bot): the runner has a narrow test-orchestration exception, kept in a separate list from the allowlist.
- **`PRRT_kwDOKlhIbM7FU-tw`** (Copilot, bot): the guard flags only runtime uses, and the docstring at `run_pilot_test.py:326-332` is a case its tests must not flag.
- **`PRRT_kwDOKlhIbM7FU-uT`** (Copilot, bot): the seventh link is added, and the original execution record now says seven.

`lrh confirm-fixes check-batch-routine` reported "routine: all 4 thread(s) are Clear-satisfied" (exit 0). With `confirm_fixes_batch: auto_unless_unusual` configured, the threads were resolved without a live wait.

The subagent also found three minor issues, none from a reviewer thread. The owner approved fixing them, and they went into commit `ffb6a664`:

1. `worldcon_spike_test.py:1466-1469` also reads `manifests/contract_canary_manifest.json` through a path relative to the current directory. The proposal now cites it and says the allowlist lists files, so the count of seven still holds.
2. `updated_on` is now 2026-12-17.
3. The Summary now names the runner exception.

The subagent's own re-search found no other runtime link from `src/`, `tests/`, `tools/`, `scripts/` or `experiments/` into `lcats/experimental/`.

Thread-resolution verdict for Step 6: **green**.

# Validation

- `lrh validate`: 0 errors.
- CI at `78c580d2`, before this record: coverage, lint and both test jobs passed. CI and review coverage are checked again at the head commit that carries this record.

# Follow-up

- Step 8: check CI and get a review signal on the new head before any merge.
- After merge: run `/lrh-closeout` for PR #569, and set `session_transcript` in all three execution records.
- `WS-EXPERIMENTAL-CODE-BOUNDARY` is drafted but not yet written.
