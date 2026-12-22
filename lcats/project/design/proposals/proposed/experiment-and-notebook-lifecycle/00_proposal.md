---
id: PROP-EXPERIMENT-AND-NOTEBOOK-LIFECYCLE
type: design_proposal
title: "Freeze finished experiments and give notebooks a home by purpose"
status: proposed
created_on: 2026-12-18
updated_on: 2026-12-22
implementation_status: not_started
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
depending on what each one is for.

## Background / Motivation

`lcats/STYLE.md:78` calls `experiments/NN_name/` "Durable experiments", and
`:93-95` says historical runners "may require an old revision/environment".
Neither says when an experiment stops being maintained, which commit it
belongs to, or how that commit is kept.

PR #555 exposed the gap. It removes 35 public names from
`lcats/src/lcats/gatherers/parser.py`. A static check of experiment 10 on
`main` at `c869feac` found that:

- Most of its historical runners already cannot run on `main`. Ten import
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
02 and 15 (`lcats/tests/gettenberg_tests/research_clients_test.py:50-87`).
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
- Recommendation: close the first entry when this proposal is adopted.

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
| Tests | May run in package CI | Not run in package CI |

- Rerunning a frozen experiment on newer code is a new numbered experiment
  that cites the old one.
- A bug found in a frozen runner is noted in its README. The runner and its
  results are not edited.
- If other code still relies on an experiment after it is finished, that part
  graduates into `lcats/src/lcats/` or `lcats/tools/`.

### Decision 2: Which commit an experiment is frozen at

Options considered:
- Any commit, always tagged. Rejected: every experiment would need a tag.
- A commit on `main`, with tags as the exception.

**Chosen: a commit on `main`.**

1. Merge the runner to `main` while the experiment is active.
2. Generate the final data from a clean checkout of a `main` commit.
3. In a second PR, add the results and the record from Decision 4, mark the
   experiment frozen, and remove its tests from package CI.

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
- the command to rerun it, and where its results are.

A package test checks that each record is valid and that every `recorded`
commit of a frozen experiment is reachable from `main` or an archive tag.
`tests.yml` already checks out full history (`fetch-depth: 0`). In a shallow
clone the reachability part is skipped with a message. The test never runs an
experiment.

Older experiments are filled in from git history. An estimated commit is
labelled as one; it is never presented as recorded.

### Decision 5: What the package may take from experiments

**Chosen:**
- `lcats/src/` does not depend on experiments, in code or in data.
- `lcats/tests/` may load code from active experiments only.
- `lcats/tests/` and `lcats/tools/` may read a frozen experiment's committed
  data, because it does not change.

One exception exists today. `lcats/src/lcats/visualize/sources.py:28-33`
defaults to result files in `experiments/05_metadata_genre_prefilter/`, so
an installed copy has defaults that do not exist. It is fixed when
experiment 05 graduates.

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

A package notebook must run from an installed copy, take its inputs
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

Proposed, for the owner and Kenny Moorman to confirm:

| Experiment | State | Note |
|---|---|---|
| 01, 02, 06, 07, 08, 09 | Frozen | |
| 10 | Frozen | Needs archive tags. `qualification_helpers_test.py`, which runs its scripts at head, leaves package CI. |
| 05 | Active until its reusable part graduates | Two tools and the package read its results |
| 03, 04, 11 | Open | See Open Questions |

`qualify_narrow_corpus.py` is frozen at the last `main` commit before PR #555
merges. That commit is already on `main`, so **this proposal does not hold up
PR #555**. A qualification of the new parser would be a new experiment.

## Non-Goals

- Does not change `lcats/experimental/` rules; PR #569 governs those.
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
5. Freeze the finished experiments and take their tests out of package CI.
6. Widen output stripping, then move the notebooks and update references.
7. Graduate the reusable part of experiment 05.

Items 1 and 3 can start independently. Item 2 needs item 1.

## Cross-References

- `PROP-EXPERIMENTAL-CODE-BOUNDARY` (PR #569, merged; status `proposed`)
- PR #555 (parser change) and PR #524 (holds experiment 10's commits)
- `lcats/project/design/backlog.md`, "Whether notebooks/ and experiments/
  should be librarized"

## Open Questions

1. Are experiments 03, 04 and 11 finished?
2. Where does `lcats/KMo/` go? `lcats/experimental/` is suggested, if Kenny
   Moorman agrees. `KMo/analyze.py` has the same title as notebook 07.
3. How does a user of an installed copy find and open a package notebook? A
   command that copies it to the working folder is one option.
4. Can an experiment 10 runner be rerun at its recorded commit and match its
   archived results? This is untested. Its scripts were relocated after they
   were run, so a rerun has to combine the old source with the current
   experiment folder.
5. Does `qualify_narrow_corpus.py` still pass on `main` before PR #555? This
   is also untested, and needs the catalog and text caches.
