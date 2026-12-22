---
id: PROP-EXPERIMENT-AND-NOTEBOOK-LIFECYCLE
type: design_proposal
title: "Freeze finished experiments and give notebooks a home by purpose"
status: adopted
created_on: 2026-12-18
updated_on: 2026-12-22
implementation_status: partial
implemented_by: []
supersedes: []
superseded_by: null
related_design:
  - "lcats/STYLE.md"
  - "experiments/README.md"
  - "experiments/10_gettenberg_qualification/README.md"
  - "lcats/project/design/backlog.md"
  - "lcats/project/design/proposals/proposed/experimental-code-boundary/00_proposal.md"
---

## Summary

An experiment is active until its final data is generated, then frozen at
the commit that produced that data. A frozen experiment is not expected to
run against later code. Notebooks move out of `lcats/notebooks/` into the
package, `lcats/examples/`, an experiment, or `lcats/experimental/`,
depending on what each one is for. Logic that experiments share, or that
could silently change their results, belongs in the tested library by default.

## Background / Motivation

`lcats/STYLE.md:78` calls `experiments/NN_name/` "Durable experiments", and
`:93-95` says historical runners "may require an old revision/environment".
Neither says when an experiment stops being maintained, which commit it
belongs to, or how that commit is kept.

PR #555 exposed the gap. It removes 35 public names from
`lcats/src/lcats/gatherers/parser.py`. A static check of experiment 10 on
`main` at `c869feac` found that:

- Many of its historical runners already cannot run on `main`. Eleven import
  modules that exist only on PR #524's unmerged branch.
- Only `qualify_narrow_corpus.py:164` is newly broken by PR #555.
- Four commits its runners pin are not in `main`'s history: `335855c0`,
  `6a873b61`, `1488c69a` and `b1254805`. All four are ancestors of PR #524's
  head, so they depend on that branch surviving.

Squash merging makes this likely to recur. Of the last 60 first-parent
commits on `main`, 57 have one parent. Data generated on a branch that is
then squashed records a commit that `main` does not contain.

`lcats/notebooks/` mixes user tasks, examples, analysis, learning exercises
and one notebook titled "OBSOLETE". Package tests already run notebooks 01,
02 and 15 (`lcats/tests/gettenberg_tests/research_clients_test.py:47-84`).
Nothing marks those three as different from the rest.

