"""Regression tests for dynamically selected LCATS registry locations."""

import os
import pathlib
import tempfile
import types
import unittest
from unittest import mock

from lcats.gatherers import main
from lcats.gatherers import registry


def _enter_context(test_case, context_manager):
    """Enter a context manager with unittest cleanup on Python 3.10+."""
    value = context_manager.__enter__()
    test_case.addCleanup(context_manager.__exit__, None, None, None)
    return value


class RegistryCacheScopeTest(unittest.TestCase):
    """Registry state must follow each invocation's selected cache root."""

    def setUp(self):
        """Prepare independent cache roots without changing real user data."""
        self.temporary_directory = _enter_context(self, tempfile.TemporaryDirectory())
        self.root = pathlib.Path(self.temporary_directory)
        self.cache_a = self.root / "cache-a"
        self.cache_b = self.root / "cache-b"

    def test_environment_cache_change_after_import(self):
        """A new environment setting must be honored without reimporting."""
        with mock.patch.dict(os.environ, {"LCATS_CACHE_DIR": str(self.cache_a)}):
            self.assertTrue(registry.add_story("example", "author"))
            self.assertTrue(registry.check_story("example", "author"))
        with mock.patch.dict(os.environ, {"LCATS_CACHE_DIR": str(self.cache_b)}):
            self.assertFalse(registry.check_story("example", "author"))
            self.assertEqual(registry.registry_count(), 0)
        self.assertTrue((self.cache_a / "registry" / "lcats_registry.db").is_file())
        self.assertTrue((self.cache_b / "registry" / "lcats_registry.db").is_file())

    def test_explicit_cache_scope_is_isolated_and_restored(self):
        """Selecting B must not see entries in A or leak scope afterward."""
        with mock.patch.dict(os.environ, {"LCATS_CACHE_DIR": str(self.cache_a)}):
            registry.add_story("example", "author")
            with registry.use_cache_dir(self.cache_b):
                self.assertFalse(registry.check_story("example", "author"))
                registry.add_story("different", "author")
            self.assertTrue(registry.check_story("example", "author"))
            self.assertFalse(registry.check_story("different", "author"))
        with registry.use_cache_dir(self.cache_b):
            self.assertTrue(registry.check_story("different", "author"))

    def test_nested_scope_restores_outer_registry(self):
        """Nested gathering operations cannot override their parent's cache."""
        with registry.use_cache_dir(self.cache_a):
            registry.add_story("outer", "author")
            with registry.use_cache_dir(self.cache_b):
                self.assertFalse(registry.check_story("outer", "author"))
            self.assertTrue(registry.check_story("outer", "author"))

    def test_export_and_count_follow_selected_cache(self):
        """The readable TSV is generated next to the active SQLite file."""
        with registry.use_cache_dir(self.cache_b):
            registry.add_story("example", "author", source="fixture")
            self.assertEqual(registry.registry_count(), 1)
            self.assertEqual(registry.export_registry(include_source=True), 1)
        output = self.cache_b / "registry" / "lcats_registry.tsv"
        self.assertTrue(output.is_file())
        self.assertIn("fixture", output.read_text(encoding="utf-8"))
        self.assertFalse((self.cache_a / "registry" / "lcats_registry.tsv").exists())

    def test_explicit_database_override_wins(self):
        """Explicit callers retain their precise registry-path contract."""
        explicit = self.root / "custom" / "stories.db"
        with registry.use_cache_dir(self.cache_b):
            registry.add_story("example", "author", registry=explicit)
            self.assertTrue(
                registry.check_story("example", "author", registry=explicit)
            )
            self.assertFalse(registry.check_story("example", "author"))

    def test_main_run_exports_registry_to_explicit_cache(self):
        """The CLI orchestration's export uses the same cache as gathering."""
        with mock.patch.object(main.planning, "select", return_value=[]):
            with mock.patch.dict(os.environ, {"LCATS_CACHE_DIR": str(self.cache_a)}):
                message, status = main.run(gatherers=[], cache_dir=self.cache_b)
        self.assertEqual(status, 0, message)
        self.assertTrue((self.cache_b / "registry" / "lcats_registry.db").exists())
        self.assertTrue((self.cache_b / "registry" / "lcats_registry.tsv").exists())
        self.assertFalse((self.cache_a / "registry" / "lcats_registry.db").exists())

    def test_main_gatherer_sees_scoped_registry_and_repeat(self):
        """A selected gatherer reads the CLI cache, even on a second run."""
        item = types.SimpleNamespace(name="anderson", needs_catalog=False)
        first_seen = []

        def fake_gather(**_kwargs):
            first_seen.append(registry.check_story("example", "author"))
            registry.add_story("example", "author")

        fake_module = types.SimpleNamespace(gather=fake_gather)
        with mock.patch.object(main.planning, "select", return_value=[item]):
            with mock.patch.object(
                main.importlib, "import_module", return_value=fake_module
            ):
                with mock.patch.dict(
                    os.environ, {"LCATS_CACHE_DIR": str(self.cache_a)}
                ):
                    for _ in range(2):
                        message, status = main.run(
                            gatherers=["anderson"], cache_dir=self.cache_b
                        )
                        self.assertEqual(status, 0, message)

        self.assertEqual(first_seen, [False, True])
        self.assertFalse((self.cache_a / "registry" / "lcats_registry.db").exists())
        self.assertTrue((self.cache_b / "registry" / "lcats_registry.db").exists())

    def test_repeating_registry_operations_in_same_cache(self):
        """Repeated operations observe earlier entries and remain idempotent."""
        with registry.use_cache_dir(self.cache_a):
            self.assertTrue(registry.add_story("example", "author"))
        with registry.use_cache_dir(self.cache_a):
            self.assertTrue(registry.check_story("example", "author"))
            self.assertFalse(registry.add_story("example", "author"))
            self.assertEqual(registry.registry_count(), 1)


if __name__ == "__main__":
    unittest.main()
