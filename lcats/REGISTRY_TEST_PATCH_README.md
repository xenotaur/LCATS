# Registry isolation changes for LCATS tests

Extract this archive at the LCATS repository root, overwriting the three test files.

Changed files:
- `tests/gatherers_tests/gatherlib_test.py`: `TestGather`, `TestGatherExtensionPoints`, and `TestGatherRunLogging` now mock `registry.check_story` (default: False) and `registry.add_story` (no write). Each test gets fresh mocks.
- `tests/gatherers_tests/live_gather_test.py`: `LiveGatherTests.setUp` redirects registry operations to a real per-test SQLite database in its temporary folder. Registry state persists across successive gathers within a test.
- `tests/gettenberg_tests/documentation_test.py`: the offline migration extraction example uses its own temporary SQLite registry, preserving repeat-run semantics without accessing persistent data.

No production code is included or changed. This patch does NOT alter the source-code behavior that classifies a registered existing story as skipped instead of reused; that remains a separate production-code decision.

Verification: `python -m py_compile` passed for all three modified files. The targeted unittest invocation was attempted but could not import the suite in this environment because `tiktoken` is not installed (`ModuleNotFoundError`). No claim of a passing full test run is made.

Suggested command from repository root (when installed in the LCATS development environment):

    python -m unittest tests.gatherers_tests.gatherlib_test tests.gatherers_tests.live_gather_test tests.gettenberg_tests.documentation_test -v
