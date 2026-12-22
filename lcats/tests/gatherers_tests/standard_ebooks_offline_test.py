"""Offline Standard Ebooks regression tests (no external network required)."""

import json
import os
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from lcats.gatherers import main
from lcats.gatherers import planning
from lcats.gatherers import registry
from lcats.gatherers.standard_ebooks import gatherer
from lcats.utils import names


COLLECTION = "https://standardebooks.org/ebooks/example-author/collected-stories"
TOC = f"{COLLECTION}/text"
FIRST = f"{TOC}/first-story"
SECOND = f"{TOC}/second-story"
TOC_HTML = (
    f'<nav class="toc"><a href="{FIRST}">First Story</a>'
    f'<a href="{SECOND}">Second Story</a></nav>'
)
HTML = "<main><article><h1>First Story</h1><p>A story.</p></article></main>"


def _enter_context(test_case, context_manager):
    """Enter a context manager with unittest cleanup on Python 3.10+."""
    value = context_manager.__enter__()
    test_case.addCleanup(context_manager.__exit__, None, None, None)
    return value


class TestStandardEbooksOffline(unittest.TestCase):
    """Assert that offline gathering never accesses network resources."""

    def setUp(self):
        """Create one cache and output root per test."""
        self.temporary = _enter_context(self, tempfile.TemporaryDirectory())
        self.root = pathlib.Path(self.temporary)
        self.cache = self.root / "cache"
        self.output = self.root / "stories"
        self.gatherer = mock.Mock()
        self.gatherer.path = str(self.output)
        _enter_context(
            self,
            mock.patch.object(
                gatherer.downloaders, "DataGatherer", return_value=self.gatherer
            ),
        )
        _enter_context(
            self,
            mock.patch.object(
                gatherer,
                "make_session",
                side_effect=AssertionError("session created offline"),
            ),
        )
        _enter_context(
            self,
            mock.patch.object(
                gatherer,
                "download_page",
                side_effect=AssertionError("network called offline"),
            ),
        )
        _enter_context(
            self,
            mock.patch.object(
                gatherer, "sleep", side_effect=AssertionError("throttled offline")
            ),
        )
        _enter_context(
            self, mock.patch.object(gatherer, "_story_exists", return_value=False)
        )
        _enter_context(
            self, mock.patch.object(gatherer, "_reuse_local_story", return_value=None)
        )
        _enter_context(
            self,
            mock.patch.object(
                names,
                "canonical_author",
                SimpleNamespace(
                    canonical_key=lambda author: author,
                    last_name=lambda author: author.split()[-1],
                ),
            ),
        )

    def cache_text(self, kind, url, content, extension="html"):
        """Write one source cache entry using the production filename scheme."""
        path = gatherer._cache_file(self.cache, kind, url, extension)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def cache_list(self, collections=None):
        """Save a cached collection list matching the production schema."""
        collections = [COLLECTION] if collections is None else collections
        data = {"start_url": gatherer.DEFAULT_URL, "urls": collections}
        self.cache_text(
            "collection_lists", gatherer.DEFAULT_URL, json.dumps(data), "json"
        )

    def test_offline_story_page_reads_cache_without_session(self):
        """The existing HTML file is sufficient for a network-free read."""
        self.cache_text("stories", FIRST, HTML)
        result = gatherer.get_story_page(
            None, FIRST, cache_dir=self.cache, offline=True
        )
        self.assertEqual(result, HTML)

    def test_offline_story_cache_miss_does_not_download(self):
        """A missing HTML file raises instead of using the network."""
        with self.assertRaisesRegex(FileNotFoundError, "offline cache"):
            gatherer.get_story_page(None, FIRST, cache_dir=self.cache, offline=True)

    def test_cached_mode_still_downloads_missing_html(self):
        """The pre-existing cached-mode fallback remains available."""
        with mock.patch.object(
            gatherer, "download_page", return_value=HTML
        ) as download:
            result = gatherer.get_story_page(
                object(), FIRST, metadata_mode="cached", cache_dir=self.cache
            )
        self.assertEqual(result, HTML)
        download.assert_called_once()
        self.assertTrue(
            gatherer._cache_file(self.cache, "stories", FIRST, "html").is_file()
        )

    def test_offline_collection_reuses_available_and_reports_missing(self):
        """A missing page must not prevent extraction of another cached page."""
        self.cache_text("tables_of_contents", TOC, TOC_HTML)
        self.cache_text("stories", FIRST, HTML)
        with mock.patch.object(
            gatherer, "gather_story", return_value=(1, "saved.json", None)
        ) as save:
            unavailable = []
            result = gatherer.gather_collection(
                COLLECTION, cache_dir=self.cache, offline=True, unavailable=unavailable
            )
        self.assertEqual(result, {1: "saved.json"})
        self.assertEqual(save.call_count, 1)
        self.assertEqual(len(unavailable), 1)
        self.assertIn(SECOND, unavailable[0])

    def test_offline_collection_reuses_output_without_cached_html(self):
        """Existing local output takes precedence over missing source HTML."""
        self.cache_text("tables_of_contents", TOC, TOC_HTML)
        with mock.patch.object(
            gatherer, "_reuse_local_story", side_effect=[(1, "old.json", None), None]
        ):
            unavailable = []
            with mock.patch.object(gatherer, "gather_story") as publish:
                result = gatherer.gather_collection(
                    COLLECTION,
                    cache_dir=self.cache,
                    offline=True,
                    unavailable=unavailable,
                )
        self.assertEqual(result, {1: "old.json"})
        self.assertEqual(len(unavailable), 1)
        self.assertIn(SECOND, unavailable[0])
        publish.assert_not_called()

    def test_offline_gather_complete_cache_reports_success(self):
        """All cached pages produce a complete offline run."""
        self.cache_list()
        self.cache_text("tables_of_contents", TOC, TOC_HTML)
        self.cache_text("stories", FIRST, HTML)
        self.cache_text("stories", SECOND, HTML)
        with mock.patch.object(
            gatherer,
            "gather_story",
            side_effect=[(1, "first.json", None), (2, "second.json", None)],
        ):
            result = gatherer.gather(cache_dir=self.cache, offline=True)
        self.assertEqual(result.ready, 2)
        self.assertFalse(result.incomplete)
        self.assertEqual(result.unavailable, ())

    def test_offline_collection_missing_toc_is_explicit_error(self):
        """A cache-only collection must not fetch an absent table of contents."""
        with self.assertRaisesRegex(FileNotFoundError, "No saved table of contents"):
            gatherer.gather_collection(COLLECTION, cache_dir=self.cache, offline=True)

    def test_offline_gather_missing_list_is_explicit_error(self):
        """Offline collection discovery requires the cached collection list."""
        with self.assertRaisesRegex(FileNotFoundError, "No saved collection URL list"):
            gatherer.gather(cache_dir=self.cache, offline=True)

    def test_offline_gather_reports_partial_completion(self):
        """Offline partial success produces a structured incomplete result."""
        self.cache_list()
        self.cache_text("tables_of_contents", TOC, TOC_HTML)
        self.cache_text("stories", FIRST, HTML)
        with mock.patch.object(
            gatherer, "gather_story", return_value=(1, "saved.json", None)
        ):
            result = gatherer.gather(cache_dir=self.cache, offline=True)
        self.assertEqual(result.ready, 1)
        self.assertTrue(result.incomplete)
        self.assertEqual(len(result.unavailable), 1)

    def test_offline_gather_continues_after_missing_toc(self):
        """One unavailable collection must not abort later cached collections."""
        other = "https://standardebooks.org/ebooks/example-author/other-stories"
        other_toc = other + "/text"
        other_story = other_toc + "/third-story"
        self.cache_list([COLLECTION, other])
        self.cache_text(
            "tables_of_contents",
            other_toc,
            f'<nav class="toc"><a href="{other_story}">Third Story</a></nav>',
        )
        self.cache_text("stories", other_story, HTML)
        with mock.patch.object(
            gatherer, "gather_story", return_value=(1, "saved.json", None)
        ):
            result = gatherer.gather(cache_dir=self.cache, offline=True)
        self.assertEqual(result.ready, 1)
        self.assertEqual(len(result.unavailable), 1)
        self.assertIn(COLLECTION, result.unavailable[0])

    def test_cli_returns_incomplete_status_for_partial_standard_ebooks(self):
        """The CLI continues its run but reports an incomplete offline result."""
        outcome = gatherer.OfflineGatherResult(1, (f"{SECOND}: missing cache",))
        selected = (planning.REQUIREMENTS["standard_ebooks"],)
        with mock.patch.object(main.planning, "select", return_value=selected):
            with mock.patch.object(
                main.importlib,
                "import_module",
                return_value=mock.Mock(gather=mock.Mock(return_value=outcome)),
            ):
                with mock.patch.object(registry, "export_registry"):
                    message, exit_code = main.run(offline=True, cache_dir=self.cache)
        self.assertEqual(exit_code, 2)
        self.assertIn("standard_ebooks", message)
        self.assertIn("unavailable offline", message)


