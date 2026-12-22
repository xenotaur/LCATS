"""Registry and canonical-file ordering for the two story-gathering paths."""

import pathlib
import tempfile
import unittest
from unittest import mock

from lcats.gatherers import gatherlib
from lcats.gatherers.standard_ebooks import gatherer as standard_ebooks


STORY_HTML = (
    "<main><article><h1>First Story</h1>"
    "<p>There was once a very unusual situation.</p>"
    "<p>It was resolved before the end of the evening.</p>"
    "</article></main>"
)


def _enter_context(test_case, context_manager):
    """Enter a context manager with unittest cleanup on Python 3.10+."""
    value = context_manager.__enter__()
    test_case.addCleanup(context_manager.__exit__, None, None, None)
    return value


class FakeStandardGatherer:
    """Use real temporary bucket paths without touching the user's corpus."""

    def __init__(self, root):
        self.path = str(root)
        self.ensure_calls = 0

    def ensure(self, slug):
        self.ensure_calls += 1
        path = pathlib.Path(self.path) / slug / "story.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.is_file(), str(path)


class GatherlibRegistryWorkflowTest(unittest.TestCase):
    """Check shared Gutenberg gatherer behavior with isolated registry mocks."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = pathlib.Path(self.temporary.name)
        self.gatherer = mock.Mock()
        self.gatherer.path = str(self.root)
        self.gatherer.downloads = {}
        _enter_context(
            self,
            mock.patch.object(
                gatherlib.downloaders, "DataGatherer", return_value=self.gatherer
            ),
        )
        self.registry_check = _enter_context(
            self,
            mock.patch.object(gatherlib.registry, "check_story", return_value=False),
        )
        self.registry_add = _enter_context(
            self, mock.patch.object(gatherlib.registry, "add_story")
        )
        # The full RunLog is tested separately; avoid external project roots.
        fake_log = mock.MagicMock()
        _enter_context(
            self, mock.patch.object(gatherlib.run_log, "RunLog", return_value=fake_log)
        )

    def run_gather(self):
        return gatherlib.gather(
            corpus="Example",
            target_directory="example",
            description="Test stories",
            license_text="Test",
            author="Writer",
            year=1900,
            headings=[("first-story", "First Story", "First Story")],
            gutenberg_url="https://example.org/book",
            verbose=False,
            log_dir=self.root / "logs",
        )

    def local_path(self):
        return self.root / "first_story" / "story.json"

    def test_existing_output_reused_even_when_registered(self):
        """Existing local output takes precedence over the registry entry."""
        path = self.local_path()
        path.parent.mkdir(parents=True)
        path.write_bytes(b"original file bytes")
        self.registry_check.return_value = True
        self.run_gather()
        self.assertEqual(path.read_bytes(), b"original file bytes")
        self.gatherer.download.assert_not_called()
        self.registry_check.assert_not_called()
        self.registry_add.assert_called_once()

    def test_existing_output_restores_missing_registry_entry(self):
        """A local story is registered even if the registry lost its entry."""
        path = self.local_path()
        path.parent.mkdir(parents=True)
        path.write_text("already present", encoding="utf-8")
        self.run_gather()
        self.gatherer.download.assert_not_called()
        self.registry_add.assert_called_once()

    def test_registered_story_without_local_output_is_not_downloaded(self):
        """Global duplicate detection remains effective without a local file."""
        self.registry_check.return_value = True
        self.run_gather()
        self.gatherer.download.assert_not_called()
        self.registry_add.assert_not_called()

    def test_new_output_registered_only_after_success(self):
        """The shared downloader must report a successful new write first."""

        def save(filename, url, callback):
            self.gatherer.downloads[filename] = "written"

        self.gatherer.download.side_effect = save
        self.run_gather()
        self.registry_add.assert_called_once()

    def test_download_exception_does_not_register(self):
        """A failed acquisition cannot create a new registry entry."""
        self.gatherer.download.side_effect = OSError("download failed")
        with self.assertRaisesRegex(OSError, "download failed"):
            self.run_gather()
        self.registry_add.assert_not_called()


class StandardEbooksRegistryWorkflowTest(unittest.TestCase):
    """Verify existing-story reuse, no-clobber publication and registry writes."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = pathlib.Path(self.temporary.name)
        self.gatherer = FakeStandardGatherer(self.root)
        self.registry_check = _enter_context(
            self,
            mock.patch.object(
                standard_ebooks.registry, "check_story", return_value=False
            ),
        )
        self.registry_add = _enter_context(
            self, mock.patch.object(standard_ebooks.registry, "add_story")
        )
        _enter_context(
            self,
            mock.patch.object(standard_ebooks.normalization, "normalize_story_dict"),
        )
        _enter_context(
            self,
            mock.patch.object(standard_ebooks.parser, "chaptered", return_value=False),
        )
        self.saved_counter = getattr(standard_ebooks.gather_story, "story", None)
        standard_ebooks.gather_story.story = 0
        self.addCleanup(self.restore_counter)

    def restore_counter(self):
        if self.saved_counter is None:
            del standard_ebooks.gather_story.story
        else:
            standard_ebooks.gather_story.story = self.saved_counter

    def local_path(self):
        return self.root / "first_story__author" / "story.json"

    def extract(self, html=STORY_HTML, **options):
        return standard_ebooks.gather_story(
            self.gatherer,
            html,
            "First Story",
            "example author",
            "https://example.org/first",
            **options,
        )

    def test_existing_file_reused_and_not_overwritten(self):
        """A registered story is reused without invoking HTML parsing."""
        path = self.local_path()
        path.parent.mkdir(parents=True)
        path.write_bytes(b"hand edited story")
        self.registry_check.return_value = True
        story_id, result, error = self.extract(html=None)
        self.assertEqual(story_id, 0)
        self.assertEqual(result, str(path))
        self.assertIsNone(error)
        self.assertEqual(path.read_bytes(), b"hand edited story")
        self.registry_check.assert_not_called()
        self.registry_add.assert_called_once()
        self.assertEqual(self.gatherer.ensure_calls, 0)

    def test_missing_registry_reconciled_from_existing_file(self):
        """An existing file survives and gets its registry entry restored."""
        path = self.local_path()
        path.parent.mkdir(parents=True)
        path.write_bytes(b"existing")
        self.extract(html=None)
        self.assertEqual(path.read_bytes(), b"existing")
        self.registry_add.assert_called_once()

    def test_global_duplicate_without_local_file_is_skipped(self):
        """A registry entry for another collection blocks acquisition."""
        self.registry_check.return_value = True
        _, result, error = self.extract(html=None)
        self.assertIsNone(result)
        self.assertIn("already appears", error)
        self.registry_add.assert_not_called()

    def test_new_story_publishes_then_registers(self):
        """A new file exists when the registry is updated."""
        path = self.local_path()

        def check_saved(*args, **kwargs):
            self.assertTrue(path.is_file())

        self.registry_add.side_effect = check_saved
        _, result, error = self.extract()
        self.assertIsNone(error)
        self.assertEqual(result, str(path))
        self.registry_add.assert_called_once()

    def test_publication_exception_does_not_register(self):
        """A failed atomic publication leaves the registry unchanged."""
        with mock.patch.object(
            standard_ebooks.story_output,
            "publish",
            side_effect=OSError("disk full"),
        ):
            with self.assertRaisesRegex(OSError, "disk full"):
                self.extract()
        self.registry_add.assert_not_called()

    def test_concurrent_publication_does_not_overwrite(self):
        """A competing writer's existing file is preserved and registered."""
        path = self.local_path()

        def simulate_race(output, data):
            pathlib.Path(output).write_bytes(b"written by competitor")
            return False

        with mock.patch.object(
            standard_ebooks.story_output,
            "publish",
            side_effect=simulate_race,
        ):
            _, result, error = self.extract()
        self.assertIsNone(error)
        self.assertEqual(result, str(path))
        self.assertEqual(path.read_bytes(), b"written by competitor")
        self.registry_add.assert_called_once()

    def test_extraction_rejection_does_not_register(self):
        """A rejected story never reaches publication or registry insertion."""
        with mock.patch.object(standard_ebooks.parser, "chaptered", return_value=True):
            _, result, error = self.extract()
        self.assertIsNone(result)
        self.assertIn("chapters", error)
        self.registry_add.assert_not_called()


if __name__ == "__main__":
    unittest.main()
