---
id: PROP-EXPERIMENTAL-CODE-BOUNDARY
type: design_proposal
title: "One-way boundary and a separate test tier for lcats/experimental/"
status: proposed
created_on: 2026-12-16
updated_on: 2026-12-18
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
`src/`, `tests/`, `tools/`, `scripts/` and the repository-root
`experiments/` may not depend on `lcats/experimental/`. These are the
folders the guard checks. The one exception is the experimental test runner,
which may read each project's test declaration in order to run it.
Experimental code keeps its own tests at a lighter
standard. A separate `scripts/test_experimental` command runs those tests, one
project at a time, outside the main test suite. A guard test in
`lcats/tests/` enforces the boundary.

## Background / Motivation

`lcats/STYLE.md:77` says only that `lcats/experimental/` holds prototypes
that "May be removed or graduate". It sets no rule on which code may
depend on them. `STYLE.md:100` asks contributors to "Format/lint/test
changed experiment code explicitly" but gives no command for doing so.

Agents wrote main tests that reach into `experimental/`. On
`origin/main` at `6de929c9` (rechecked at `c869feac` on 2026-12-17; the
links are unchanged), five modules under `lcats/tests/` do this:

- `tests/analysis_tests/science_fiction/worldcon_spike_test.py:14`
  imports `run_worldcon_spike`. At lines 1466-1469 it also reads
  `manifests/contract_canary_manifest.json`, through a path relative to
  the current directory.
- `tests/analysis_tests/science_fiction/experiment_runner_test.py:10`
  imports `run_trial`.
- `tests/analysis_tests/science_fiction/rendering_test.py:280` reads a
  recorded result. The path is relative to the current directory, so the
  test passes only when run from `lcats/`.
- `tests/analysis_tests/model_comparison_harness_test.py:13` adds
  `experimental/model_comparison` to `sys.path`.
- `tests/analysis_tests/text_segmenter_test.py:915` reads three
  `scenes.json` files.

Two durable experiments also read experimental files while they run:

- `experiments/03_cross_segment_relation_pilot/regression_test_fuzzy_matcher_against_real_segments.py:190-191`
  reads the annotation trial's `scenes.json` files, and skips them if
  they are missing.
- `experiments/08_visualize_dogfood/generators/make_worldcon_sf_overlap.py:30-35`
  defaults its science-fiction data folder to a results folder under
  `science_fiction_analysis_trial/`, which `LCATS_SF_ROOT` can override.
  It reads the `science-fiction.json` files there at lines 178-180.

That makes seven runtime links in all. Experiment 08's figure manifest
also names experimental paths, but only as a record of where the data
came from, so it is not a link. Nothing in `src/` refers to
`experimental/`.

In PR #565 these links collided with an experimental update in a merge
conflict. Part of the error seen there was misleading and cleared after
a sync. The underlying gap is real, though. The owner reports that
Google's build system forbids such dependencies, while neither our
agents nor our CI check for them.

Experimental code is also tested, but nothing runs those tests. Main
has 35 test files across four experimental projects (20 named
`test_*.py` and 16 named `*_test.py`; one,
`upgrade_to_lcats_standards/v1/tests/mass_quantities/test_source_style_test.py`,
matches both), and `scripts/test:8` discovers only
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
    banned-api setting check only `import` statements. Only two of the
    seven current links are imports. The rest are a `sys.path` insert
    and four file reads, so these tools would miss them. At most they
    could complement the guard.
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
  package. For example,
  `experimental/improved_mass_parser/FrontMatterParser/gatherer.py:8-10`
  imports `downloaders`, `mass_quantities.storymap` and `parser` from
  `lcats.gatherers`, all of which exist in `src/lcats/`.
- Keep dependencies, with documented exceptions. Ruled out: this is the
  current state, and agents keep adding links.

