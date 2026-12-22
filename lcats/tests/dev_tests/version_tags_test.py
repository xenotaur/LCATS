"""Tests that only v release tags set the package version.

Each test runs setuptools_scm with the real pyproject.toml, inside a temporary
git repository. No tag is ever created in the LCATS repository.
"""

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

from lcats.utils import paths

ARCHIVE_TAG = "archive/10_gettenberg_qualification/runner-335855c0"


class VersionTagsTest(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = pathlib.Path(temporary.name)
        self.package = self.repo / "lcats"
        self.package.mkdir()
        shutil.copy(
            paths.find_pyproject_root(__file__) / "pyproject.toml", self.package
        )
        # Settings from the caller must not choose the repository or the version.
        self.env = {
            name: value
            for name, value in os.environ.items()
            if not name.startswith(("GIT_", "SETUPTOOLS_SCM_", "VCS_VERSIONING_"))
        }
        self.git("init", "-q")
        self.git("add", ".")
        self.commit("initial")
        self.git("tag", "v0.1.0")

    def git(self, *args):
        subprocess.run(
            ["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True
        )

    def commit(self, message):
        identity = ("-c", "user.name=Test", "-c", "user.email=test@example.com")
        self.git(
            *identity,
            *("-c", "commit.gpgsign=false"),
            *("commit", "-q", "--allow-empty", "-m", message),
        )

    def version(self):
        result = subprocess.run(
            [sys.executable, "-m", "setuptools_scm"],
            cwd=self.package,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_release_tag_sets_version(self):
        self.assertEqual(self.version(), "0.1.0")

    def test_archive_tags_on_later_commits_are_ignored(self):
        for tag in (ARCHIVE_TAG, "archive/x/v1.2-run"):
            self.commit(tag)
            self.git("tag", tag)
            with self.subTest(tag=tag):
                self.assertRegex(self.version(), r"^0\.1\.1\.dev[0-9]+\+")

    def test_newest_release_tag_wins_over_archive_tag_on_same_commit(self):
        self.commit("release")
        self.git("tag", ARCHIVE_TAG)
        self.git("tag", "v0.2.0")
        self.assertEqual(self.version(), "0.2.0")

    def test_release_tag_without_prefix_is_ignored(self):
        self.commit("mistyped release")
        self.git("tag", "0.9.0")
        self.assertRegex(self.version(), r"^0\.1\.1\.dev1\+")


if __name__ == "__main__":
    unittest.main()
