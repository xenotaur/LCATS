"""Find full-run slug collisions that a one-id-at-a-time gather would not show.

``mass_quantities`` reuses an existing output with the same slug, so in a full
run the first id (in list order) to produce a slug owns it. For each baseline
story, this lists every id in the full list whose catalog title and author give
the same slug. No network; needs a ready catalog under ``--cache-dir``.

Usage, from the repository root, with ``PYTHONPATH=lcats/src``::

    python experiments/11_gather_reproducibility/slug_claims.py \
        --cache-dir <work>/cache --output <file.json>
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

import compare
from lcats import constants
from lcats.gatherers import gutenberg_source
from lcats.gatherers import main as gather_main
from lcats.gatherers import parser as gather_parser
from lcats.gatherers.mass_quantities import storymap
from lcats.utils import names


RENAMES = pathlib.Path(__file__).resolve().parent / "results" / "run_b_followup.jsonl"


def baseline_slugs() -> dict[str, int]:
    """Map each baseline ``mass_quantities`` slug, and each new slug a baseline
    story was renamed to, to the ebook id it was built from."""
    slugs = {}
    for line in compare.BASELINE.read_text(encoding="utf-8").splitlines():
        lcats_id = json.loads(line)["lcats_id"]
        collection, slug = lcats_id.split("/")
        if collection == "mass_quantities":
            story = json.loads((compare.CORPORA / lcats_id / "story.json").read_bytes())
            slugs[slug] = compare.ebook_id(story)
    for line in RENAMES.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if "renamed_to" in row:
            slugs[row["renamed_to"].split("/")[1]] = row["ebook_id"]
    return slugs


def find_claims(source, ids, slugs: dict[str, int]) -> dict[str, dict]:
    """List, per baseline slug, every id in ``ids`` order that maps to that slug."""
    claims: dict[str, list[int]] = {slug: [] for slug in slugs}
    for number in ids:
        metadata = source.metadata(number)
        if metadata is None or not metadata.titles or not metadata.authors:
            continue
        file_name = names.title_and_author_to_filename(
            metadata.titles[0],
            list(metadata.authors),
            ext=constants.FILE_SUFFIX,
            max_len=50,
        )
        slug = os.path.splitext(file_name)[0]
        if slug in claims:
            claims[slug].append(number)
    eligible = {
        slug: [
            number
            for number in claimants
            if gather_parser._metadata_rejection(source.metadata(number), number)
            is None
        ]
        for slug, claimants in claims.items()
    }
    return {
        slug: {
            "baseline_id": slugs[slug],
            "claimants": claimants,
            "eligible_claimants": eligible[slug],
        }
        for slug, claimants in sorted(claims.items())
    }


def main(argv: list[str] | None = None) -> int:
    """Write the claims and print the slugs not owned solely by the baseline id."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache-dir", type=pathlib.Path, required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args(argv)
    service, routes, policy = gather_main._services(
        args.cache_dir, None, None, None, None, (), True
    )
    service.prepare(approved=False)
    with service.manager.open() as catalog:
        source = gutenberg_source.GutenbergStorySource(
            catalog, service.store, routes=routes, policy=policy
        )
        claims = find_claims(source, storymap.SINGLE_STORIES, baseline_slugs())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(claims, indent=2) + "\n", encoding="utf-8")
    contested = {
        slug: row
        for slug, row in claims.items()
        if row["claimants"] != [row["baseline_id"]]
    }
    print(f"{len(claims)} baseline slugs, {len(contested)} not solely claimed")
    print(json.dumps(contested, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
