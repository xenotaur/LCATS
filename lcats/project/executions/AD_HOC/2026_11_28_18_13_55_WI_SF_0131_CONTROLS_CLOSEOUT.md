---
execution_id: 2026_11_28_18_13_55_WI_SF_0131_CONTROLS_CLOSEOUT
prompt_id: PROMPT(AD_HOC:WI_SF_0131_CONTROLS_CLOSEOUT)[2026-11-28T18:13:49+00:00]
work_item: AD_HOC
status: landed
rerun_of:
pr: https://github.com/xenotaur/LCATS/pull/558
commit: 30c965c3c23af219ca5c6c4f17cbdbb04988d855
created_at: 2026-11-28T18:13:55+00:00
agent: claude_app
instruction_source: project/work_items/proposed/WI-SF-0131.md
session_transcript: claude-app:dff6f127-44db-417c-9b1e-0f962af4c00a
---

# Summary

Backfill record for PR 558, which recorded the two WI-SF-0131 controls before any run: *The Perfect Tribute* (Andrews; faithful historical fiction) and *He Walked Around the Horses* (Piper; alternate history). No primary implementation record existed, so this record carries the work and the CHAIN-NOTE. The work was done in this session at the owner's direction: a corpus scan, the owner's choice of controls, dates from opened Wikipedia pages, then the note and the owner-dates file.

# Result

Added `experimental/science_fiction_analysis_trial/heinlein_temporal_live_validation_controls.md` and `heinlein_temporal_control_dates.json` (`lcats-composition-dates-v1`; upper bounds July 1906 and April 1948; no lower bounds, none supported by an opened source). The expected outcomes are fixed in advance. The faithful story should give `different: absent`. The alternate-history story should give a counted `counterfactual_divergence` premise and `different: present`. The fact table is expected not to audit either story. One review round (two Copilot findings, fixed in `8648055e`), then a confirm pass; squash-merged as `30c965c3`. WI-SF-0131 stays open.

CHAIN-NOTE: cycles=1; stops=0; gates=[chain-init (live reply; chain-defaults consent stale), review-triage approval, merge-and-closeout single ask]; friction=Project Gutenberg down (HTTP 503), so dates rest on Wikipedia only; note="Review caught my own unsupported 1947 lower-bound suggestion for Piper, and a paraphrase that dropped different: present from the agreed outcome."

# Validation

`lrh validate` 0 errors; `git diff --check` clean; dates file loads through `load_owner_dates`; CI 4 of 4 green on the final head `73f3e791`. No model call; no hosted bot retriggered.

# Follow-up

A runner flag to read the owner-dates file, as a new work item that WI-SF-0131 depends on. Lower bounds for both controls (owner decision). WI-SF-0131's live runs.