class TestStandardEbooksReadOnlySourceCache(unittest.TestCase):
    """Verify a separate source cache is never modified by offline gathering."""

    def setUp(self):
        """Create a real temporary registry and an isolated output directory."""
        self.root = pathlib.Path(_enter_context(self, tempfile.TemporaryDirectory()))
        self.source = self.root / "source"
        self.cache = self.root / "cache"
        self.output = self.root / "data"
        self.source.mkdir()
        self.cache.mkdir()
        self.output.mkdir()
        self.fake_gatherer = mock.Mock()
        self.fake_gatherer.path = str(self.output)
        _enter_context(
            self,
            mock.patch.object(
                gatherer.downloaders, "DataGatherer", return_value=self.fake_gatherer
            ),
        )
        _enter_context(
            self,
            mock.patch.object(
                gatherer, "make_session", side_effect=AssertionError("session")
            ),
        )
        _enter_context(
            self,
            mock.patch.object(
                gatherer, "download_page", side_effect=AssertionError("network")
            ),
        )
        _enter_context(
            self,
            mock.patch.object(gatherer, "sleep", side_effect=AssertionError("delay")),
        )
        _enter_context(
            self,
            mock.patch.object(
                names,
                "canonical_author",
                SimpleNamespace(
                    canonical_key=lambda author: author,
                    last_name=lambda author: author.split()[-1],
                ),
            ),
        )

    def save_source(self, kind, url, text, extension="html"):
        """Populate the simulated external source before the read-only test."""
        path = gatherer._cache_file(self.source, kind, url, extension)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_offline_gather_uses_source_with_temporary_registry(self):
        """All source inputs stay unchanged and the registry goes to temp cache."""
        source_list = self.save_source(
            "collection_lists",
            gatherer.DEFAULT_URL,
            json.dumps({"start_url": gatherer.DEFAULT_URL, "urls": [COLLECTION]}),
            "json",
        )
        source_toc = self.save_source("tables_of_contents", TOC, TOC_HTML)
        first = self.save_source("stories", FIRST, HTML)
        second = self.save_source("stories", SECOND, HTML)
        before = {
            path: path.read_bytes() for path in (source_list, source_toc, first, second)
        }
        with mock.patch.object(
            gatherer,
            "gather_story",
            side_effect=[
                (1, str(self.output / "first.json"), None),
                (2, str(self.output / "second.json"), None),
            ],
        ):
            result = gatherer.gather(
                cache_dir=self.cache, source_cache_dir=self.source, offline=True
            )
        self.assertEqual(result.ready, 2)
        self.assertFalse(result.incomplete)
        self.assertEqual({path: path.read_bytes() for path in before}, before)
        self.assertEqual(list(self.cache.rglob("*.html")), [])
        self.assertEqual(list(self.cache.rglob("*.json")), [])
        self.assertFalse((self.source / "registry").exists())

    def test_missing_external_page_reports_partial_without_network(self):
        """Unavailable pages are recorded while cached pages are processed."""
        self.save_source(
            "collection_lists",
            gatherer.DEFAULT_URL,
            json.dumps({"start_url": gatherer.DEFAULT_URL, "urls": [COLLECTION]}),
            "json",
        )
        self.save_source("tables_of_contents", TOC, TOC_HTML)
        self.save_source("stories", FIRST, HTML)
        with mock.patch.object(
            gatherer,
            "gather_story",
            return_value=(1, str(self.output / "first.json"), None),
        ):
            result = gatherer.gather(
                cache_dir=self.cache, source_cache_dir=self.source, offline=True
            )
        self.assertEqual(result.ready, 1)
        self.assertTrue(result.incomplete)
        self.assertIn(SECOND, result.unavailable[0])


