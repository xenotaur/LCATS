"""Policy, eligibility, and source-screening tests for the current parser API."""

import types
import unittest
from unittest import mock

from lcats.gatherers import parser


class ParserPolicyTest(unittest.TestCase):
    """Exercise pure metadata guards independently of the filesystem."""

    def test_only_english_accepts_english_only(self):
        """English-only metadata satisfies the gathering language policy."""
        self.assertTrue(parser.only_english(["en"]))
        self.assertTrue(parser.only_english({"en"}))

    def test_only_english_rejects_mixed_language(self):
        """Multilingual entries are not silently treated as English-only."""
        self.assertFalse(parser.only_english(["en", "fr"]))
        self.assertFalse(parser.only_english(["de"]))

    def test_title_filters_reject_catalogue_entries(self):
        """An index or composite volume heading is not a standalone story."""
        self.assertFalse(parser.title_ok(["Index of the Project Gutenberg"]))
        self.assertFalse(parser.title_ok(["A Story; and Other Stories"]))
        self.assertTrue(parser.title_ok(["The Last Voyage"]))

    def test_chaptered_detects_two_chapters(self):
        """A conventional two-chapter text is not a single short story."""
        body = "CHAPTER I\n\nAn opening paragraph.\n\nCHAPTER II\n\nAnother paragraph."
        self.assertTrue(parser.chaptered(body))

    def test_chaptered_allows_unsectioned_story(self):
        """Ordinary narrative paragraphs do not imply a chaptered book."""
        self.assertFalse(parser.chaptered("The opening.\n\nThe conclusion."))

    def test_metadata_rejection_requires_metadata(self):
        """Missing metadata cannot trigger source acquisition."""
        self.assertIn("No data", parser._metadata_rejection(None, 10))

    def test_metadata_rejection_requires_title(self):
        """An otherwise valid record without titles is rejected."""
        record = self._metadata(titles=[])
        self.assertIn("No title", parser._metadata_rejection(record, 10))

    def test_metadata_rejection_respects_language(self):
        """Mixed-language entries are ineligible before any source read."""
        record = self._metadata(languages=["en", "fr"])
        self.assertIn("Metadata not suitable", parser._metadata_rejection(record, 10))

    def test_metadata_rejection_accepts_valid_single_story(self):
        """A short English-language fiction record may proceed to inspection."""
        record = self._metadata()
        with mock.patch.object(parser, "story_excluded", return_value=False):
            self.assertIsNone(parser._metadata_rejection(record, 10))

    def test_metadata_rejection_respects_exclusion_list(self):
        """Excluded Gutenberg IDs are rejected before source acquisition."""
        record = self._metadata()
        with mock.patch.object(parser, "story_excluded", return_value=True):
            self.assertIn("exclusion", parser._metadata_rejection(record, 10))

    def test_inspection_rejection_does_not_read_source(self):
        """A metadata rejection prevents the Gutenberg source read."""
        source = types.SimpleNamespace(read=mock.Mock())
        report = parser._inspect_metadata(10, None, source)
        self.assertIsNotNone(report["rejection"])
        source.read.assert_not_called()

    def test_raw_structural_rejection_prevents_cleaning(self):
        """Book-like structure is rejected before narrative cleaning runs."""
        record = self._metadata()
        source = self._source("TITLE\nCHAPTER I\nFirst.\nCHAPTER II\nSecond.")
        with mock.patch.object(parser, "clean_gutenberg_story") as clean:
            report = parser._inspect_metadata(10, record, source)
        self.assertIn("raw structural screen", report["rejection"])
        clean.assert_not_called()
        source.read.assert_called_once_with(record)

    def test_short_body_rejected_after_cleanup(self):
        """A cleaned narrative with too few paragraphs remains ineligible."""
        record = self._metadata()
        source = self._source("A story without a book-like structure.")
        with mock.patch.object(
            parser,
            "clean_gutenberg_story",
            return_value=(
                "Short.",
                {"boundary_confidence": "high", "terminal_footnotes": None},
            ),
        ):
            with mock.patch.object(parser, "chaptered", return_value=False):
                report = parser._inspect_metadata(10, record, source)
        self.assertIn("too short", report["rejection"])

    def test_long_narrative_survives_screen_and_cleaning(self):
        """Passing structure and length checks returns the extracted body."""
        record = self._metadata()
        source = self._source("A story without a book-like structure.")
        narrative = "\n\n".join("This is a narrative paragraph." for _ in range(12))
        diagnostics = {"boundary_confidence": "high", "terminal_footnotes": None}
        with mock.patch.object(
            parser, "clean_gutenberg_story", return_value=(narrative, diagnostics)
        ):
            with mock.patch.object(parser, "chaptered", return_value=False):
                report = parser._inspect_metadata(10, record, source)
        self.assertIsNone(report["rejection"])
        self.assertEqual(report["body"], narrative)
        self.assertEqual(report["confidence"], "high")

    @staticmethod
    def _metadata(**overrides):
        """Build a valid Gutenberg record with optional field overrides."""
        fields = {
            "titles": ["A Story"],
            "authors": ["Writer, One"],
            "aliases": [],
            "subjects": ["PS", "Short stories -- Fiction"],
            "languages": ["en"],
        }
        fields.update(overrides)
        return types.SimpleNamespace(**fields)

    @staticmethod
    def _source(text):
        """Provide a source with controlled text and provenance, without I/O."""
        prepared = types.SimpleNamespace(
            cleaned=types.SimpleNamespace(text=text),
            provenance=lambda: {"source_uri": "https://example.test/story"},
        )
        return types.SimpleNamespace(read=mock.Mock(return_value=prepared))


if __name__ == "__main__":
    unittest.main()