This proposal complements `PROP-EXPERIMENTAL-CODE-BOUNDARY` (PR #569), which
governs `lcats/experimental/` and leaves notebooks and `lcats/KMo/` out of
scope.

## Prior Art Check

### Duplication search
- In-repo: no experiment lifecycle or notebook placement rule exists.
  Related: `STYLE.md` §2, `experiments/README.md`, and PR #569.
- Sibling repos: none identified.
- External libraries: none adopted. Papermill runs parameterized notebooks
  and could be used by an experiment later.
- Recommendation: Proceed.

### Demand search
- Work items: none found.
- Proposals: none for this topic. `PROP-EXPERIMENTAL-CODE-BOUNDARY`
  (PR #569) is adjacent, not a duplicate.
- Backlog: found "Whether notebooks/ and experiments/ should be librarized",
  which asks for a proposal. This one answers it. Also related: the entry
  noting that `scripts/format` and `scripts/lint` skip `experiments/`.
- Recommendation: close the first entry. Done when this proposal was adopted.

## Design Decisions

### Decision 1: How long an experiment must keep running

Options considered:
- Keep every experiment running at head. Ruled out: experiment 10's runners
  deliberately refuse to run outside their recorded source tree
  (`audit_cleanup_causality.py:75-123`), and the cost grows with every
  experiment.
- Let an experiment opt in to permanent maintenance. Rejected: package CI
  would depend on experiments indefinitely.
- Copy the library code into each experiment. Ruled out by `STYLE.md:95`.
- Active, then frozen.

**Chosen: active, then frozen.**

| | Active | Frozen |
|---|---|---|
| Runner | Expected to work at head | Runs at its recorded commit |
| When `main` breaks it | Fix it, or agree to freeze it | Nothing to do |
| Results | May be regenerated | Never changed |
| Its own tests | Run by hand, before final data | Not maintained |

- Rerunning a frozen experiment on newer code is a new numbered experiment
  that cites the old one.
- A bug found in a frozen runner is noted in its README. The runner and its
  results are not edited.
- Logic that other code relies on lives in `lcats/src/lcats/` or
  `lcats/tools/`, not in the experiment (Decision 5).

### Decision 2: Which commit an experiment is frozen at

Options considered:
- Any commit, always tagged. Rejected: every experiment would need a tag.
- A commit on `main`, with tags as the exception.

**Chosen: a commit on `main`.**

1. Merge the runner to `main` while the experiment is active.
2. From a clean checkout of a `main` commit, pass the dry run and any tests
   beside the runner (Decision 5), then generate the final data.
3. In a second PR, add the results and the record from Decision 4, and mark
   the experiment frozen.

A final run that has to happen on a branch, such as one comparing unmerged
code, gets an archive tag (Decision 3) before that branch is merged or
deleted.

This costs one extra PR per experiment.

### Decision 3: How off-`main` commits are preserved

Options considered:
- Rely on branches or pull request refs. Rejected: this is how experiment 10
  became fragile.
- Merge the old branch into `main` with no content. Rejected: it leaves a
  misleading history.
- Annotated `archive/` tags, protected by a GitHub ruleset against deletion
  and moves.

**Chosen: protected annotated tags**, named
`archive/<experiment>/<role>-<short-sha>`. Scripts keep their full commit
hashes; the tag only keeps the commit reachable.

**Tags must not be created until the version configuration is changed.**
`setuptools_scm` builds the package version from git tags
(`lcats/pyproject.toml:87-93`). Tested in scratch clones on 2026-12-18 with
setuptools_scm 10.2.1:

| Case | Result |
|---|---|
| Archive tag on a commit outside `main`'s history | Version unchanged |
| Archive tag containing a digit, on a commit in `main`'s history | **Version lookup fails** with `ValueError` |
| The same tag, with git tag matching limited to `v[0-9]*` | Works |

The second case would arise if PR #524 were tagged and later merged with a
merge commit. Limiting the match to release tags removes the risk.

### Decision 4: What each experiment records

Options considered:
- README prose only. Rejected: it cannot be checked.
- A small structured record.

**Chosen: one `experiment.json` per experiment**, holding data only:

- state: `active` or `frozen`;
- the commit or commits that produced the final data, each marked `recorded`,
  `estimated` or `unknown`;
- the archive tag, if any;
- the environment used;
- the command to rerun it, and where its results are;
- the dry-run command and whether it passed at that commit, or `none` for
  older experiments that have no dry run.

A package test checks that each record is valid and that every `recorded`
commit of a frozen experiment is reachable from `main` or an archive tag.
`tests.yml` already checks out full history (`fetch-depth: 0`). In a shallow
clone the reachability part is skipped with a message. The test never runs an
experiment.

Older experiments are filled in from git history. An estimated commit is
labelled as one; it is never presented as recorded.

### Decision 5: Where experiment logic lives and how it is tested

What was found on `main` at `d3ed1640` (2026-12-22):

- The experiments hold about 370 test methods. Package CI loads 112 of them,
  from experiments 05 and 11, through bridge modules such as
  `lcats/tests/experiment_gather_reproducibility_test.py`. Separate package
  tests run scripts from 04, 05 and 10.
- Two test files fail when run by hand: `measure_model_tiering_test.py` (03)
  and `test_terminal_notice_candidate.py` (10).
- Twelve helper functions have near-identical copies in more than one
  experiment. `_resolve_beneath` is in 06, 07 and 09.
- `lcats/src/lcats/utils/run_log.py` generalizes code from experiment 05 and
  has its own package tests, so moving logic into the library already works.

Options considered:
- Package CI loads the tests of active experiments. Rejected: the package
  would depend on experiments, and each loader has to be removed at freeze.
- All logic and tests go in the library. Rejected: `STYLE.md:92-93` says
  experiment-specific measurement code "need not become a distributed API",
  and the runner itself would go unchecked.
- A separate CI job for experiment tests. Rejected: it is another system to
  maintain, for code that will be frozen.
- A shared `experiments/common/` folder. Rejected: it would be a second
  library, outside the package and its CI.
- Library first, plus a dry run of the runner.

**Chosen: library first, plus a dry run.**

- **Shared logic.** Code used by the product or by a second experiment goes in
  `lcats/src/lcats/` with normal tests. Maintenance commands go in
  `lcats/tools/`.
- **Logic that could silently change results.** It must be tested. By default
  it goes in the library with a normal test. If it is too specific to one
  experiment to belong in the package, it stays in the experiment with a test
  beside it, and that test is run before the final data is generated.
- **Everything else** may stay in the experiment without a unit test.
  Examples are option parsing and progress output, where a mistake is obvious
  or does not affect the results.
- **Dry run.** Each new runner has a small offline dry run. It must pass at
  the commit that generates the final data.
- **Dependencies.** `lcats/src/` does not depend on experiments, in code or in
  data. Package CI never loads or runs experiment code, active or frozen.
  `lcats/tests/` and `lcats/tools/` may read a frozen experiment's committed
  data, and any experiment's `experiment.json`.

An example of the second rule is a bug in experiment 03's
`check_segmentation_reliability.py`, recorded as P0 in the backlog. Every
story's cached result had the same file name, so later stories silently reused
the first one's result. A one-story dry run would have passed. A test with two
stories would have caught it.

The cost is that a package change can break an active runner without CI
noticing. The dry run finds that before any final data is generated.

Freezing limits the cost of putting more code in the library. The library may
later change or drop those functions, because a frozen experiment uses its
recorded commit.

**Existing code moves only as needed.** Finished experiments are not
refactored; a copied helper moves when a new experiment needs it. An existing
bridge stays until the logic it covers has moved or its experiment is frozen.

- **05:** the reusable parts of `run_prefilter.py` go to the library.
  `archive_checkpoints.py` probably belongs in `lcats/tools/`. This also fixes
  `lcats/src/lcats/visualize/sources.py:28-33`, which defaults to result files
  in this experiment that an installed copy does not have.
  Two tools in `lcats/tools/` already read its committed results. They may
  keep doing so until it is frozen.
  `lcats/tests/dev_tests/check_genre_story_binding_test.py` also loads
  `archive_checkpoints.py` and reads its baseline. It changes when that script
  moves.
- **11:** its comparison functions go to the library, because
  `WI-PROMOTE-0136` plans to rerun it. Its bridge stays until then.
- **03:** `lcats/tests/analysis_tests/text_segmenter_test.py:1104-1110` reads
  a fixture file from this active experiment. A package test needs a stable
  copy, so the fixture moves to `lcats/tests/`, or is copied there if the
  experiment still uses it.
- **04 and 10:** their package tests are moved or retired. The local endpoint
  logic that 04 shares with 05 is a candidate for the library.

**This changes one path in `PROP-EXPERIMENTAL-CODE-BOUNDARY`.** Its Decision 1
lets code that `main` needs move into `experiments/`, "reached through a
bridge". Under this decision that code goes to the library instead, or its
tests stay with the experiment and out of package CI. That proposal needs a
matching amendment, including for where the science-fiction trial goes.

### Decision 6: Where notebooks live

Options considered:
- Keep `lcats/notebooks/` and label each notebook. Rejected: nothing would
  keep the kinds apart.
- `lcats/src/notebooks/`. Ruled out: `src/` is the import root
  (`pyproject.toml:51-55`), so only `lcats/` belongs directly under it.
- Put examples in `lcats/docs/`. Rejected: docs hold no code files today, and
  the owner wants to keep it that way unless there is a strong case.
- Place each notebook by purpose.

**Chosen: by purpose.**

| Kind | Home | Must keep working |
|---|---|---|
| Does a task for a user | `lcats/src/lcats/notebooks/` | Yes, from an installed copy |
| Pure example | `lcats/examples/` | Yes, from a checkout |
| Part of an experiment | `experiments/NN_name/notebooks/` | Until frozen |
| Exploratory or personal | `lcats/experimental/notebooks/` | No |

In a checkout, people open and run package notebooks in place, in VS Code or
another editor, as they do now. This change does not affect that.

A package notebook must also run from an installed copy, take its inputs
explicitly, and keep its logic in importable modules. It ships through
`package-data`, as the JSON tables do now (`pyproject.toml:57-62`).

Proposed starting placement. Notebooks 01, 02, 13 and 15 were opened; the
others are classified by title and imports, so each is confirmed when moved.

| Notebook | Proposed home |
|---|---|
| 01, 02 | `lcats/examples/` |
| 15 and its `.py` companion | Package, once it takes its folders as inputs. It finds them through the repository layout today. |
| 03, 04, 05 (C# and Python), 06, 07, 08, 09, 12, 13 | `lcats/experimental/notebooks/` |
| 11 (titled "OBSOLETE") | Delete; git history keeps it |

None of the exploratory notebooks becomes a numbered experiment unless it
produced results someone wants to preserve.

Output stripping must cover the new folders **before** anything moves. The
pre-commit hook and the CI check name only `lcats/notebooks/`
(`.pre-commit-config.yaml:68-71`, `.github/workflows/lint.yml:43-45`), and
saved outputs have leaked secrets here before
(`lcats/docs/how-to/secrets-hygiene.md:13,32`).

### Decision 7: How existing experiments are classified

Confirmed by the owner on 2026-12-22 from the planned work below. The owner
reports that Kenny Moorman has reviewed this proposal. An active experiment whose planned work is
dropped can be frozen as it is.

| Experiment | State | Note |
|---|---|---|
| 01, 02, 06, 07 | Frozen | |
| 03 | Active | `WI-EVENT-0030` and its staged plan (`WI-EVENT-0078` to `0081`) are still proposed |
| 04 | Frozen | `WI-ASSESS-0051` records the sample as delivered and the full run as retired |
| 05 | Active until its reusable part graduates | Two tools and the package read its results |
| 08 | Active | `WI-VISUALIZE-0093` and `0094` plan new figures and results there |
| 09 | Active | PR #550 is open and adds results; its audit is pending |
| 10 | Frozen | Needs archive tags. `qualification_helpers_test.py`, which runs its scripts at head, is moved or retired. |
| 11 | Active | `WI-PROMOTE-0136` plans a runner change and another run |

`qualify_narrow_corpus.py` is frozen at the last `main` commit before PR #555
merges. That commit is already on `main`, so **this proposal does not hold up
PR #555**. A qualification of the new parser would be a new experiment.

### Decision 8: Where `lcats/KMo/` goes

**Done in PR #577 (`62c9b87f`).** The line numbers below are from before the
move.

Options considered:
- Leave it and add a README. Rejected: it stays outside every rule here.
- Move the folder whole. Rejected: its four files address different things.
- Keep `genre.py` in package CI as an example in `lcats/examples/`. The owner
  preferred to keep the four files together under `lcats/experimental/`.
- One folder per file under `lcats/experimental/users/KMo/`. Rejected:
  `users/` is for personal work, and `analyze.py` builds on shared work.
- One folder per file under `lcats/experimental/`.

**Chosen by the owner: one folder per file under `lcats/experimental/`**, each
with a README. The owner reports that this is Kenny Moorman's preference.
Kenny confirmed the folder names below, as the owner reported on 2026-12-22.

| File | Folder | Done during the move |
|---|---|---|
| `analyze.py` | `story_analysis/` | Replaced line 55, which printed the OpenAI API key; fixed paths |
| `scenes.py` | `scene_extraction/` | Replaced line 64, which printed the key; fixed paths; documented that it makes a paid call on every run (line 69) |
| `testGraph.py` | `extraction_plots/` | Documented the `stories.csv` it needs |
| `genre.py` | `genre_counts/` | Moved its two tests with it |

- `analyze.py` and `scenes.py` found data relative to the folder they were run
  from. They now find it from their own location.
- Package tests ran `genre.py`
  (`lcats/tests/gettenberg_tests/research_clients_test.py:107,128`). Those
  tests left `lcats/tests/` in the same change, because
  `PROP-EXPERIMENTAL-CODE-BOUNDARY` does not let package tests use
  `lcats/experimental/`. They no longer run in package CI.
- `.pre-commit-config.yaml:29` and current documentation were updated.
  Historical records were not.

## Non-Goals

- Does not change the `lcats/experimental/` rules in PR #569, apart from the
  one path named in Decision 5.
- Does not decide whether PR #524 or PR #555 merges.
- Does not repair experiment 10's historical runners or edit past results.
- Does not extend lint or format checks to `experiments/`.
- Does not promise that a frozen experiment reproduces identical results.
  Remote models and network sources can change.

## Implementation Plan

Several PRs, governed by a workstream:

1. Limit version tag matching to release tags, with a test.
2. Create and protect the experiment 10 archive tags. **PR #524 must not be
   closed, nor its branch deleted, before this.** The owner sets up the
   ruleset.
3. Write the rules into `STYLE.md` §2 and `experiments/README.md`.
4. Define `experiment.json`, add its check, and fill in existing experiments.
5. Freeze the finished experiments, and remove the package tests that load or
   run them.
6. Widen output stripping, then move the notebooks and update references.
7. Move `lcats/KMo/` (Decision 8). Done in PR #577.
8. Move the reusable parts of experiments 05 and 11 into the library, then
   remove their bridges and update the other package test that uses 05. Give the package its own copy of the experiment 03
   fixture.
9. Amend `PROP-EXPERIMENTAL-CODE-BOUNDARY` to match Decision 5. This should
   happen before its work items move any code into `experiments/`.

Items 1 and 3 can start independently. Item 2 needs item 1.

## Cross-References

- `PROP-EXPERIMENTAL-CODE-BOUNDARY` (PR #569, merged; status `proposed`)
- PR #555 (parser change) and PR #524 (holds experiment 10's commits)
- `lcats/project/design/backlog.md`, "Whether notebooks/ and experiments/
  should be librarized"

## Open Questions

Still open when the owner adopted this proposal on 2026-12-22.

1. How does someone who installed `lcats` with pip, without a checkout, find
   and open a package notebook? It sits in the environment's `site-packages`
   folder, where it is hard to find and edits are lost on upgrade. A command
   that copies it to the working folder is one option. This does not affect
   people working in a checkout, and can wait until there are such users.
2. Can an experiment 10 runner be rerun at its recorded commit and match its
   archived results? This is untested. Its scripts were relocated after they
   were run, so a rerun has to combine the old source with the current
   experiment folder.
3. Does `qualify_narrow_corpus.py` still pass on `main` before PR #555? This
   is also untested, and needs the catalog and text caches.
4. What happens to files in experiments 03 and 08 that use
   `lcats/experimental/`? A frozen runner is not edited, but
   `PROP-EXPERIMENTAL-CODE-BOUNDARY` wants those links gone. Either they are
   removed before 03 and 08 are frozen, or that proposal exempts frozen
   experiments. `WS-EXPERIMENTAL-CODE-BOUNDARY` lists this as the owner's
   decision. Both are active, so nothing is blocked yet.
