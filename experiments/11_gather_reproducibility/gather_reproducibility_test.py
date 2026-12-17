"""Tests for the gather-reproducibility runner and comparison (WI-PROMOTE-0135).

No network and no real gather: stories are built in temporary directories.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import compare  # noqa: E402
import run_gather  # noqa: E402


def _story(
    body="One two.", url="https://www.gutenberg.org/cache/epub/7/pg7.txt", **meta
):
    return {
        "name": "A",
        "body": body,
        "metadata": {"author": "X", "url": url, "year": 1900, "name": "a", **meta},
    }


def _bytes(story, indent=None):
    return json.dumps(story, indent=indent).encode("utf-8")


class ClassifyTest(unittest.TestCase):
    def test_equal_bytes_are_identical(self):
        self.assertEqual(
            {"outcome": "identical"}, compare.classify(_bytes({}), _bytes({}))
        )

    def test_reformatting_alone_is_serialization_only(self):
        result = compare.classify(_bytes(_story()), _bytes(_story(), indent=2))
        self.assertEqual(["serialization_only"], result["changes"])
        self.assertTrue(result["assessed_input_unchanged"])

    def test_added_provenance_leaves_assessed_input_unchanged(self):
        result = compare.classify(
            _bytes(_story()), _bytes(_story(gettenberg={"source_uri": "u"}))
        )
        self.assertEqual(["metadata_added:gettenberg"], result["changes"])
        self.assertTrue(result["assessed_input_unchanged"])
        self.assertNotIn("body", result)

    def test_changed_url_changes_assessed_input(self):
        result = compare.classify(_bytes(_story()), _bytes(_story(url="other")))
        self.assertEqual(["metadata:url"], result["changes"])
        self.assertFalse(result["assessed_input_unchanged"])

    def test_appended_body_text_is_named_with_lengths(self):
        result = compare.classify(_bytes(_story()), _bytes(_story("One two. More")))
        self.assertEqual(
            {"change": "text_appended", "assessed_length": 8, "new_length": 13},
            result["body"],
        )
        self.assertFalse(result["assessed_input_unchanged"])

    def test_body_change_kinds(self):
        cases = {
            "whitespace_only": ("a b", "a\nb"),
            "text_removed_at_end": ("a b", "a"),
            "text_prepended": ("b", "a b"),
            "text_removed_at_start": ("a b", "b"),
            "other": ("a b", "a c"),
        }
        for expected, (old, new) in cases.items():
            with self.subTest(expected):
                self.assertEqual(expected, compare.body_change(old, new))

    def test_ebook_id_from_both_url_shapes(self):
        for url in (
            "https://www.gutenberg.org/cache/epub/7/pg7.txt",
            "https://www.gutenberg.org/ebooks/7.txt.utf-8",
        ):
            self.assertEqual(7, compare.ebook_id(_story(url=url)))
        self.assertIsNone(compare.ebook_id(_story(url="file:x")))


class CompareTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name)
        self.corpora = self.root / "corpora"
        self.data = self.root / "data"
        self.logs = self.root / "logs" / "gather"
        self.logs.mkdir(parents=True)
        self.baseline = self.root / "baseline.jsonl"
        rows = []
        for number, slug in ((7, "kept"), (8, "renamed"), (9, "missed")):
            url = f"https://www.gutenberg.org/cache/epub/{number}/pg{number}.txt"
            payload = _bytes(_story(url=url))
            self._write(self.corpora, f"mass_quantities/{slug}", payload)
            rows.append(
                {
                    "lcats_id": f"mass_quantities/{slug}",
                    "story_content_hash": hashlib.sha256(payload).hexdigest(),
                }
            )
        self.baseline.write_text("".join(json.dumps(r) + "\n" for r in rows))

    def _write(self, root, lcats_id, payload):
        path = root / lcats_id / "story.json"
        path.parent.mkdir(parents=True)
        path.write_bytes(payload)

    def _compare(self):
        rows = compare.compare(self.data, self.logs, self.baseline, self.corpora)
        return {row["lcats_id"].split("/")[1]: row for row in rows}

    def test_identical_renamed_and_missing_with_cause(self):
        for slug, number, target in (("kept", 7, "kept"), ("renamed", 8, "eight")):
            url = f"https://www.gutenberg.org/cache/epub/{number}/pg{number}.txt"
            self._write(self.data, f"mass_quantities/{target}", _bytes(_story(url=url)))
        (self.logs.parent / "mass_quantities_ids.json").write_text(
            json.dumps({"9": {"exit_code": 2, "message": "Gathering failed: miss"}})
        )
        rows = self._compare()
        self.assertEqual("identical", rows["kept"]["outcome"])
        self.assertEqual("mass_quantities/eight", rows["renamed"]["renamed_to"])
        self.assertEqual("not_produced", rows["renamed"]["outcome"])
        self.assertEqual("Gathering failed: miss", rows["missed"]["cause"])

    def test_logged_refusal_is_the_cause(self):
        (self.logs / "mass_quantities_gather_run_log.jsonl").write_text(
            json.dumps(
                {"event": "story_cleanup_refused", "story": 9, "reason": "envelope"}
            )
            + "\n"
        )
        self.assertEqual(
            "cleanup_refused: envelope", self._compare()["missed"]["cause"]
        )

    def test_another_ebooks_abort_is_not_borrowed(self):
        (self.logs / "mass_quantities_gather_run_log.jsonl").write_text(
            json.dumps({"event": "run_aborted_unexpected", "error": "other"}) + "\n"
        )
        (self.logs.parent / "mass_quantities_ids.json").write_text("{}")
        self.assertEqual("unexplained", self._compare()["missed"]["cause"])

    def test_corpora_file_that_left_the_baseline_is_an_error(self):
        (self.corpora / "mass_quantities/kept/story.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "does not match the baseline"):
            self._compare()


class RunGatherTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = pathlib.Path(temp.name).resolve()

    def test_work_dir_must_be_outside_the_repository_and_cache(self):
        cache = self.root / "cache"
        cache.mkdir()
        for work in (run_gather._REPO_ROOT / "x", cache, cache / "x", self.root):
            with self.subTest(work=work), self.assertRaises(ValueError):
                run_gather.check_work_dir(work, cache)

    def test_work_dir_must_be_outside_any_checkout(self):
        (self.root / "other" / ".git").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "git checkout"):
            run_gather.check_work_dir(self.root / "other" / "data" / "w", None)

    def test_work_dir_must_be_empty(self):
        (self.root / "file").write_text("x")
        with self.assertRaisesRegex(ValueError, "not empty"):
            run_gather.check_work_dir(self.root, None)
        run_gather.check_work_dir(self.root / "new", None)

    def test_replay_is_offline_and_cold_is_not(self):
        replay = run_gather.one_ebook_command("replay", 7, self.root)
        cold = run_gather.gather_command("cold", "grimm", self.root)
        self.assertIn("--offline", replay)
        self.assertNotIn("--yes", replay)
        self.assertNotIn("--offline", cold)

    def test_early_stop_records_untried_ebooks_as_not_attempted(self):
        numbers = list(range(1, 9))
        failed = (2, "Gathering failed: down\n")
        with (
            mock.patch.object(run_gather, "baseline_ebook_ids", lambda: numbers),
            mock.patch.object(run_gather, "run_logged", lambda *args: failed),
        ):
            run_gather.gather_baseline_ebooks("cold", self.root, self.root, {})
        logs = self.root / "logs"
        results = json.loads((logs / "mass_quantities_ids.json").read_text())
        self.assertEqual([str(n) for n in numbers], list(results))
        self.assertEqual("Gathering failed: down", results["5"]["message"])
        for number in ("6", "7", "8"):
            self.assertIsNone(results[number]["exit_code"])
            self.assertIn("not attempted", results[number]["message"])
        by_story, _ = compare.load_log_causes(logs / "gather")
        self.assertIn("not attempted", by_story[8])

    def test_cold_without_network_permission_is_refused(self):
        with self.assertRaises(SystemExit):
            run_gather.main(["cold", "--work-dir", str(self.root / "w")])
        self.assertFalse((self.root / "w").exists())


if __name__ == "__main__":
    unittest.main()
