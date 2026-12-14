"""Run ``lcats gather mass_quantities`` for one ebook id.

``mass_quantities`` walks 5492 ids in one process and aborts at the first
operational failure, such as an offline cache miss. Running one id per process
gives every baseline story its own outcome. It uses the unchanged gather code;
only the in-memory id list of this process is replaced.

Usage (normally started by ``run_gather.py``)::

    python gather_one_ebook.py <ebook id> [lcats gather options...]
"""

from __future__ import annotations

import sys

from lcats import cli
from lcats.gatherers.mass_quantities import storymap


def main(argv: list[str]) -> None:
    """Restrict the id list to ``argv[0]`` and hand over to the CLI."""
    storymap.SINGLE_STORIES = [int(argv[0])]
    cli.main(["gather", "mass_quantities", *argv[1:]])


if __name__ == "__main__":
    main(sys.argv[1:])
