---
execution_id: 2026_12_22_08_12_01_WI_PROMOTE_0136_TITLE_CAUSE
prompt_id: PROMPT(AD_HOC:WI_PROMOTE_0136_TITLE_CAUSE)[2026-12-22T08:12:01+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/LCATS/pull/575
commit: fdece1120ddb16e19ebedce346316d528fc74cf4
created_at: 2026-12-22T08:12:01+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-PROMOTE-0136.md
session_transcript: claude-app:6a2dbae2-adca-4a2a-92fe-2e95d3b2a4e0
---

# Summary

Added the traced cause of the three renamed stories to WI-PROMOTE-0136, at the owner's request.

# Result

Replaced the open question in "Decisions and Answers Since Creation" with the finding, its limits and the remaining choice. No code, evidence or corpus files changed. The work item stays proposed.

# Validation

`lrh validate` run before commit. The finding rests on reading `gutenberg_source.py`, the pre-migration gather code, the installed `gutenbergpy` parser, the tracked story files and the three public ebook pages; no gather was run.

# Follow-up

The owner's choice between the primary-title names and the assessed names, with WI-PROMOTE-0136's other options, once the parser work settles.
