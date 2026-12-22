---
execution_id: 2026_12_22_07_47_17_WS_EXPERIMENTAL_CODE_BOUNDARY
prompt_id: PROMPT(AD_HOC:WS_EXPERIMENTAL_CODE_BOUNDARY)[2026-12-22T05:42:14+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/LCATS/pull/574
commit: d3ed1640cfd2c4977e148f04be58357ca15e3f4b
created_at: 2026-12-22T07:47:17+00:00
agent: claude-code
instruction_source: project/workstreams/proposed/WS-EXPERIMENTAL-CODE-BOUNDARY.md
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

Created the workstream `WS-EXPERIMENTAL-CODE-BOUNDARY` with `/lrh-workstream`, to carry out `PROP-EXPERIMENTAL-CODE-BOUNDARY` (PR #569). The owner approved the full draft on 2026-12-22 before the file was written.

# Result

Wrote `project/workstreams/proposed/WS-EXPERIMENTAL-CODE-BOUNDARY.md`. It lists six planned work items, none filed yet, so `work_items` is empty.

Two things differ from the proposal's plan, because the project moved on after it was written:

- PR #573 proposes freezing experiments, which would stop the `experiments/08` link, and possibly the `experiments/03` one, from being removed. The workstream records this as an open owner decision, and its exit criterion allows for either answer.
- The proposal said item 6 waits on WI-SF-0131, which is now resolved. The workstream has it wait on WI-SF-0130, WI-SF-0132 and WI-SF-0138 (PR #572) instead, since they still work in the same trial.

# Validation

- `lrh validate`: 0 errors, 371 warnings, none about this file.

# Follow-up

- File items 1 and 2 with `/lrh-work-item` after this PR merges, and add them to `work_items`.
- The four open decisions in the workstream need answers from the owner and Kenny Moorman.