class TestStandardEbooksExistingCacheIntegration(unittest.TestCase):
    """Optional read-only validation against the user's own source cache."""

    @unittest.skipUnless(
        os.environ.get("LCATS_STANDARD_EBOOKS_CACHE_DIR"),
        "Set LCATS_STANDARD_EBOOKS_CACHE_DIR to an existing Standard Ebooks cache root",
    )
    def test_existing_collection_cache_is_read_only(self):
        """Read actual collection metadata while keeping test state in /tmp."""
        source = pathlib.Path(
            os.environ["LCATS_STANDARD_EBOOKS_CACHE_DIR"]
        ).expanduser()
        if not source.is_dir():
            self.fail(f"Source-cache directory does not exist: {source}")
        list_path = gatherer._cache_file(
            source, "collection_lists", gatherer.DEFAULT_URL, "json"
        )
        if not list_path.is_file():
            self.skipTest(f"Cached collection list unavailable: {list_path}")
        before = list_path.read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            temp_cache = pathlib.Path(directory) / "cache"
            with mock.patch.object(
                gatherer.requests, "Session", side_effect=AssertionError("network")
            ):
                urls = gatherer.get_collection_urls(
                    metadata_mode="cached",
                    cache_dir=temp_cache,
                    source_cache_dir=source,
                )
            self.assertIsInstance(urls, list)
            self.assertEqual(list_path.read_bytes(), before)
            self.assertFalse(temp_cache.exists())

            # Where the real cache includes a table of contents and a story,
            # exercise the complete cached read chain without publishing data.
            candidate = None
            for collection_url in urls:
                toc_url = collection_url + "/text"
                toc_path = gatherer._cache_file(
                    source, "tables_of_contents", toc_url, "html"
                )
                if not toc_path.is_file():
                    continue
                story_links = gatherer.extract_story_links(
                    toc_path.read_text(encoding="utf-8"), toc_url
                )
                for story in story_links:
                    story_path = gatherer._cache_file(
                        source, "stories", story.url, "html"
                    )
                    if story_path.is_file():
                        candidate = story.url, story_path
                        break
                if candidate is not None:
                    break

            if candidate is None:
                self.skipTest("Real cache has no complete cached story to inspect")

            story_url, story_path = candidate
            original_html = story_path.read_bytes()
            with mock.patch.object(
                gatherer, "download_page", side_effect=AssertionError("network")
            ):
                html = gatherer.get_story_page(
                    None,
                    story_url,
                    offline=True,
                    cache_dir=temp_cache,
                    source_cache_dir=source,
                )
            self.assertEqual(html, original_html.decode("utf-8"))
            self.assertEqual(story_path.read_bytes(), original_html)
            self.assertFalse(temp_cache.exists())


if __name__ == "__main__":
    unittest.main()