**Chosen: one way.** `src/`, `tests/`, `tools/`, `scripts/` and
`experiments/` must not import from `lcats/experimental/`, add it to
`sys.path`, or read files under it while running.

Two kinds of reference are not dependencies and stay allowed:

- **Citations.** A path written in a docstring, a comment, or a data
  file only to record where something came from. Examples:
  - `experiments/08_visualize_dogfood/figures/worldcon_sf_overlap/worldcon_sf_overlap_manifest.json`
  - the docstring at `experiments/03_cross_segment_relation_pilot/run_pilot_test.py:326-332`
  - the comment at `experiments/03_cross_segment_relation_pilot/run_pilot.py:233`
- **Test orchestration.** `scripts/test_experimental` and the module that
  implements it must read each project's declaration under
  `experimental/`, and start that project's tests in a separate process.
  This exception is narrow:
  - It never imports experimental code into its own process.
  - It never reads anything except the declarations.
  - It covers only the runner and its implementation module.
  - It is permanent, and kept apart from the allowlist of links still
    to be removed (Decision 4).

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
  This is a review norm, not a merge gate: the workflow in Decision 3 is
  advisory, so reviewers check its result on such PRs.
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
- A project is the folder that holds a declaration, and the runner
  starts the project's command from that folder. A top-level folder such
  as `improved_mass_parser/` is not one project: it holds five copies of
  `test_conservative_parser.py` in sibling folders, and
  `upgrade_to_lcats_standards/` holds `v1`, `v3` and `v4`. Running either
  as one command would bring back the name clash ruled out above. So
  each such sibling folder is its own project with its own declaration.
  Item 2 may instead let one declaration list several commands, each
  with its own folder; Open Question 2 covers that choice.
- A declared project fails if its command exits non-zero or runs zero
  tests. Exit status alone is not enough:
  `python -m unittest discover -s tests -p '*_test.py'` run from
  `experimental/backmatter/` prints "Ran 0 tests ... OK" (checked on
  2026-12-17). The test file is in `tests/mass_quantities/`, and neither
  that folder nor `tests/` has an `__init__.py`, so discovery does not
  reach it. That would hide the
  import failure in Open Question 4. `scripts/smoke` likewise requires a
  receipt as well as a zero exit (`tests/smoke/run.py:3-4`).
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
- It parses `.py` files only. The top-level `lcats/scripts/*` commands,
  such as `scripts/test` and `scripts/smoke`, are bash, so the guard
  adds a plain-text check for them: a shell script in `scripts/` fails
  if it names `experimental` as a whole path segment. None does today
  (checked on 2026-12-17). The
  orchestration exception covers `scripts/test_experimental` under this
  check, in whichever language it is written.
- It flags runtime uses only:
  - `import experimental...` and `from experimental... import ...`;
  - imports by name at run time, such as
    `importlib.import_module("experimental.x")` or `__import__`, whose
    argument starts with `experimental.`;
  - `sys.path` changes whose argument refers to `experimental`;
  - string constants with `experimental` as a whole path segment, when
    they are used to build or open a path, or to run or load code. That
    covers `"experimental"`, `"experimental/..."` and
    `"lcats/experimental"` with no trailing slash. "Used" means passed
    to `Path(...)`, `os.path.join` or `open`; passed as a path or
    argument to `subprocess` calls or `os.system`; passed to
    `importlib.util.spec_from_file_location` or `runpy`; joined with
    `/`; or assigned to a name that is later used in any of those ways.
    No code the guard checks runs or loads experimental code through
    these calls today (checked on 2026-12-18). The one `subprocess` use
    of an experimental path is in the allowlisted `experiments/08`
    generator, which passes it to `git log` (lines 62-65).
- It ignores docstrings. Comments never appear in the parsed code. Any
  other string is ignored unless it is used in one of the ways listed
  above. So the citations allowed by Decision 1 pass, and the guard's
  own tests include the `run_pilot_test.py:326-332` docstring as a case
  that must not be flagged.
