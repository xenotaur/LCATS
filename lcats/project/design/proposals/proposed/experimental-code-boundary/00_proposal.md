---
id: PROP-EXPERIMENTAL-CODE-BOUNDARY
type: design_proposal
title: "One-way boundary and a separate test tier for lcats/experimental/"
status: proposed
created_on: 2026-12-16
updated_on: 2026-12-16
implementation_status: not_started
implemented_by: []
supersedes: []
superseded_by: null
related_design:
  - "lcats/STYLE.md"
  - "lcats/experimental/README.md"
  - "lcats/scripts/smoke"
  - "lcats/tests/smoke/run.py"
  - "lcats/project/work_items/proposed/WI-NLP-TEST-ISOLATION.md"
---

## Summary

Code under `lcats/experimental/` may depend on the `lcats` package, but
nothing outside it may depend on `lcats/experimental/`. That covers
`src/`, `tests/`, `tools/`, `scripts/` and the repository-root
`experiments/`. Experimental code keeps its own tests at a lighter
standard. A separate `scripts/test_experimental` command runs those tests, one
project at a time, outside the main test suite. A guard test in
`lcats/tests/` enforces the boundary.

## Background / Motivation

`lcats/STYLE.md:77` says only that `lcats/experimental/` holds prototypes
that "May be removed or graduate". It sets no rule on which code may
depend on them. `STYLE.md:100` asks contributors to "Format/lint/test
changed experiment code explicitly" but gives no command for doing so.

Agents wrote main tests that reach into `experimental/`. On
`origin/main` at `6de929c9`, five modules under `lcats/tests/` do this:

- `tests/analysis_tests/science_fiction/worldcon_spike_test.py:14`
  imports `run_worldcon_spike`.
- `tests/analysis_tests/science_fiction/experiment_runner_test.py:10`
  imports `run_trial`.
- `tests/analysis_tests/science_fiction/rendering_test.py:280` reads a
  recorded result. The path is relative to the current directory, so the
  test passes only when run from `lcats/`.
- `tests/analysis_tests/model_comparison_harness_test.py:13` adds
  `experimental/model_comparison` to `sys.path`.
- `tests/analysis_tests/text_segmenter_test.py:915` reads three
  `scenes.json` files.

One durable experiment also reads experimental files while it runs:
`experiments/03_cross_segment_relation_pilot/regression_test_fuzzy_matcher_against_real_segments.py:190`.
Nothing in `src/` refers to `experimental/`.

In PR #565 these links collided with an experimental update in a merge
conflict. Part of the error seen there was misleading and cleared after
a sync. The underlying gap is real, though. The owner reports that
Google's build system forbids such dependencies, while neither our
agents nor our CI check for them.

Experimental code is also tested, but nothing runs those tests. Main
has 36 test files across four experimental projects (20 named
`test_*.py`, 16 named `*_test.py`), and `scripts/test:8` discovers only
`*_test.py` under `tests/`. Kenny Moorman pointed out the tension: this
code should be tested, but trial code that may be deleted should not
have to meet the full suite's standard.

## Prior Art Check

### Duplication search
- In-repo: no rule, guard or runner for this exists. Related precedents:
  - `scripts/smoke` calls `tests/smoke/run.py`, which runs each check in
    a fresh interpreter (`run.py:3`), on a schedule or on demand
    (`.github/workflows/smoke.yml:3-6`).
  - Tests for durable experiments already live beside their code, and
    main reaches them through bridge modules such as
    `tests/experiment_gather_reproducibility_test.py`.
- Sibling repos: none identified.
- External libraries:
  - Bazel `visibility` is the model for the rule. We are not adopting
    Bazel.
  - import-linter forbidden contracts and Ruff's `flake8-tidy-imports`
    banned-api setting check only `import` statements. They would miss
    three of the five current links, which are a `sys.path` insert and
    file reads. At most they could complement the guard.
- Recommendation: Proceed.

### Demand search
- No work item, proposal or backlog entry requests this. The request
  comes from the owner, following the PR #565 discussion.
- `WI-NLP-TEST-ISOLATION` (proposed) separates NLP smoke tests from unit
  discovery. That is a neighbouring precedent, not a duplicate.

## Design Decisions

### Decision 1: Which way dependencies may point

Options considered:
- One way: `experimental/` may import `lcats`, and nothing may depend on
  `experimental/`.
- Isolation in both directions. Ruled out: experimental code needs the
  package, for example
  `experimental/backmatter/tests/mass_quantities/terminal_editorial_test.py:5`.
- Keep dependencies, with documented exceptions. Ruled out: this is the
  current state, and agents keep adding links.

**Chosen: one way.** `src/`, `tests/`, `tools/`, `scripts/` and
`experiments/` must not import from `lcats/experimental/`, add it to
`sys.path`, or read files under it while running. A path written down
only to record where data came from is allowed, for example
`experiments/08_visualize_dogfood/figures/worldcon_sf_overlap/worldcon_sf_overlap_manifest.json`.
Code or data that main needs must first move into `src/lcats/`, into
`experiments/NN_name/` (reached through a bridge), or into fixtures under
`lcats/tests/`.

### Decision 2: What standard experimental tests must meet

Options considered:
- The same standard as main: CI-gated, linted, formatted, using the
  `unittest` naming. Ruled out: trial code would pay production costs.
- No standard. Tests would stop working without anyone noticing.
- A lighter tier.

**Chosen: a lighter tier.**
- An experimental project is not required to have tests.
- If a project declares tests, the experimental runner must be able to
  run them, and they must pass in any PR that changes that project.
- A broken experimental test never blocks a PR that does not touch
  experimental code. The project's owner fixes it or deletes the project.
