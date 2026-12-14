# Focused gatherer registry tests

Add `tests/gatherers_tests/registry_workflow_test.py` to your LCATS project.

Run:

    python -m unittest discover -s tests/gatherers_tests -p 'registry_workflow_test.py' -v

The 12 deterministic unittest cases use temporary directories and mocked registry operations. They test file-first ordering, registration reconciliation, duplicate suppression, successful publication, rejection/failure, no-overwrite behavior, and concurrent-publication handling. They make no network requests.

The tests passed 12/12 in the isolated review environment (with a temporary import substitute for `tiktoken`, which is absent there). This is not a claim that the complete LCATS suite has been run.
