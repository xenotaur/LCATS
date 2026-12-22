"""Run genre.py against a small local catalog and corpus, without network.

Run from this folder: python -m unittest genre_test
"""

import bz2
import io
import json
import pathlib
import subprocess
import sys
import tarfile
import tempfile
import unittest

from lcats.gettenberg import ingestion
from lcats.gettenberg import rdf

SCRIPT = pathlib.Path(__file__).resolve().parent / "genre.py"

RECORD = (
    f'<rdf:RDF xmlns:rdf="{rdf.RDF}" xmlns:pg="{rdf.PG}" xmlns:dc="{rdf.DC}" '
    'xml:base="https://www.gutenberg.org/">'
    '<pg:ebook rdf:about="ebooks/84"><dc:title>Fixture</dc:title></pg:ebook>'
    "</rdf:RDF>"
).encode()


def build_archive(path):
    """Write a one-record catalog archive in the format ingestion expects."""
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        member = tarfile.TarInfo("pg84.rdf")
        member.size = len(RECORD)
        archive.addfile(member, io.BytesIO(RECORD))
    path.write_bytes(bz2.compress(stream.getvalue()))


class GenreScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.directory.cleanup)
        root = pathlib.Path(cls.directory.name)
        archive = root / "source.tar.bz2"
        build_archive(archive)
        cls.database = root / "catalog.sqlite"
        ingestion.build_catalog(archive, cls.database)

    def test_genre_script_uses_an_explicit_catalog_and_corpus(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            database = self.database
            bucket = root / "corpus/example/story"
            bucket.mkdir(parents=True)
            (bucket / "story.json").write_text(
                json.dumps(
                    {
                        "name": "Fixture",
                        "body": "Fixture",
                        "metadata": {"url": "https://www.gutenberg.org/ebooks/84"},
                    }
                )
            )
            process = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT),
                    str(database),
                    str(root / "corpus"),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(sum(json.loads(process.stdout).values()), 1)

    def test_genre_script_rejects_invalid_roots_but_accepts_empty_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            ordinary_file = root / "not-a-directory"
            ordinary_file.write_text("fixture")
            for path in (root / "missing", ordinary_file, root):
                with self.subTest(path=path.name):
                    process = subprocess.run(
                        [
                            sys.executable,
                            str(SCRIPT),
                            str(self.database),
                            str(path),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if path == root:
                        self.assertEqual(process.returncode, 0, process.stderr)
                        self.assertEqual(json.loads(process.stdout), {})
                    else:
                        self.assertEqual(process.returncode, 2)
                        self.assertEqual(process.stdout, "")
                        self.assertIn(
                            "corpus root must be an existing directory", process.stderr
                        )


if __name__ == "__main__":
    unittest.main()
