"""Compare a gathered data root with the stories the genre sidecars were assessed on.

For each of the baseline stories, the assessed bytes are the tracked
``corpora/<collection>/<story>/story.json`` (verified against the baseline hash
before use). The regenerated file is ``<data root>/<collection>/<story>/story.json``.
Each story is ``identical``, ``differs`` or ``not_produced``; a difference is
broken down by what changed, and a missing story is given the cause the gather
run logged.

Usage, from the repository root (read-only except for ``--output``)::

    python experiments/11_gather_reproducibility/compare.py \
        --data-root <work>/data --log-dir <work>/logs/gather --output <file.jsonl>

No network access. Exit code 0 means the comparison ran, whatever it found; 2
means an input was unusable (for example a corpora file that does not match the
baseline, which would make every verdict about it wrong).
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import pathlib
import re
import sys
from typing import Any

_REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
BASELINE = (
    _REPO_ROOT
    / "experiments"
    / "05_metadata_genre_prefilter"
    / "results"
    / "full_scan"
    / "story_hash_baseline.jsonl"
)
CORPORA = _REPO_ROOT / "corpora"

# What the sidecar's model assessment read, per the WI-PROMOTE-0118 analysis.
ASSESSED_METADATA = ("author", "url")

_EBOOK_URL = re.compile(r"/(?:epub|ebooks)/(\d+)")


def sha256_bytes(data: bytes) -> str:
    """Return the sha256 hex digest of ``data``."""
    return hashlib.sha256(data).hexdigest()


def ebook_id(story: dict[str, Any]) -> int | None:
    """Return the Gutenberg ebook id named by the story's metadata url, if any."""
    match = _EBOOK_URL.search(str(story.get("metadata", {}).get("url", "")))
    return int(match.group(1)) if match else None


def body_change(old: str, new: str) -> str:
    """Name the way ``new`` differs from ``old``; ``old != new`` is assumed."""
    if old.split() == new.split():
        return "whitespace_only"
    if new.startswith(old):
        return "text_appended"
    if old.startswith(new):
        return "text_removed_at_end"
    if new.endswith(old):
        return "text_prepended"
    if old.endswith(new):
        return "text_removed_at_start"
    if new.rstrip().startswith(old.rstrip()):
        return "text_appended"
    return "other"


def classify(old_bytes: bytes, new_bytes: bytes) -> dict[str, Any]:
    """Describe how a regenerated story differs from the assessed one.

    Returns ``outcome`` (``identical`` or ``differs``) and, for a difference,
    ``changes`` (sorted labels), ``assessed_input_unchanged`` (body and the
    assessed metadata are equal) and, when the body changed, the lengths and the
    kind of body change.
    """
    if old_bytes == new_bytes:
        return {"outcome": "identical"}
    old, new = json.loads(old_bytes), json.loads(new_bytes)
    changes: list[str] = []
    result: dict[str, Any] = {"outcome": "differs"}
    for key in sorted(set(old) | set(new)):
        if key == "metadata":
            continue
        if key not in new:
            changes.append(f"removed:{key}")
        elif key not in old:
            changes.append(f"added:{key}")
        elif old[key] != new[key]:
            changes.append(key)
    old_meta, new_meta = old.get("metadata", {}), new.get("metadata", {})
    for key in sorted(set(old_meta) | set(new_meta)):
        if key not in new_meta:
            changes.append(f"metadata_removed:{key}")
        elif key not in old_meta:
            changes.append(f"metadata_added:{key}")
        elif old_meta[key] != new_meta[key]:
            changes.append(f"metadata:{key}")
    if old == new:
        changes.append("serialization_only")
    old_body, new_body = old.get("body", ""), new.get("body", "")
    if old_body != new_body:
        result["body"] = {
            "change": body_change(old_body, new_body),
            "assessed_length": len(old_body),
            "new_length": len(new_body),
        }
    result["changes"] = sorted(changes)
    result["assessed_input_unchanged"] = old_body == new_body and all(
        old_meta.get(key) == new_meta.get(key) for key in ASSESSED_METADATA
    )
    return result