- It starts with an allowlist of exactly the seven files above. The
  allowlist lists files, not individual uses: an entry exempts every use
  in that file, so `worldcon_spike_test.py` is one entry even though it
  both imports and reads. The list only shrinks: the guard also fails
  when a listed file no longer needs its exemption, so the list ends
  empty.
- The test-orchestration exception from Decision 1 is a second,
  separate list naming only the runner and its implementation module.
  It does not count toward emptying the allowlist. Adding to it needs a
  change to this proposal or to `STYLE.md`, not just an edit to the
  guard.
- It does not scan `.github/workflows/`. Only the advisory workflow from
  Decision 3 will run experimental code there, and the rule text will
  say that a workflow running the main suite must not reach into
  `experimental/`. A later change can add workflow files to the guard.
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
- Does not cover `lcats/KMo/` or `lcats/notebooks/`, which hold live
  code outside the installable package. Neither refers to
  `experimental/` today (checked on 2026-12-17). A later change can add
  them to the guard.

## Implementation Plan

A workstream, `WS-EXPERIMENTAL-CODE-BOUNDARY`, governs the work, in this
order:

1. Rule text and the guard test, with the shrink-only allowlist of
   seven links and the separate orchestration exception. This item can
   start now.
2. `scripts/test_experimental`, the declaration format, and the advisory
   workflow.
3. Declarations for the existing experimental projects. These are Kenny
   Moorman's projects, so this item needs his agreement and may be his PR.
   Four projects cannot import their own code yet (Open Question 4), so
   they stay undeclared until that is fixed.
4. Moving `text_segmenter_test` and `rendering_test` onto fixtures under
   `lcats/tests/`.
5. Moving `model_comparison_harness_test`, and the read in
   `experiments/03`.
6. Graduating `science_fiction_analysis_trial` (`run_trial`,
   `run_worldcon_spike`), pointing the `experiments/08` generator at the
   graduated results, and emptying the allowlist. This waits until
   WI-SF-0131 lands. WI-SF-0137, which 0131 depends on, merged in PR
   #568. It does not wait on PR #555: none of the 821 files that PR
   changes is under `experimental/` or the science-fiction trial
   (checked on 2026-12-17).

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
   environment gates. Item 2 also decides whether one declaration may
   list several commands, each with its own folder, or whether each
   sibling folder needs its own declaration (see Decision 3).
3. **Destinations.** Does `model_comparison` graduate to `experiments/`
   or keep its tests beside its code? Does the science-fiction trial go
   to `experiments/` or into `src/lcats/`?
4. **Four projects' tests cannot import their own code.**
   - `experimental/backmatter/`, `upgrade_to_lcats_standards/v3/` and
     `upgrade_to_lcats_standards/v4/` each ship their own parser at
     `<project>/lcats/gatherers/mass_quantities/parser.py`.
   - Their tests import `lcats.gatherers.mass_quantities.parser`, for
     example `backmatter/tests/mass_quantities/terminal_editorial_test.py:5`
     and `v4/tests/mass_quantities/terminal_four_cases_test.py:5`.
   - None of those `lcats/` folders has an `__init__.py`, so Python's
     import rules (PEP 420) give priority to the installed `lcats`
     package. That package has no `mass_quantities/parser.py`, either at
     this proposal's head or on `main`.
   - Run from the project folder, the import fails with
     `ImportError: cannot import name 'parser'`. Checked for backmatter,
     v3 and v4 on 2026-12-17.
   - `v1` uses a different set-up that is also broken.
     `v1/tests/mass_quantities/_paths.py:4` adds
     `v1/lcats/gatherers/mass_quantities/` to `sys.path`, but `v1/` has
     no `lcats/` folder. So the `_paths.py` pattern is not a working fix
     as it stands.
   - Before item 3 declares any of these four projects, agree with Kenny
     how each test should reach its own copy of the code. Until then,
     leave them undeclared.
