"""Tests for lcats.gatherers.mass_quantities.gatherer."""

import json
import pathlib
import tempfile
import unittest
from unittest import mock

from lcats.gatherers import parser
from lcats.gatherers.mass_quantities import gatherer
from lcats.gatherers.mass_quantities import storymap
from lcats.utils import capture


class TestGatherStories(unittest.TestCase):
    """Tests for gatherer.gather_stories."""

    def setUp(self):
        # gather_stories() now writes a run_log.RunLog by default -- point
        # it at a throwaway directory rather than the real default
        # (logs/gather/ relative to cwd), so these unit tests don't leave
        # real files behind in whatever directory happens to run them
        # (WI-GATHER-0105, mirroring WI-RUNLOG-0082's own precedent).
        self._tmp = tempfile.TemporaryDirectory()
        self.log_dir = pathlib.Path(self._tmp.name) / "gather_logs"

    def tearDown(self):
        self._tmp.cleanup()

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_successful_story_added_to_gathered(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """A story with a filename is added to gathered_stories."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.return_value = parser.StoryGatherResult(
            42, "/path/to/story.json", None, "written"
        )

        with capture.suppress_output():
            gathered, failed = gatherer.gather_stories(
                [42], log_dir=self.log_dir, source="test-source"
            )

        self.assertIn(42, gathered)
        self.assertEqual(gathered[42], "/path/to/story.json")
        self.assertEqual(failed, {})

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_failed_story_added_to_failed(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """A story with an error is added to failed_stories."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.return_value = parser.StoryGatherResult(
            99, None, "No data for this story", "skipped"
        )

        with capture.suppress_output():
            gathered, failed = gatherer.gather_stories(
                [99], log_dir=self.log_dir, source="test-source"
            )

        self.assertEqual(gathered, {})
        self.assertIn(99, failed)
        self.assertEqual(failed[99], "No data for this story")

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_empty_stories_list(self, mock_downloaders, mock_parser, mock_tqdm):
        """An empty story list returns two empty dicts."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x

        with capture.suppress_output():
            gathered, failed = gatherer.gather_stories(
                [], log_dir=self.log_dir, source="test-source"
            )

        self.assertEqual(gathered, {})
        self.assertEqual(failed, {})
        mock_parser.gather_story_result.assert_not_called()

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_multiple_stories_mixed_results(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """Mix of successes and failures are partitioned correctly."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.side_effect = [
            parser.StoryGatherResult(1, "/path/1.json", None, "written"),
            parser.StoryGatherResult(2, None, "skipped", "skipped"),
            parser.StoryGatherResult(3, "/path/3.json", None, "written"),
        ]

        with capture.suppress_output():
            gathered, failed = gatherer.gather_stories(
                [1, 2, 3], log_dir=self.log_dir, source="test-source"
            )

        self.assertEqual(gathered, {1: "/path/1.json", 3: "/path/3.json"})
        self.assertEqual(failed, {2: "skipped"})

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_data_gatherer_created_with_correct_directory(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """DataGatherer is instantiated with TARGET_DIRECTORY."""
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.return_value = parser.StoryGatherResult(
            1, "/path/1.json", None, "written"
        )
        mock_instance = mock.MagicMock()
        mock_downloaders.DataGatherer.return_value = mock_instance

        with capture.suppress_output():
            gatherer.gather_stories([1], log_dir=self.log_dir, source="test-source")

        args, _ = mock_downloaders.DataGatherer.call_args
        self.assertEqual(args[0], storymap.TARGET_DIRECTORY)

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_gather_story_called_with_gatherer_and_story(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """parser.gather_story is called once per story with the DataGatherer instance."""
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_instance = mock.MagicMock()
        mock_downloaders.DataGatherer.return_value = mock_instance
        mock_parser.gather_story_result.return_value = parser.StoryGatherResult(
            7, "/path/7.json", None, "written"
        )

        with capture.suppress_output():
            gatherer.gather_stories([7], log_dir=self.log_dir, source="test-source")

        mock_parser.gather_story_result.assert_called_once_with(
            mock_instance, 7, source="test-source"
        )


class TestGatherStoriesRunLogging(unittest.TestCase):
    """WI-GATHER-0105: gather_stories()'s loop gets a crash-safe,
    incremental run-event log via lcats.utils.run_log.RunLog, written
    outside the protected data/ tree gathered stories live under."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.log_dir = pathlib.Path(self._tmp.name) / "gather_logs"

    def tearDown(self):
        self._tmp.cleanup()

    def _read_log_lines(self):
        log_path = self.log_dir / gatherer.GATHER_LOG_FILENAME
        with open(log_path, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_run_log_records_start_and_per_story_and_end_in_order(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """A clean run logs run_start, one event per story, then run_end,
        in that order, at the expected log path."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.side_effect = [
            parser.StoryGatherResult(1, "/path/1.json", None, "written"),
            parser.StoryGatherResult(2, None, "skipped", "skipped"),
        ]

        with capture.suppress_output():
            gatherer.gather_stories([1, 2], log_dir=self.log_dir, source="test-source")

        events = self._read_log_lines()
        self.assertEqual(
            [e["event"] for e in events],
            ["run_start", "story_ready", "story_failed", "batch_summary", "run_end"],
        )
        self.assertEqual(events[1]["story"], 1)
        self.assertEqual(events[2]["story"], 2)

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_crash_mid_run_leaves_a_readable_partial_log(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """An unhandled parser.gather_story() failure partway through
        must not lose the events already written -- run_start plus the
        one completed story's event, then run_aborted_unexpected."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.side_effect = [
            parser.StoryGatherResult(1, "/path/1.json", None, "written"),
            RuntimeError("simulated crash"),
        ]

        with capture.suppress_output():
            with self.assertRaises(RuntimeError):
                gatherer.gather_stories(
                    [1, 2], log_dir=self.log_dir, source="test-source"
                )

        events = self._read_log_lines()
        self.assertEqual(
            [e["event"] for e in events],
            ["run_start", "story_ready", "run_aborted_unexpected"],
        )

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_log_written_to_configured_directory_and_filename(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """The log lands at <log_dir>/mass_quantities_gather_run_log.jsonl."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.return_value = parser.StoryGatherResult(
            1, "/path/1.json", None, "written"
        )

        with capture.suppress_output():
            gatherer.gather_stories([1], log_dir=self.log_dir, source="test-source")

        expected_path = self.log_dir / "mass_quantities_gather_run_log.jsonl"
        self.assertTrue(expected_path.exists())

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.tqdm")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.parser")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.downloaders")
    def test_accepts_a_non_sized_iterable(
        self, mock_downloaders, mock_parser, mock_tqdm
    ):
        """A generator (no len()) doesn't raise before any work starts
        (review finding, PR #426) -- story_count is logged as None."""
        del mock_downloaders
        mock_tqdm.tqdm.side_effect = lambda x: x
        mock_parser.gather_story_result.return_value = parser.StoryGatherResult(
            1, "/path/1.json", None, "written"
        )

        def story_ids():
            yield 1

        with capture.suppress_output():
            gathered, _failed = gatherer.gather_stories(
                story_ids(), log_dir=self.log_dir, source="test-source"
            )

        self.assertEqual(gathered, {1: "/path/1.json"})
        events = self._read_log_lines()
        self.assertIsNone(events[0]["story_count"])


