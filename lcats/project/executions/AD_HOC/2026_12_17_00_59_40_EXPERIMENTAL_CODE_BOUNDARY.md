---
execution_id: 2026_12_17_00_59_40_EXPERIMENTAL_CODE_BOUNDARY
prompt_id: PROMPT(AD_HOC:EXPERIMENTAL_CODE_BOUNDARY)[2026-12-16T22:02:30+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/LCATS/pull/569
commit: 2e7d4e9696276e2fc691d3eb90069b875aa2e872
created_at: 2026-12-17T00:59:40+00:00
agent: claude-code
instruction_source: project/design/proposals/proposed/experimental-code-boundary/00_proposal.md
session_transcript: claude-app:adc93b7c-d5fa-44af-bc79-576ec0c52a98
---

# Summary

This record covers planning for a rule that main code and tests must not depend on `lcats/experimental/`. It also covers how experimental tests are held to a lighter standard and run separately. The owner asked for the work after the PR #565 discussion, and the session ran `/lrh-design` and then `/lrh-proposal`.

# Result

The session added `PROP-EXPERIMENTAL-CODE-BOUNDARY` at `project/design/proposals/proposed/experimental-code-boundary/00_proposal.md`, with status `proposed`. The proposal makes four decisions:

- dependencies point one way, out of `experimental/` only;
- experimental tests meet a lighter standard;
- a separate runner, `scripts/test_experimental`, runs each project in its own process and has an advisory workflow;
- a guard test enforces the boundary, starting from a shrink-only allowlist of the seven current runtime links (corrected from six in review: the `experiments/08` generator was missed), plus a separate, narrow exception for the experimental test runner.

The design was revised twice during the session as the owner corrected the facts. PR #565 had been a merge-conflict collision, not a dependency that Kenny's code introduced. Kenny also wanted a lighter testing standard for experimental code. The owner accepted the revised design on 2026-12-16, and the proposal was opened as PR #569. No code or tests changed.

# Validation

- `lrh validate`: 0 errors. None of the 371 existing warnings are about the new file.
- The proposal's file:line citations were checked against `origin/main` at `6de929c9`. The branch was cut from `cfa5debc`.

# Follow-up

- Define `WS-EXPERIMENTAL-CODE-BOUNDARY` and its work items with `/lrh-workstream` and `/lrh-work-item`.
- The proposal's four open questions still need answers: fixture copies, the declaration format, the graduation destinations, and the unverified `backmatter` import shadowing.
- After PR #569 merges, run `/lrh-closeout` and set `session_transcript`.
