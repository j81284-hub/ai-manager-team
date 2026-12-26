"""Report file counts and sizes grouped by file extension."""

from __future__ import annotations

import argparse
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


def _normalize_exclude(value: str) -> str:
    """Normalize one extension supplied to the exclusion filter."""
    if not value or value == ".":
        raise ValueError("exclude extension must not be empty or just a dot")
    if value.lower() == "(none)":
        return "(none)"
    return value.lower() if value.startswith(".") else f".{value.lower()}"


def collect_stats(
    directory: str | os.PathLike[str],
    min_size: int = 0,
    exclude: Iterable[str] = (),
) -> list[FileStat]:
    """Recursively collect file counts and byte totals by extension."""
    if min_size < 0:
        raise ValueError("min_size must be a non-negative integer")
    excluded = {_normalize_exclude(value) for value in exclude}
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
            if ext in excluded:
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
        return _normalize_exclude(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--top", type=_positive_int)
    parser.add_argument("--min-size", type=_non_negative_int, default=0)
    parser.add_argument("--exclude", type=_exclude_extension, action="append", default=[])
    parser.add_argument("--sort", choices=SORT_KEYS, default="size")
    parser.add_argument("--human", action="store_true")
    args = parser.parse_args(argv)

    if not args.directory.exists():
        print(f"error: path does not exist: {args.directory}", file=sys.stderr)
        return 2
    if not args.directory.is_dir():
        print(f"error: not a directory: {args.directory}", file=sys.stderr)
        return 2

    stats = apply_top(
        sort_stats(
            collect_stats(args.directory, min_size=args.min_size, exclude=args.exclude),
            key=args.sort,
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