class TestGather(unittest.TestCase):
    """Configured gathering must retain refusals for CLI incomplete reporting."""

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.gather_batch")
    def test_gather_retains_all_outcomes(self, mocked):
        expected = gatherer.BatchResult(
            {10: "/data/10.json"}, {20: "skip"}, {30: "refusal"}
        )
        mocked.return_value = expected
        self.assertIs(gatherer.gather(source="test-source"), expected)
        mocked.assert_called_once_with(storymap.SINGLE_STORIES, source="test-source")


class TestMain(unittest.TestCase):
    """Tests for gatherer.main."""

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.gather_stories")
    def test_main_calls_gather_stories_with_single_stories(self, mock_gather_stories):
        """main() calls gather_stories with storymap.SINGLE_STORIES."""
        mock_gather_stories.return_value = ({}, {})
        with capture.suppress_output():
            gatherer.main(source="test-source")

        mock_gather_stories.assert_called_once_with(
            storymap.SINGLE_STORIES, source="test-source"
        )

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.logging.info")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.gather_stories")
    def test_main_logs_download_count(self, mock_gather_stories, mock_info):
        """main() logs the number of successfully gathered stories."""
        mock_gather_stories.return_value = ({1: "/a.json", 2: "/b.json"}, {})

        with capture.suppress_output():
            gatherer.main(source="test-source")

        corpus_line = any(
            "single corpus: 2" in str(c) for c in mock_info.call_args_list
        )
        self.assertTrue(corpus_line)

    @mock.patch("lcats.gatherers.mass_quantities.gatherer.logging.info")
    @mock.patch("lcats.gatherers.mass_quantities.gatherer.gather_stories")
    def test_main_logs_error_count(self, mock_gather_stories, mock_info):
        """main() logs the number of errors encountered."""
        mock_gather_stories.return_value = ({}, {5: "err", 6: "err"})

        with capture.suppress_output():
            gatherer.main(source="test-source")

        error_line = any(
            "errors encountered: 2" in str(c) for c in mock_info.call_args_list
        )
        self.assertTrue(error_line)


if __name__ == "__main__":
    unittest.main()
