"""Deterministic mass-quantities batch behavior and failure classification tests."""

import json
import pathlib
import tempfile
import unittest
from unittest import mock

from lcats import gettenberg
from lcats.gatherers import parser
from lcats.gatherers.mass_quantities import gatherer


def _enter_context(test_case, context_manager):
    """Enter a context manager with unittest cleanup on Python 3.10+."""
    value = context_manager.__enter__()
    test_case.addCleanup(context_manager.__exit__, None, None, None)
    return value


class BatchOutcomesTest(unittest.TestCase):
    """Check publication accounting, error isolation, and durable run logs."""

    def setUp(self):
        """Create an isolated log directory and fake download destination."""
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.log_dir = pathlib.Path(self.temporary.name) / "logs"
        self.downloaders = _enter_context(
            self, mock.patch.object(gatherer.downloaders, "DataGatherer")
        )
        self.progress = _enter_context(self, mock.patch.object(gatherer.tqdm, "tqdm"))
        self.progress.side_effect = lambda values: values
        self.parse = _enter_context(
            self, mock.patch.object(gatherer.parser, "gather_story_result")
        )

    def _gather(self, story_ids):
        """Run batch gathering without network or persistent registry use."""
        return gatherer.gather_batch(story_ids, log_dir=self.log_dir, source=object())

    def _events(self):
        """Load the JSONL events written during the batch."""
        path = self.log_dir / gatherer.GATHER_LOG_FILENAME
        return [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]

    def test_written_and_reused_outputs_count_separately(self):
        """Reused paths are ready, but must not be counted as new writes."""
        self.parse.side_effect = [
            parser.StoryGatherResult(1, "/output/1.json", None, "written"),
            parser.StoryGatherResult(2, "/output/2.json", None, "reused"),
        ]

        result = self._gather([1, 2])

        self.assertEqual(set(result.ready), {1, 2})
        self.assertEqual(set(result.written), {1})
        self.assertEqual(result.reused, {2: "/output/2.json"})
        self.assertFalse(result.incomplete)
        self.assertIn("1 newly written", result.summary)
        self.assertIn("1 existing outputs reused", result.summary)
        self.assertEqual(
            [event["event"] for event in self._events()][1:3],
            ["story_ready", "story_ready"],
        )

    def test_duplicate_id_reuse_does_not_erase_new_write(self):
        """A story written then reused in one batch remains counted as written."""
        self.parse.side_effect = [
            parser.StoryGatherResult(1, "/output/1.json", None, "written"),
            parser.StoryGatherResult(1, "/output/1.json", None, "reused"),
        ]

        result = self._gather([1, 1])

        self.assertEqual(result.written, {1: "/output/1.json"})
        self.assertEqual(result.reused, {})
        self.assertEqual(
            len([event for event in self._events() if event["event"] == "story_ready"]),
            2,
        )

    def test_metadata_skip_does_not_make_batch_incomplete(self):
        """An ineligible story is a skip, not an unresolved acquisition error."""
        self.parse.return_value = parser.StoryGatherResult(
            7, None, "not fiction", "skipped"
        )

        result = self._gather([7])

        self.assertEqual(result.skipped, {7: "not fiction"})
        self.assertFalse(result.incomplete)
        self.assertEqual(self._events()[1]["event"], "story_failed")

    def test_http_404_continues_and_logs_missing_story(self):
        """A confirmed 404 is unavailable, while subsequent stories still run."""
        missing = gettenberg.resources.ResourceTransportError(
            "http_status",
            "story 11 missing",
            status=404,
            source_uri="https://example.test/11",
            request_url="https://example.test/11.txt",
            final_url="https://example.test/11.txt",
        )
        self.parse.side_effect = [
            missing,
            parser.StoryGatherResult(12, "/output/12.json", None, "written"),
        ]

        result = self._gather([11, 12])

        self.assertEqual(result.unavailable, {11: str(missing)})
        self.assertEqual(result.http_404_attempts, 1)
        self.assertTrue(result.incomplete)
        self.assertEqual(set(result.ready), {12})
        events = self._events()
        self.assertEqual(events[1]["event"], "story_source_unavailable")
        self.assertEqual(events[1]["http_status"], 404)
        self.assertEqual(events[2]["event"], "story_ready")
        self.assertTrue(events[-2]["incomplete"])

    def test_non_404_http_status_aborts(self):
        """Non-404 transport failures propagate with an abort log."""
        self.parse.side_effect = gettenberg.resources.ResourceTransportError(
            "http_status", "server error", status=503
        )

        with self.assertRaises(gettenberg.resources.ResourceTransportError):
            self._gather([11])

        self.assertEqual(self._events()[-1]["event"], "run_aborted_unexpected")

    def test_cleanup_refusal_continues_without_publication(self):
        """Cleanup refusal does not prevent gathering the next independent story."""
        refusal = gettenberg.resources.ResourceDecodeError(
            "cleanup_refused", "boundary not reliable"
        )
        self.parse.side_effect = [
            refusal,
            parser.StoryGatherResult(5, "/output/5.json", None, "written"),
        ]

        result = self._gather([4, 5])

        self.assertIn(4, result.refused)
        self.assertIn(5, result.ready)
        self.assertTrue(result.incomplete)
        self.assertEqual(self._events()[1]["event"], "story_cleanup_refused")

    def test_other_decode_errors_abort(self):
        """Integrity and decoding failures cannot be disguised as safe skips."""
        self.parse.side_effect = gettenberg.resources.ResourceDecodeError(
            "bad_encoding", "invalid source bytes"
        )

        with self.assertRaises(gettenberg.resources.ResourceDecodeError):
            self._gather([4])

        self.assertEqual(self._events()[-1]["event"], "run_aborted_unexpected")

    def test_no_source_is_rejected_before_any_io(self):
        """Missing explicit source is invalid and must not instantiate a gatherer."""
        with self.assertRaisesRegex(ValueError, "explicit"):
            gatherer.gather_batch([1], log_dir=self.log_dir, source=None)

        self.downloaders.assert_not_called()

    def test_empty_batch_still_writes_summary_and_end(self):
        """An empty batch is completed and logged without fake story events."""
        result = self._gather([])

        self.assertEqual(result.ready, {})
        self.assertEqual(result.skipped, {})
        self.assertEqual(
            [event["event"] for event in self._events()],
            ["run_start", "batch_summary", "run_end"],
        )


if __name__ == "__main__":
    unittest.main()
