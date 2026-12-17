---
execution_id: 2026_12_11_05_27_15_WI_SF_0134_DATES_FLAG_SELFREVIEW
prompt_id: PROMPT(AD_HOC:WI_SF_0134_DATES_FLAG_SELFREVIEW)[2026-12-11T05:27:11+00:00]
work_item: AD_HOC
status: landed
rerun_of: 2026_12_11_05_28_03_WI_SF_0134
pr: https://github.com/xenotaur/LCATS/pull/562
commit: b8e38ba4b0a51a77d0082e1f410dd32e8d99f6ac
created_at: 2026-12-11T05:27:15+00:00
agent: claude_app
instruction_source: user_prompt
session_transcript: claude-app:dff6f127-44db-417c-9b1e-0f962af4c00a
---

# Summary

Diff-mode self-review (/lrh-self-review, report-only) of the WI-SF-0134 working-tree diff against main at 9021b5d1, run once before the PR's first push from /lrh-execute. A cold-context general-purpose subagent reviewed the diff with WI-SF-0134's Required Changes and Acceptance Criteria as orientation.

# Result

Three findings; the top one was independently re-verified by the invoking session.

1. Medium, spec mismatch: WI-SF-0134 said a changed dates entry means "a resumed run is refused", but the runner has no resume-refusal mechanism for any input; a changed entry changes that story's date-aware checkpoint fingerprint, so only that stage reruns. Re-verified by reading run_worldcon_spike.py (no refusal path exists). The owner chose to keep the code and amend the WI wording (acceptance criterion and Required Change 3) to "a resumed run does not reuse the stale checkpoint and reruns only that story's date-aware stage".
2. Low: the dates file was read more than once per run and could change mid-run. Fixed: the runner reads it once (bytes hashed and parsed from the same read) via a new public composition_sources.parse_owner_dates; a runner test asserts a single parse.
3. Low: the run plan stored the raw dates-file path. Fixed: it now uses _display_path, like the output root.

The subagent confirmed the rest: no behaviour change without the flag, the validation manifest matches its source notes, and the bad-input tests are meaningful. Fixes were applied in the working tree by the invoking session after the owner's decision, not by the skill (report-only mode).

# Validation

- scripts/test: 3254 tests OK.
- lrh validate: 0 errors.
- git diff --check: clean.
- black 25.11.0 and ruff 0.15.0 on the changed paths including experimental/: clean except the pre-existing F601 on main.
- Fake-backend smoke from the runbook: status complete; both controls dated (1906-07, 1948-04); plan records the dates file path and sha256.

# Follow-up

None from this review.