- No lint, format or naming requirements apply.
- Slow or corpus-dependent tests stay behind environment variables, as
  `corpus_audit_test.py:13` and `exhaustive_boundary_test.py:11` already
  do.
- Experimental tests must use the standard library's `unittest`
  (`STYLE.md:225`), so the runner needs no new dependency.

### Decision 3: How experimental tests run

Options considered:
- A flag on `scripts/test`. Rejected: the main check and the
  experimental check would share one command, which is easy for CI or an
  agent to misuse.
- One discovery over all of `experimental/` in a single process. Ruled
  out:
  - Six test file names repeat, for example `test_conservative_parser.py`
    appears five times.
  - The tests import sibling modules by bare name, for example
    `improved_mass_parser/TwoStageParser2/test_conservative_parser.py:5`.
  - In one process, the first module loaded under a name shadows the
    rest, and `unittest` refuses test modules that share a name.
- pytest with per-file imports. Ruled out by `STYLE.md:225`
  ("unittest ONLY").
- A separate runner, modelled on `scripts/smoke`.

**Chosen: `scripts/test_experimental`.**
- It runs each declared project in a fresh Python process.
- The working directory is the project's own folder, and the command is
  the one the project declares.
- A guessing rule ("run any folder that holds tests") cannot fit the
  current layouts. `upgrade_to_lcats_standards/v1` needs
  `discover -s tests -t .` (`v1/README_TESTS.md:16`). So each project
  declares its command in a small file. A project with no declaration is
  not run.
- A separate GitHub Actions workflow runs the runner on pull requests
  that touch `lcats/experimental/**`, and on demand. It is advisory and
  stays separate from `tests.yml`.
- The name puts the verb first, like `scripts/test`, so the two sort
  together. Alternatives the owner considered (2026-12-17):
  - `scripts/experimental` is unclear between `lcats/experimental/` and
    the repository-root `experiments/` (`STYLE.md:77-78`), and does not
    say it runs tests.
  - `scripts/experimental_test` reads as "a test that is experimental".
  - A positional `scripts/test experimental` is ruled out:
    `scripts/test:9-11` already treats a directory argument as the place
    to search, which would run the one-process discovery ruled out above.
  - `scripts/smoke` keeps its name.

### Decision 4: How the boundary is enforced

Options considered:
- Rule text only. Rejected: agents created the current links despite the
  existing policy.
- Import-only linters. Ruled out as the only check (see Prior Art Check).
- A guard test that reads code structure.

**Chosen: a guard test in `lcats/tests/`.**
- It checks `src/`, `tests/`, `tools/`, `scripts/` and `experiments/`.
- It flags imports of `experimental`, string constants equal to
  `"experimental"` or containing `experimental/`, and `sys.path` changes
  that use them.
- It starts with an allowlist of exactly the six current links. The list
  only shrinks: the guard also fails when a listed file no longer needs
  its exemption.
- The rule is written in four places:
  - `STYLE.md` §2, plus a pointer in §8;
  - `lcats/experimental/README.md`;
  - `lcats/tests/AGENTS.md`;
  - `lcats/AGENTS.md`, unless it defers to the tests file.

## Non-Goals

- Does not move or change any existing test or experimental code. The
  work items under the governing workstream do that.
- Does not raise experimental code to the main lint, format or coverage
  standard.
- Does not require every experimental project to have tests or to
  declare them.
- Does not change `scripts/test`, `tests.yml` or the main discovery
  pattern.
- Does not decide where the science-fiction trial or `model_comparison`
  graduates to. Each migration work item decides that.
- Does not adopt Bazel or pytest.

## Implementation Plan

A workstream, `WS-EXPERIMENTAL-CODE-BOUNDARY`, governs the work, in this
order:

1. Rule text and the guard test, with the shrink-only allowlist. This
   item can start now.
2. `scripts/test_experimental`, the declaration format, and the advisory
   workflow.
3. Declarations for the existing experimental projects. These are Kenny
   Moorman's projects, so this item needs his agreement and may be his PR.
4. Moving `text_segmenter_test` and `rendering_test` onto fixtures under
   `lcats/tests/`.
5. Moving `model_comparison_harness_test`, and the read in
   `experiments/03`.
6. Graduating `science_fiction_analysis_trial` (`run_trial`,
   `run_worldcon_spike`) and emptying the allowlist. This waits until
   WI-SF-0131 lands and PR #555 is resolved. WI-SF-0137, which 0131
   depends on, merged in PR #568.

## Cross-References

- `lcats/STYLE.md` §2 Repository Structure and §8 Testing
- `lcats/experimental/README.md`
- `lcats/scripts/smoke` and `lcats/tests/smoke/run.py` (runner precedent)
- `.github/workflows/smoke.yml` (separate-workflow precedent)
- PR #565 (the trigger) and PR #555 (open; must not be touched)

## Open Questions

1. **Fixture copies.** May main test fixtures be copies of recorded
   experimental outputs? `STYLE.md` §2 says not to duplicate outputs.
   Item 4 needs this answer.
2. **Declaration format.** Item 2 settles the file name and schema. One
   example is `experimental_tests.json`, holding a command and optional
   environment gates.
3. **Destinations.** Does `model_comparison` graduate to `experiments/`
   or keep its tests beside its code? Does the science-fiction trial go
   to `experiments/` or into `src/lcats/`?
4. **Import shadowing, unverified.** `experimental/backmatter/` ships a
   copy at `backmatter/lcats/gatherers/mass_quantities/parser.py`, but
   its test imports `lcats.gatherers.mass_quantities.parser`. Under PEP
   420, the installed regular package may take precedence over that copy.
   Raise this with Kenny before item 3.
