"""Bridge tests for the gather-reproducibility experiment (WI-PROMOTE-0135)."""

from __future__ import annotations

import importlib.util
import pathlib


_TEST_PATH = (
    pathlib.Path(__file__).resolve().parents[2]
    / "experiments"
    / "11_gather_reproducibility"
    / "gather_reproducibility_test.py"
)
_SPEC = importlib.util.spec_from_file_location(
    "experiment_11_gather_reproducibility_test", _TEST_PATH
)
assert _SPEC is not None and _SPEC.loader is not None
experiment_tests = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(experiment_tests)


def load_tests(loader, tests, pattern):
    del tests, pattern
    return loader.loadTestsFromModule(experiment_tests)
