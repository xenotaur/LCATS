# LCATS gatherer registry ordering — priority 1 and 2

Apply from the LCATS repository root. This archive changes exactly two production files:

- `src/lcats/gatherers/gatherlib.py`: checks the canonical local story output before the global registry; existing outputs are preserved and registered; acquisition is skipped. No changes to `downloaders.py`.
- `src/lcats/gatherers/standard_ebooks/gatherer.py`: checks the canonical local story before the registry and before fetching HTML, reconciles existing outputs, and publishes new stories with `story_output.publish` (atomic and no overwrite). Successful reuse is reported as available. Direct calls with `registry_checked=True` still protect existing local files.

`mass_quantities/parser.py` and `downloaders.py` were not changed. No extraction algorithms were intentionally changed.

Test the new cases with:

    python -m unittest discover -s tests/gatherers_tests -p 'registry_workflow_test.py' -v

Note: existing Standard Ebooks test fixtures that mock `downloaders.DataGatherer` must provide a real temporary `.path` value; the file-first check now uses that property. The pre-existing test suite in the earlier user-provided `tests.zip` passed 68/68 with this fixture adjustment, which is not included here to avoid replacing potentially newer tests.
