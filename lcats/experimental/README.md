# LCATS experimental work

Use this directory for prototypes and investigations that may be removed or
promoted. Follow [STYLE.md's repository policy](../STYLE.md#2-repository-structure).

Document purpose, environment, command, inputs/outputs and cost/network behavior.
Retained code deserves readable structure, relevant comments and tests. When work
needs durable results, move its runner and results to a numbered repository-root
`experiments/` entry; extract reusable/product behavior into `src/lcats/` with
unit tests. Promotion may involve both destinations. Existing historical layouts
are not a reason to put new executable code into `project/`.

## Where to put work

| Location | Use it for |
|---|---|
| `<project>/` | Shared investigations: work someone else runs, reviews or builds on. |
| [`users/<name>/<project>/`](users/README.md) | Personal work that only its owner is expected to run or maintain. |

Name project folders for what they investigate, such as `model_comparison`.
Move a personal project up to `<project>/` when someone else starts to rely on it.

Package code, package tests and the repository-root `experiments/` must not
import, run or read anything here, including `users/`. Code here may use the
`lcats` package. The rule is
[STYLE.md's experimental code boundary](../STYLE.md#experimental-code-boundary),
and a package test checks it.

## READMEs

Every project folder and every `users/<name>/` folder has a file named
`README.md`. GitHub shows that name when someone opens the folder. Subfolders
need one only when they are separate projects.

A project README says:

- **Purpose:** the question it investigates.
- **Contact:** who to ask.
- **Status:** active, paused, finished or abandoned.
- **Run:** the environment, the folder to run from, and the command.
- **Inputs and outputs:** what it reads and what it writes or overwrites.
- **Cost and network:** paid API calls, downloads and required keys.

These projects still need a `README.md`: `backmatter`, `ground_truth_gutenberg`,
`improved_mass_parser` and `upgrade_to_lcats_standards`. The first two have one
under another name.
