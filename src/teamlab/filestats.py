"""Report file counts and sizes grouped by file extension."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict


class FileStat(TypedDict):
    """Statistics for one extension group."""

    ext: str
    count: int
    bytes: int


class DuplicateGroup(TypedDict):
    """Statistics for one group of files with identical contents."""

    bytes: int
    count: int
    wasted: int
    sha256: str
    paths: list[str]


def format_size(num_bytes: int) -> str:
    """Format a non-negative byte count using binary units."""
    if num_bytes < 0:
        raise ValueError("num_bytes must be non-negative")

    units = ("B", "KB", "MB", "GB", "TB")
    value = float(num_bytes)
    unit_index = 0
    while value >= 1024 and unit_index < len(units) - 1:
        value /= 1024
        unit_index += 1

    if unit_index == 0:
        return f"{num_bytes} B"

    rounded = round(value, 1)
    if rounded >= 1024 and unit_index < len(units) - 1:
        value /= 1024
        unit_index += 1
    return f"{value:.1f} {units[unit_index]}"


def _normalize_extension(value: str, label: str) -> str:
    """Normalize one extension supplied to a filter; ``label`` names it in errors."""
    if not value or value == ".":
        raise ValueError(f"{label} extension must not be empty or just a dot")
    if value.lower() == "(none)":
        return "(none)"
    return value.lower() if value.startswith(".") else f".{value.lower()}"


def _is_selected(ext: str, included: set[str], excluded: set[str]) -> bool:
    """Apply both extension filters; an empty ``included`` accepts everything."""
    return ext not in excluded and (not included or ext in included)


def collect_stats(
    directory: str | os.PathLike[str],
    min_size: int = 0,
    exclude: Iterable[str] = (),
    only: Iterable[str] = (),
) -> list[FileStat]:
    """Recursively collect file counts and byte totals by extension.

    A non-empty ``only`` limits the result to those extensions; ``exclude`` wins
    when an extension is in both.
    """
    if min_size < 0:
        raise ValueError("min_size must be a non-negative integer")
    excluded = {_normalize_extension(value, "exclude") for value in exclude}
    included = {_normalize_extension(value, "only") for value in only}
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(root)
    if not root.is_dir():
        raise NotADirectoryError(root)
    grouped: dict[str, dict[str, int]] = {}
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [name for name in dirnames if not (Path(current) / name).is_symlink()]
        for filename in filenames:
            path = Path(current) / filename
            if path.is_symlink():
                continue
            ext = path.suffix.lower() or "(none)"
            if not _is_selected(ext, included, excluded):
                continue
            size = path.stat(follow_symlinks=False).st_size
            if size < min_size:
                continue
            group = grouped.setdefault(ext, {"count": 0, "bytes": 0})
            group["count"] += 1
            group["bytes"] += size

    return [
        {"ext": ext, "count": values["count"], "bytes": values["bytes"]}
        for ext, values in sorted(grouped.items(), key=lambda item: (-item[1]["bytes"], item[0]))
    ]


def find_duplicates(
    directory: str | os.PathLike[str],
    min_size: int = 0,
    exclude: Iterable[str] = (),
    only: Iterable[str] = (),
) -> list[DuplicateGroup]:
    """Find groups of files with identical contents below ``directory``.

    ``exclude`` and ``only`` filter extensions as in ``collect_stats``.
    """
    if min_size < 0:
        raise ValueError("min_size must be a non-negative integer")
    excluded = {_normalize_extension(value, "exclude") for value in exclude}
    included = {_normalize_extension(value, "only") for value in only}
    root = Path(directory)
    if not root.exists():
        raise FileNotFoundError(root)
    if not root.is_dir():
        raise NotADirectoryError(root)

    by_size: dict[int, list[tuple[Path, str]]] = {}
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [name for name in dirnames if not (Path(current) / name).is_symlink()]
        for filename in filenames:
            path = Path(current) / filename
            if path.is_symlink():
                continue
            ext = path.suffix.lower() or "(none)"
            if not _is_selected(ext, included, excluded):
                continue
            try:
                size = path.stat(follow_symlinks=False).st_size
            except OSError:
                relative = path.relative_to(root).as_posix()
                print(f"warning: cannot read: {relative}", file=sys.stderr)
                continue
            if size < min_size:
                continue
            relative = path.relative_to(root).as_posix()
            by_size.setdefault(size, []).append((path, relative))

    groups: dict[tuple[int, str], list[str]] = {}
    for size, candidates in by_size.items():
        if len(candidates) < 2:
            continue
        for path, relative in candidates:
            digest = hashlib.sha256()
            try:
                with path.open("rb") as file:
                    while chunk := file.read(1024 * 1024):
                        digest.update(chunk)
            except OSError:
                print(f"warning: cannot read: {relative}", file=sys.stderr)
                continue
            groups.setdefault((size, digest.hexdigest()), []).append(relative)

    result: list[DuplicateGroup] = []
    for (size, sha256), paths in groups.items():
        if len(paths) < 2:
            continue
        paths.sort()
        result.append(
            {
                "bytes": size,
                "count": len(paths),
                "wasted": size * (len(paths) - 1),
                "sha256": sha256,
                "paths": paths,
            }
        )
    return sorted(result, key=lambda group: (-group["wasted"], group["paths"][0]))


SORT_KEYS = ("size", "count", "ext")


def sort_stats(stats: list[FileStat], key: str = "size") -> list[FileStat]:
    """Return a new list of statistics sorted by size, count, or extension."""
    if key == "size":
        return sorted(stats, key=lambda item: (-item["bytes"], item["ext"]))
    if key == "count":
        return sorted(stats, key=lambda item: (-item["count"], item["ext"]))
    if key == "ext":
        return sorted(stats, key=lambda item: item["ext"])
    raise ValueError(f"sort key must be one of {', '.join(SORT_KEYS)}")


def apply_top(stats: list[FileStat], top: int | None) -> list[FileStat]:
    """Keep the largest ``top`` groups and combine the remainder."""
    if top is not None and top < 1:
        raise ValueError("top must be a positive integer")
    if top is None or top >= len(stats):
        return list(stats)
    selected = stats[:top]
    remainder = stats[top:]
    selected.append(
        {
            "ext": "(other)",
            "count": sum(item["count"] for item in remainder),
            "bytes": sum(item["bytes"] for item in remainder),
        }
    )
    return selected


def format_table(stats: list[FileStat], human: bool = False) -> str:
    """Format statistics as an aligned text table with a final total row."""
    rows = [
        (
            item["ext"],
            str(item["count"]),
            format_size(item["bytes"]) if human else str(item["bytes"]),
        )
        for item in stats
    ]
    total_count = sum(item["count"] for item in stats)
    total_bytes = sum(item["bytes"] for item in stats)
    total_size = format_size(total_bytes) if human else str(total_bytes)
    rows.append(("Total", str(total_count), total_size))
    ext_width = max(len("Extension"), *(len(row[0]) for row in rows))
    count_width = max(len("Count"), *(len(row[1]) for row in rows))
    bytes_width = max(len("Bytes"), *(len(row[2]) for row in rows))
    lines = [
        f"{'Extension':<{ext_width}}  {'Count':>{count_width}}  {'Bytes':>{bytes_width}}",
        f"{'-' * ext_width}  {'-' * count_width}  {'-' * bytes_width}",
    ]
    lines.extend(
        f"{ext:<{ext_width}}  {count:>{count_width}}  {size:>{bytes_width}}"
        for ext, count, size in rows
    )
    return "\n".join(lines)


def format_duplicates(groups: list[DuplicateGroup], human: bool = False) -> str:
    """Format duplicate groups and their total wasted space."""
    blocks = []
    for group in groups:
        size = format_size(group["bytes"]) if human else f"{group['bytes']} bytes"
        block = [
            f"{group['count']} files, {size} each, sha256 {group['sha256'][:12]}",
            *(f"  {path}" for path in group["paths"]),
        ]
        blocks.append("\n".join(block))
    total_wasted = sum(group["wasted"] for group in groups)
    if human:
        summary = f"Duplicate groups: {len(groups)}, wasted: {format_size(total_wasted)}"
    else:
        summary = f"Duplicate groups: {len(groups)}, wasted bytes: {total_wasted}"
    return "\n\n".join(blocks + [summary])


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be a non-negative integer")
    return number


def _exclude_extension(value: str) -> str:
    try:
        return _normalize_extension(value, "exclude")
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def _only_extension(value: str) -> str:
    try:
        return _normalize_extension(value, "only")
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--top", type=_positive_int)
    parser.add_argument("--min-size", type=_non_negative_int, default=0)
    parser.add_argument("--exclude", type=_exclude_extension, action="append", default=[])
    parser.add_argument(
        "--ext", type=_only_extension, action="append", default=[], dest="only", metavar="EXT"
    )
    parser.add_argument("--sort", choices=SORT_KEYS)
    parser.add_argument("--duplicates", action="store_true")
    parser.add_argument("--human", action="store_true")
    args = parser.parse_args(argv)

    if args.duplicates and args.top is not None:
        parser.error("--duplicates cannot be used with --top")
    if args.duplicates and args.sort is not None:
        parser.error("--duplicates cannot be used with --sort")

    if not args.directory.exists():
        print(f"error: path does not exist: {args.directory}", file=sys.stderr)
        return 2
    if not args.directory.is_dir():
        print(f"error: not a directory: {args.directory}", file=sys.stderr)
        return 2

    if args.duplicates:
        groups = find_duplicates(
            args.directory, min_size=args.min_size, exclude=args.exclude, only=args.only
        )
        if args.as_json:
            print(
                json.dumps(
                    {
                        "groups": groups,
                        "total_groups": len(groups),
                        "total_wasted": sum(group["wasted"] for group in groups),
                    },
                    ensure_ascii=False,
                )
            )
        else:
            print(format_duplicates(groups, human=args.human))
        return 0

    stats = apply_top(
        sort_stats(
            collect_stats(
                args.directory, min_size=args.min_size, exclude=args.exclude, only=args.only
            ),
            key=args.sort or "size",
        ),
        args.top,
    )
    if args.as_json:
        print(json.dumps(stats, ensure_ascii=False))
    else:
        print(format_table(stats, human=args.human))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
