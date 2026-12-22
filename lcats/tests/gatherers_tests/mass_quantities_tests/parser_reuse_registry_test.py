"""Behavioral regression tests for local-file reuse and registry ordering."""

import pathlib
import tempfile
import types
import unittest
from unittest import mock

from lcats.gatherers import parser


def _enter_context(test_case, context_manager):
    """Enter a context manager with unittest cleanup on Python 3.10+."""
    value = context_manager.__enter__()
    test_case.addCleanup(context_manager.__exit__, None, None, None)
    return value


class ParserReuseRegistryTest(unittest.TestCase):
    """Verify local published outputs take precedence over registry membership."""

    def setUp(self):
        """Make all outputs and registry operations local to the current test."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = pathlib.Path(temporary.name)
        self.gatherer = types.SimpleNamespace(path=str(self.root))
        self.metadata = types.SimpleNamespace(titles=["Story"], authors=["Writer"])
        self.source = types.SimpleNamespace(
            metadata=mock.Mock(return_value=self.metadata), read=mock.Mock()
        )
        _enter_context(
            self, mock.patch.object(parser, "_metadata_rejection", return_value=None)
        )
        _enter_context(
            self,
            mock.patch.object(
                parser.names,
                "title_and_author_to_filename",
                return_value="story__writer.txt",
            ),
        )
        self.check = _enter_context(
            self, mock.patch.object(parser.registry, "check_story")
        )
        self.add = _enter_context(self, mock.patch.object(parser.registry, "add_story"))
        self.story_file = self.root / "story__writer" / "story.json"

    def test_local_file_wins_over_duplicate_registry_entry(self):
        """A local story is reused without acquisition or checking global membership."""
        self.story_file.parent.mkdir(parents=True)
        original = b'{"body": "carefully reviewed narrative"}\n'
        self.story_file.write_bytes(original)
        self.check.return_value = True

        result = parser.gather_story_result(self.gatherer, 7, source=self.source)

        self.assertEqual(result.disposition, "reused")
        self.assertEqual(result.path, str(self.story_file))
        self.check.assert_not_called()
        self.source.read.assert_not_called()
        self.assertEqual(self.story_file.read_bytes(), original)
        self.add.assert_called_once()

    def test_local_file_repairs_missing_registry_membership(self):
        """Existing output is registered without redownloading its source."""
        self.story_file.parent.mkdir(parents=True)
        self.story_file.write_text("existing", encoding="utf-8")

        result = parser.gather_story_result(self.gatherer, 7, source=self.source)

        self.assertEqual(result.disposition, "reused")
        self.check.assert_not_called()
        self.add.assert_called_once_with(
            "story", "writer", source="Gutenberg mass retrieval"
        )
        self.source.read.assert_not_called()

    def test_registered_elsewhere_without_local_file_is_skipped(self):
        """A global duplicate without local output cannot masquerade as reused."""
        self.check.return_value = True

        result = parser.gather_story_result(self.gatherer, 7, source=self.source)

        self.assertEqual(result.disposition, "skipped")
        self.assertIsNone(result.path)
        self.check.assert_called_once_with("story", "writer")
        self.source.read.assert_not_called()
        self.add.assert_not_called()

    def test_metadata_rejection_does_not_register(self):
        """Rejected metadata has no registry or publication side effects."""
        with mock.patch.object(
            parser, "_metadata_rejection", return_value="not eligible"
        ):
            result = parser.gather_story_result(self.gatherer, 7, source=self.source)

        self.assertEqual(result.disposition, "skipped")
        self.check.assert_not_called()
        self.add.assert_not_called()


if __name__ == "__main__":
    unittest.main()