def load_log_causes(log_dir: pathlib.Path) -> tuple[dict[Any, str], dict[str, str]]:
    """Read gather run logs.

    Returns ``(by_story, aborted)``: causes keyed by ebook id (or story name), and
    abort messages keyed by log file name.
    """
    by_story: dict[Any, str] = {}
    aborted: dict[str, str] = {}
    for path in sorted(log_dir.glob("*_gather_run_log.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            name = event.get("event", "")
            if name == "story_cleanup_refused":
                by_story[event["story"]] = f"cleanup_refused: {event.get('reason')}"
            elif name == "story_source_unavailable":
                by_story[event["story"]] = f"source_unavailable: {event.get('reason')}"
            elif name == "story_failed":
                by_story[event["story"]] = "story_failed"
            elif name.startswith("run_aborted"):
                detail = event.get("error") or event.get("reason") or ""
                aborted[path.name] = f"{name}: {detail}"
    ids_path = log_dir.parent / "mass_quantities_ids.json"
    if ids_path.is_file():
        # One process per ebook shares one log, so an abort in it belongs to one
        # ebook only; each ebook's own result is used instead.
        aborted.pop("mass_quantities_gather_run_log.jsonl", None)
        for number, result in json.loads(ids_path.read_text("utf-8")).items():
            if result["exit_code"] != 0:
                by_story.setdefault(int(number), result["message"])
    return by_story, aborted


def _produced_by_ebook(data_root: pathlib.Path) -> dict[int, str]:
    """Map ebook id to produced ``mass_quantities`` id, to spot renamed stories."""
    produced: dict[int, str] = {}
    for path in sorted((data_root / "mass_quantities").glob("*/story.json")):
        number = ebook_id(json.loads(path.read_bytes()))
        if number is not None:
            produced[number] = f"mass_quantities/{path.parent.name}"
    return produced


def compare(
    data_root: pathlib.Path,
    log_dir: pathlib.Path | None,
    baseline: pathlib.Path = BASELINE,
    corpora: pathlib.Path = CORPORA,
) -> list[dict[str, Any]]:
    """Return one result row per baseline story.

    Raises:
        ValueError: If an assessed corpora file does not match its baseline hash.
        OSError: If an input cannot be read.
    """
    by_story, aborted = load_log_causes(log_dir) if log_dir else ({}, {})
    by_ebook = _produced_by_ebook(data_root)
    rows = []
    for line in baseline.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        entry = json.loads(line)
        lcats_id = entry["lcats_id"]
        collection, slug = lcats_id.split("/")
        old_bytes = (corpora / lcats_id / "story.json").read_bytes()
        if sha256_bytes(old_bytes) != entry["story_content_hash"]:
            raise ValueError(f"corpora story does not match the baseline: {lcats_id}")
        old = json.loads(old_bytes)
        number = ebook_id(old) if collection == "mass_quantities" else None
        row: dict[str, Any] = {
            "lcats_id": lcats_id,
            "ebook_id": number,
            "assessed_sha256": entry["story_content_hash"],
            "assessed_url": old.get("metadata", {}).get("url"),
        }
        new_path = data_root / lcats_id / "story.json"
        if new_path.is_file():
            new_bytes = new_path.read_bytes()
            new = json.loads(new_bytes)
            row["new_sha256"] = sha256_bytes(new_bytes)
            row["new_url"] = new.get("metadata", {}).get("url")
            source = new.get("metadata", {}).get("gettenberg")
            if source is not None:
                row["source_identity"] = source
            row.update(classify(old_bytes, new_bytes))
        else:
            row["outcome"] = "not_produced"
            if number in by_ebook:
                other = by_ebook[number]
                row["cause"] = f"produced under another id: {other}"
                renamed = (data_root / other / "story.json").read_bytes()
                row["renamed_to"] = other
                row["renamed_comparison"] = classify(old_bytes, renamed)
                row["renamed_url"] = json.loads(renamed)["metadata"].get("url")
            else:
                log_name = f"{collection}_gather_run_log.jsonl"
                row["cause"] = (
                    by_story.get(number)
                    or (number is None and by_story.get(slug))
                    or aborted.get(log_name)
                    or "unexplained"
                )
        rows.append(row)
    return rows


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Count outcomes and difference labels per collection."""
    summary: dict[str, Any] = {}
    for row in rows:
        collection = row["lcats_id"].split("/")[0]
        counts = summary.setdefault(collection, collections.Counter())
        counts["total"] += 1
        counts[row["outcome"]] += 1
        for label in row.get("changes", []):
            counts[f"change {label}"] += 1
        if "body" in row:
            counts[f"body {row['body']['change']}"] += 1
        if row.get("assessed_input_unchanged"):
            counts["assessed_input_unchanged"] += 1
    return {name: dict(sorted(counts.items())) for name, counts in summary.items()}


def main(argv: list[str] | None = None) -> int:
    """Run the comparison and write JSONL rows; print the per-collection summary."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-root", type=pathlib.Path, required=True)
    parser.add_argument("--log-dir", type=pathlib.Path)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    args = parser.parse_args(argv)
    try:
        rows = compare(args.data_root, args.log_dir)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
    print(json.dumps(summarize(rows), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
