---
execution_id: 2026_12_31_06_30_43_WI_PROMOTE_0136_STORY_NAMES
prompt_id: PROMPT(AD_HOC:WI_PROMOTE_0136_STORY_NAMES)[2026-12-31T06:30:39+00:00]
work_item: AD_HOC
status: in_progress
rerun_of:
pr: https://github.com/xenotaur/LCATS/pull/585
commit:
created_at: 2026-12-31T06:30:43+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-PROMOTE-0136.md
session_transcript: claude-app:6a2dbae2-adca-4a2a-92fe-2e95d3b2a4e0
---

# Summary

Recorded the owner decision on the three renamed stories in WI-PROMOTE-0136 and corrected a statement about PR #555.

# Result

The open choice is now an owner decision to accept the primary-title names, with the follow-up it leaves. The statement that PR #555 does not change gatherers/parser.py was false (the file listing it rested on had been cut off) and is corrected; the conclusion that the renames remain still holds. No code, evidence or corpus files changed.

# Validation

`lrh validate` run before commit. PR #555 parser.py read at heads 3809ddf6 and d6fa68ba; no gather was run.

# Follow-up

Rename the three corpus folders, sidecars and baseline with the chosen release option.
