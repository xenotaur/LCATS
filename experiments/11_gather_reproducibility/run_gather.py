"""Gather the seven collections with seeded sidecars into an isolated work directory.

Two modes:

* ``replay``: copy an existing cache into ``<work>/cache`` and gather with
  ``--offline``. Uses no network.
* ``cold``: gather into an empty cache and data directory, as a release would.
  Downloads the Gutenberg catalog and books, so it requires ``--allow-network``.

Each collection is gathered by its own ``lcats gather`` process, so one failure
does not stop the others. ``mass_quantities`` is by default gathered one baseline
ebook per process (see ``gather_one_ebook.py``). Each process runs with the work directory as its cwd, so
run logs land in ``<work>/logs``; ``LCATS_DATA_DIR`` and ``--cache-dir`` point
inside it too. The work directory must be new or empty and outside the
repository. No retries are made.

Usage, from the repository root, with the LCATS environment's ``python``::

    python experiments/11_gather_reproducibility/run_gather.py replay \
        --work-dir <dir> --cache-source <path to the existing cache>

Writes ``<work>/gather_exit_codes.json`` and ``<work>/console_<collection>.log``.
Exit code 0 means the run finished, including one that stopped the
``mass_quantities`` pass early; look at the recorded codes.
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys

import compare

_HERE = pathlib.Path(__file__).resolve().parent
_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MAX_CONSECUTIVE_FAILURES = 5

COLLECTIONS = (
    "anderson",
    "chesterton",
    "grimm",
    "london",
    "lovecraft",
    "mass_quantities",
    "wodehouse",
)


def check_work_dir(work_dir: pathlib.Path, cache_source: pathlib.Path | None) -> None:
    """Refuse a work directory that could touch the repository or an existing tree.

    Raises:
        ValueError: If ``work_dir`` is inside the repository, inside or containing
            ``cache_source``, or already holds anything.
    """
    work = work_dir.resolve()
    protected = [_REPO_ROOT]
    if cache_source is not None:
        source = cache_source.resolve()
        protected.append(source)
        if work in source.parents:
            raise ValueError(f"work directory must not contain the cache: {work}")
    if any((parent / ".git").exists() for parent in (work, *work.parents)):
        raise ValueError(f"work directory must be outside any git checkout: {work}")
    for root in protected:
        if work == root or root in work.parents:
            raise ValueError(f"work directory must be outside {root}: {work}")
    if work.exists() and any(work.iterdir()):
        raise ValueError(f"work directory is not empty: {work}")


def gather_command(mode: str, collection: str, cache_dir: pathlib.Path) -> list[str]:
    """Return the ``lcats gather`` command for one collection."""
    command = [sys.executable, "-m", "lcats.cli", "gather", collection]
    command += ["--cache-dir", str(cache_dir)]
    command.append("--offline" if mode == "replay" else "--yes")
    return command


def baseline_ebook_ids() -> list[int]:
    """Return the ebook ids of the baseline ``mass_quantities`` stories."""
    ids = []
    for line in compare.BASELINE.read_text(encoding="utf-8").splitlines():
        lcats_id = json.loads(line)["lcats_id"]
        if lcats_id.startswith("mass_quantities/"):
            story = json.loads((compare.CORPORA / lcats_id / "story.json").read_bytes())
            ids.append(compare.ebook_id(story))
    return sorted(ids)


def one_ebook_command(mode: str, number: int, cache_dir: pathlib.Path) -> list[str]:
    """Return the command that gathers a single ``mass_quantities`` ebook."""
    command = [sys.executable, str(_HERE / "gather_one_ebook.py"), str(number)]
    command += ["--cache-dir", str(cache_dir)]
    command.append("--offline" if mode == "replay" else "--yes")
    return command


def run_logged(command, work: pathlib.Path, env, console_name: str):
    """Run one gather process, saving its console output; return (code, text)."""
    completed = subprocess.run(
        command,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    text = completed.stdout.decode("utf-8", errors="replace")
    with (work / console_name).open("a", encoding="utf-8") as console:
        console.write(text)
    return completed.returncode, text


def gather_baseline_ebooks(
    mode: str, work: pathlib.Path, cache_dir, env, extra_ids=()
) -> int:
    """Gather each baseline ebook alone; stop after repeated cold-run failures.

    Writes ``<work>/logs/mass_quantities_ids.json``. Returns the worst exit code.
    """
    results: dict[str, dict] = {}
    consecutive = 0
    worst = 0
    # Ascending, as the full run walks them, so an earlier id keeps a shared slug.
    ids = sorted(set(baseline_ebook_ids()) | set(extra_ids))
    for index, number in enumerate(ids):
        command = one_ebook_command(mode, number, cache_dir)
        code, text = run_logged(command, work, env, "console_mass_quantities.log")
        lines = [line for line in text.splitlines() if line.strip()]
        message = next(
            (line for line in lines if line.startswith("Gathering failed")),
            lines[-1] if lines else "",
        )
        results[str(number)] = {"exit_code": code, "message": message}
        worst = max(worst, code)
        # A cleanup refusal or 404 is one story; repeated aborts are the service.
        consecutive = consecutive + 1 if message.startswith("Gathering failed") else 0
        if mode == "cold" and consecutive >= MAX_CONSECUTIVE_FAILURES:
            print("stopping: repeated gather failures", file=sys.stderr)
            # Give each untried ebook its cause, so it is not left unexplained.
            reason = f"not attempted: run stopped after {consecutive} failures in a row"
            for skipped in ids[index + 1 :]:
                results[str(skipped)] = {"exit_code": None, "message": reason}
            break
    log_dir = work / "logs"
    log_dir.mkdir(exist_ok=True)
    (log_dir / "mass_quantities_ids.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8"
    )
    return worst


def main(argv: list[str] | None = None) -> int:
    """Prepare the work directory and gather each collection in turn."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=("replay", "cold"))
    parser.add_argument("--work-dir", type=pathlib.Path, required=True)
    parser.add_argument("--cache-source", type=pathlib.Path)
    parser.add_argument("--allow-network", action="store_true")
    parser.add_argument("--collections", nargs="+", default=list(COLLECTIONS))
    parser.add_argument(
        "--mass-quantities",
        choices=("baseline", "full"),
        default="baseline",
        help="baseline: only the assessed ebook ids, one process each (default); "
        "full: the whole 5492-id collection, as a release runs it.",
    )
    parser.add_argument(
        "--extra-ebooks",
        nargs="+",
        type=int,
        default=[],
        help="Other mass_quantities ids to gather with the baseline ids, such as "
        "an id that claims a baseline slug first (see slug_claims.py).",
    )
    args = parser.parse_args(argv)
    if args.mode == "replay" and args.cache_source is None:
        parser.error("replay needs --cache-source")
    if args.mode == "cold":
        if not args.allow_network:
            parser.error("cold downloads from the network; pass --allow-network")
        if args.cache_source is not None:
            parser.error("cold starts from an empty cache; drop --cache-source")
    try:
        check_work_dir(args.work_dir, args.cache_source)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    work = args.work_dir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    cache_dir = work / "cache"
    if args.mode == "replay":
        shutil.copytree(args.cache_source, cache_dir, symlinks=False)
    else:
        cache_dir.mkdir()
    env = dict(os.environ)
    env["LCATS_DATA_DIR"] = str(work / "data")
    env["LCATS_CACHE_DIR"] = str(cache_dir)
    env["PYTHONPATH"] = str(_REPO_ROOT / "lcats" / "src")

    codes = {}
    for collection in args.collections:
        if collection == "mass_quantities" and args.mass_quantities == "baseline":
            codes[collection] = gather_baseline_ebooks(
                args.mode, work, cache_dir, env, args.extra_ebooks
            )
        else:
            command = gather_command(args.mode, collection, cache_dir)
            codes[collection], _ = run_logged(
                command, work, env, f"console_{collection}.log"
            )
        print(f"{collection}: exit {codes[collection]}", flush=True)
    (work / "gather_exit_codes.json").write_text(
        json.dumps(codes, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
