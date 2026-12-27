import json
import subprocess
import sys
from pathlib import Path

import pytest

from teamlab.filestats import (
    apply_top,
    collect_stats,
    find_duplicates,
    format_size,
    main,
    sort_stats,
)


@pytest.mark.parametrize(
    ("num_bytes", "expected"),
    [
        (0, "0 B"),
        (1023, "1023 B"),
        (1024, "1.0 KB"),
        (1536, "1.5 KB"),
        (1048575, "1.0 MB"),
        (1048576, "1.0 MB"),
    ],
)
def test_format_size_uses_binary_units_and_promotes_rounded_values(num_bytes, expected):
    assert format_size(num_bytes) == expected


def test_format_size_rejects_negative_values():
    with pytest.raises(ValueError, match="non-negative"):
        format_size(-1)


def make_tree(tmp_path):
    (tmp_path / "a.TXT").write_bytes(b"123")
    (tmp_path / "b.txt").write_bytes(b"12345")
    (tmp_path / "README").write_bytes(b"12")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "data.csv").write_bytes(b"1234567")
    return tmp_path


def test_collect_stats_groups_case_insensitively_and_recursively(tmp_path):
    stats = collect_stats(make_tree(tmp_path))

    assert stats == [
        {"ext": ".txt", "count": 2, "bytes": 8},
        {"ext": ".csv", "count": 1, "bytes": 7},
        {"ext": "(none)", "count": 1, "bytes": 2},
    ]


def test_collect_stats_ignores_file_and_directory_symlinks(tmp_path):
    target = tmp_path / "target.txt"
    target.write_bytes(b"target")
    try:
        (tmp_path / "linked.txt").symlink_to(target)
        (tmp_path / "linked-dir").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are unavailable")

    assert collect_stats(tmp_path) == [{"ext": ".txt", "count": 1, "bytes": 6}]


def test_top_combines_remaining_groups(tmp_path):
    (tmp_path / "a.one").write_bytes(b"12345")
    (tmp_path / "b.two").write_bytes(b"123")
    (tmp_path / "c.three").write_bytes(b"1")

    assert apply_top(collect_stats(tmp_path), 1) == [
        {"ext": ".one", "count": 1, "bytes": 5},
        {"ext": "(other)", "count": 2, "bytes": 4},
    ]


def test_text_output_is_aligned_and_ends_with_total(tmp_path, capsys):
    (tmp_path / "a.long").write_bytes(b"12345")
    (tmp_path / "b.x").write_bytes(b"123")
    (tmp_path / "README").write_bytes(b"12")

    assert main([str(tmp_path)]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert lines[2].startswith(".long")
    assert lines[3].startswith(".x")
    assert lines[4].startswith("(none)")
    assert [len(line) for line in lines[2:]] == [len(lines[2])] * 4
    assert lines[-1].split() == ["Total", "3", "10"]


def test_json_output_is_an_array_of_groups(tmp_path, capsys):
    (tmp_path / "a.txt").write_bytes(b"123")

    assert main([str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [{"ext": ".txt", "count": 1, "bytes": 3}]


def test_human_output_formats_sizes_and_keeps_rows_aligned(tmp_path, capsys):
    (tmp_path / "small.txt").write_bytes(b"x" * 512)
    (tmp_path / "large.bin").write_bytes(b"x" * 1536)

    assert main([str(tmp_path), "--human"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()

    assert lines[2].endswith("1.5 KB")
    assert lines[3].endswith("512 B")
    assert lines[4].endswith("2.0 KB")
    assert [len(line) for line in lines] == [len(lines[0])] * len(lines)


def test_human_json_output_is_identical_to_json_output(tmp_path, capsys):
    (tmp_path / "a.txt").write_bytes(b"1234")

    assert main([str(tmp_path), "--json"]) == 0
    normal = capsys.readouterr().out
    assert main([str(tmp_path), "--json", "--human"]) == 0
    assert capsys.readouterr().out == normal


def test_invalid_path_returns_2_and_writes_stderr(tmp_path, capsys):
    missing = tmp_path / "missing"

    assert main([str(missing)]) == 2
    captured = capsys.readouterr()
    assert "does not exist" in captured.err
    assert captured.out == ""

    file_path = tmp_path / "file.txt"
    file_path.write_bytes(b"data")
    assert main([str(file_path)]) == 2
    captured = capsys.readouterr()
    assert "not a directory" in captured.err
    assert captured.out == ""


def test_cli_runs_as_module(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"12345")
    (tmp_path / "b.md").write_bytes(b"123")
    (tmp_path / "c").write_bytes(b"1")
    result = subprocess.run(
        [sys.executable, "-m", "teamlab.filestats", str(tmp_path), "--json", "--top", "1"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert json.loads(result.stdout) == [
        {"ext": ".txt", "count": 1, "bytes": 5},
        {"ext": "(other)", "count": 2, "bytes": 4},
    ]

    invalid = subprocess.run(
        [sys.executable, "-m", "teamlab.filestats", str(tmp_path), "--top", "0"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert invalid.returncode == 2
    assert "positive integer" in invalid.stderr


def test_apply_top_rejects_non_positive_values_and_copies_unchanged_stats():
    stats = [{"ext": ".txt", "count": 1, "bytes": 1}]

    with pytest.raises(ValueError, match="positive integer"):
        apply_top(stats, 0)
    with pytest.raises(ValueError, match="positive integer"):
        apply_top(stats, -1)
    assert apply_top(stats, 2) == stats
    assert apply_top(stats, 2) is not stats


def test_collect_stats_rejects_missing_path_and_regular_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        collect_stats(tmp_path / "missing")

    file_path = tmp_path / "file.txt"
    file_path.write_bytes(b"data")
    with pytest.raises(NotADirectoryError):
        collect_stats(file_path)


def test_collect_stats_filters_by_min_size_boundary(tmp_path):
    (tmp_path / "empty.bin").write_bytes(b"")
    (tmp_path / "below.txt").write_bytes(b"1234")
    (tmp_path / "equal.txt").write_bytes(b"12345")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "above.csv").write_bytes(b"123456")

    assert collect_stats(tmp_path, min_size=5) == [
        {"ext": ".csv", "count": 1, "bytes": 6},
        {"ext": ".txt", "count": 1, "bytes": 5},
    ]
    assert collect_stats(tmp_path, min_size=0) == collect_stats(tmp_path)


def test_collect_stats_rejects_negative_min_size(tmp_path):
    with pytest.raises(ValueError, match="non-negative integer"):
        collect_stats(tmp_path, min_size=-1)


def test_collect_stats_excludes_normalized_extensions(tmp_path):
    (tmp_path / "a.log").write_bytes(b"123")
    (tmp_path / "B.Log").write_bytes(b"12345")
    (tmp_path / "keep.txt").write_bytes(b"1234567")

    assert collect_stats(tmp_path, exclude=("LOG",)) == [{"ext": ".txt", "count": 1, "bytes": 7}]


def test_collect_stats_excludes_no_extension_files(tmp_path):
    (tmp_path / "README").write_bytes(b"12")
    (tmp_path / "keep.txt").write_bytes(b"123")

    assert collect_stats(tmp_path, exclude=("(none)",)) == [{"ext": ".txt", "count": 1, "bytes": 3}]


def test_collect_stats_excludes_before_min_size_and_top(tmp_path):
    (tmp_path / "skip.log").write_bytes(b"123456789")
    (tmp_path / "small.txt").write_bytes(b"1234")
    (tmp_path / "big.csv").write_bytes(b"123456")

    assert collect_stats(tmp_path, min_size=5, exclude=("log",)) == [
        {"ext": ".csv", "count": 1, "bytes": 6}
    ]
    assert apply_top(collect_stats(tmp_path, exclude=("log",)), 1) == [
        {"ext": ".csv", "count": 1, "bytes": 6},
        {"ext": "(other)", "count": 1, "bytes": 4},
    ]


@pytest.mark.parametrize("bad_value", ["", "."])
def test_collect_stats_rejects_empty_exclude_extension(tmp_path, bad_value):
    with pytest.raises(ValueError, match="empty or just a dot"):
        collect_stats(tmp_path, exclude=(bad_value,))


def test_cli_exclude_supports_repeated_values_and_json(tmp_path, capsys):
    (tmp_path / "skip.log").write_bytes(b"123")
    (tmp_path / "skip.tmp").write_bytes(b"1234")
    (tmp_path / "keep.txt").write_bytes(b"12345")

    assert main([str(tmp_path), "--exclude", ".LOG", "--exclude", "tmp", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [{"ext": ".txt", "count": 1, "bytes": 5}]


@pytest.mark.parametrize("bad_value", ["", "."])
def test_cli_exclude_rejects_empty_extension(tmp_path, bad_value):
    result = subprocess.run(
        [sys.executable, "-m", "teamlab.filestats", str(tmp_path), "--exclude", bad_value],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert "empty or just a dot" in result.stderr


def test_cli_min_size_zero_matches_default(tmp_path, capsys):
    (tmp_path / "empty").write_bytes(b"")
    (tmp_path / "a.txt").write_bytes(b"123")

    assert main([str(tmp_path)]) == 0
    default_text = capsys.readouterr().out
    assert main([str(tmp_path), "--min-size", "0"]) == 0
    zero_text = capsys.readouterr().out
    assert zero_text == default_text

    assert main([str(tmp_path), "--json"]) == 0
    default_json = capsys.readouterr().out
    assert main([str(tmp_path), "--json", "--min-size", "0"]) == 0
    zero_json = capsys.readouterr().out
    assert zero_json == default_json


def test_cli_min_size_filters_before_total_sort_and_top(tmp_path, capsys):
    for index in range(5):
        (tmp_path / f"small-{index}.small").write_bytes(b"12")
    (tmp_path / "boundary-below.tiny").write_bytes(b"1234")
    (tmp_path / "mid.mid").write_bytes(b"12345")
    (tmp_path / "big.big").write_bytes(b"123456")

    assert main([str(tmp_path), "--min-size", "5"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert lines[2].split() == [".big", "1", "6"]
    assert lines[3].split() == [".mid", "1", "5"]
    assert lines[4].split() == ["Total", "2", "11"]

    assert main([str(tmp_path), "--min-size", "5", "--top", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"ext": ".big", "count": 1, "bytes": 6},
        {"ext": "(other)", "count": 1, "bytes": 5},
    ]


def test_cli_min_size_empty_after_filtering(tmp_path, capsys):
    (tmp_path / "a.txt").write_bytes(b"123")

    assert main([str(tmp_path), "--min-size", "4"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert len(lines) == 3
    assert lines[0].split() == ["Extension", "Count", "Bytes"]
    assert lines[-1].split() == ["Total", "0", "0"]

    assert main([str(tmp_path), "--min-size", "4", "--json"]) == 0
    assert capsys.readouterr().out.strip() == "[]"


@pytest.mark.parametrize(
    ("bad_value", "expected_message"),
    [
        ("-1", "non-negative integer"),
        ("abc", "invalid"),
        ("1.5", "invalid"),
    ],
)
def test_cli_min_size_rejects_invalid_values(tmp_path, bad_value, expected_message):
    result = subprocess.run(
        [sys.executable, "-m", "teamlab.filestats", str(tmp_path), "--min-size", bad_value],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert expected_message in result.stderr


def make_sort_tree(tmp_path):
    # .big: 1 file, 20 bytes
    (tmp_path / "one.big").write_bytes(b"x" * 20)
    # .b: 2 files, 12 bytes (same count as .a, larger bytes than .a)
    (tmp_path / "b1.b").write_bytes(b"x" * 6)
    (tmp_path / "b2.b").write_bytes(b"x" * 6)
    # .a: 2 files, 4 bytes (same count as .b, smaller bytes than .b)
    (tmp_path / "a1.a").write_bytes(b"x" * 2)
    (tmp_path / "a2.a").write_bytes(b"x" * 2)
    # .many: 3 files, 3 bytes (highest count, smallest bytes)
    (tmp_path / "m1.many").write_bytes(b"x")
    (tmp_path / "m2.many").write_bytes(b"x")
    (tmp_path / "m3.many").write_bytes(b"x")
    return tmp_path


def test_sort_stats_modes_and_immutability(tmp_path):
    stats = collect_stats(make_sort_tree(tmp_path))
    original = list(stats)

    # collect_stats order remains bytes descending, tie by ext ascending
    assert stats == [
        {"ext": ".big", "count": 1, "bytes": 20},
        {"ext": ".b", "count": 2, "bytes": 12},
        {"ext": ".a", "count": 2, "bytes": 4},
        {"ext": ".many", "count": 3, "bytes": 3},
    ]

    by_default = sort_stats(stats)
    assert by_default == stats
    assert by_default is not stats

    by_count = sort_stats(stats, key="count")
    assert by_count is not stats
    assert by_count == [
        {"ext": ".many", "count": 3, "bytes": 3},
        {"ext": ".a", "count": 2, "bytes": 4},
        {"ext": ".b", "count": 2, "bytes": 12},
        {"ext": ".big", "count": 1, "bytes": 20},
    ]

    by_ext = sort_stats(stats, key="ext")
    assert by_ext is not stats
    assert by_ext == [
        {"ext": ".a", "count": 2, "bytes": 4},
        {"ext": ".b", "count": 2, "bytes": 12},
        {"ext": ".big", "count": 1, "bytes": 20},
        {"ext": ".many", "count": 3, "bytes": 3},
    ]

    # Input list is never mutated
    assert stats == original

    # Tie-breaker for size sort: equal bytes ordered by ext ascending
    tie_dir = tmp_path / "size_ties"
    tie_dir.mkdir()
    (tie_dir / "z.z").write_bytes(b"1234")
    (tie_dir / "a.a").write_bytes(b"1234")
    tie_stats = [{"ext": ".z", "count": 1, "bytes": 4}, {"ext": ".a", "count": 1, "bytes": 4}]
    assert sort_stats(tie_stats, key="size") == [
        {"ext": ".a", "count": 1, "bytes": 4},
        {"ext": ".z", "count": 1, "bytes": 4},
    ]
    assert collect_stats(tie_dir) == [
        {"ext": ".a", "count": 1, "bytes": 4},
        {"ext": ".z", "count": 1, "bytes": 4},
    ]


@pytest.mark.parametrize("bad_key", ["name", "SIZE", "", "bytes"])
def test_sort_stats_rejects_invalid_key(tmp_path, bad_key):
    stats = collect_stats(make_sort_tree(tmp_path))

    with pytest.raises(ValueError, match="sort key must be one of"):
        sort_stats(stats, key=bad_key)


def test_cli_sort_default_matches_explicit_size(tmp_path, capsys):
    root = make_sort_tree(tmp_path)

    assert main([str(root)]) == 0
    default_text = capsys.readouterr().out
    assert main([str(root), "--sort", "size"]) == 0
    size_text = capsys.readouterr().out
    assert size_text == default_text

    assert main([str(root), "--json"]) == 0
    default_json = capsys.readouterr().out
    assert main([str(root), "--json", "--sort", "size"]) == 0
    size_json = capsys.readouterr().out
    assert size_json == default_json


def test_cli_sort_size_ties_by_ext(tmp_path, capsys):
    (tmp_path / "f.zeta").write_bytes(b"1234")
    (tmp_path / "f.alpha").write_bytes(b"1234")
    (tmp_path / "f.big").write_bytes(b"123456")

    assert main([str(tmp_path), "--sort", "size", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"ext": ".big", "count": 1, "bytes": 6},
        {"ext": ".alpha", "count": 1, "bytes": 4},
        {"ext": ".zeta", "count": 1, "bytes": 4},
    ]


def test_cli_sort_count_ties_by_ext_even_when_bytes_differ(tmp_path, capsys):
    # .a has 2 files / 4 bytes; .b has 2 files / 12 bytes -> .a must come before .b
    root = make_sort_tree(tmp_path)

    assert main([str(root), "--sort", "count", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data == [
        {"ext": ".many", "count": 3, "bytes": 3},
        {"ext": ".a", "count": 2, "bytes": 4},
        {"ext": ".b", "count": 2, "bytes": 12},
        {"ext": ".big", "count": 1, "bytes": 20},
    ]

    assert main([str(root), "--sort", "count"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert [line.split()[0] for line in lines[2:-1]] == [item["ext"] for item in data]
    assert lines[-1].split() == ["Total", "8", "39"]


def test_cli_sort_ext_and_total_row_last(tmp_path, capsys):
    root = make_sort_tree(tmp_path)
    (root / "README").write_bytes(b"12")

    assert main([str(root), "--sort", "ext", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [item["ext"] for item in data] == ["(none)", ".a", ".b", ".big", ".many"]

    assert main([str(root), "--sort", "ext"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert [line.split()[0] for line in lines[2:-1]] == [item["ext"] for item in data]
    assert lines[-1].split() == ["Total", "9", "41"]


def test_cli_sort_count_top_one_picks_most_frequent_and_other_is_last(tmp_path, capsys):
    root = make_sort_tree(tmp_path)

    assert main([str(root), "--sort", "count", "--top", "1", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data == [
        {"ext": ".many", "count": 3, "bytes": 3},
        {"ext": "(other)", "count": 5, "bytes": 36},
    ]

    assert main([str(root), "--sort", "count", "--top", "1"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert [line.split()[0] for line in lines[2:-1]] == [".many", "(other)"]
    assert lines[-1].split() == ["Total", "8", "39"]


def test_cli_sort_ext_top_keeps_other_last(tmp_path, capsys):
    root = make_sort_tree(tmp_path)

    assert main([str(root), "--sort", "ext", "--top", "2", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data == [
        {"ext": ".a", "count": 2, "bytes": 4},
        {"ext": ".b", "count": 2, "bytes": 12},
        {"ext": "(other)", "count": 4, "bytes": 23},
    ]

    assert main([str(root), "--sort", "ext", "--top", "2"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert [line.split()[0] for line in lines[2:-1]] == [".a", ".b", "(other)"]
    assert lines[-1].split() == ["Total", "8", "39"]


@pytest.mark.parametrize("bad_value", ["name", "SIZE", ""])
def test_cli_sort_rejects_invalid_values(tmp_path, bad_value):
    result = subprocess.run(
        [sys.executable, "-m", "teamlab.filestats", str(tmp_path), "--sort", bad_value],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert "invalid choice" in result.stderr


def test_find_duplicates_groups_contents_and_sorts_paths_and_waste(tmp_path):
    (tmp_path / "z.txt").write_bytes(b"same")
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "a.txt").write_bytes(b"same")
    (nested / "empty").write_bytes(b"")
    (tmp_path / "empty").write_bytes(b"")
    (tmp_path / "different").write_bytes(b"xxxx")

    assert find_duplicates(tmp_path) == [
        {
            "bytes": 4,
            "count": 2,
            "wasted": 4,
            "sha256": "0967115f2813a3541eaef77de9d9d5773f1c0c04314b0bbfe4ff3b3b1c55b5d5",
            "paths": ["nested/a.txt", "z.txt"],
        },
        {
            "bytes": 0,
            "count": 2,
            "wasted": 0,
            "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            "paths": ["empty", "nested/empty"],
        },
    ]


def test_duplicates_cli_skips_file_when_stat_fails_and_leaves_no_group(
    tmp_path, monkeypatch, capsys
):
    good = tmp_path / "good"
    bad = tmp_path / "bad"
    good.write_bytes(b"same")
    bad.write_bytes(b"same")
    original_stat = Path.stat
    original_is_symlink = Path.is_symlink

    def disappearing_stat(path, *args, **kwargs):
        if path == bad:
            raise FileNotFoundError(path)
        return original_stat(path, *args, **kwargs)

    def still_not_a_symlink(path):
        if path == bad:
            return False
        return original_is_symlink(path)

    monkeypatch.setattr(Path, "stat", disappearing_stat)
    monkeypatch.setattr(Path, "is_symlink", still_not_a_symlink)

    assert main([str(tmp_path), "--duplicates"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "Duplicate groups: 0, wasted bytes: 0\n"
    assert captured.err == "warning: cannot read: bad\n"


def test_duplicates_cli_keeps_other_group_when_nested_stat_fails(tmp_path, monkeypatch, capsys):
    nested = tmp_path / "nested"
    nested.mkdir()
    good_a = tmp_path / "good-a"
    good_b = tmp_path / "good-b"
    bad = nested / "bad"
    for path in (good_a, good_b, bad):
        path.write_bytes(b"same")
    original_stat = Path.stat
    original_is_symlink = Path.is_symlink

    def disappearing_stat(path, *args, **kwargs):
        if path == bad:
            raise FileNotFoundError(path)
        return original_stat(path, *args, **kwargs)

    def still_not_a_symlink(path):
        if path == bad:
            return False
        return original_is_symlink(path)

    monkeypatch.setattr(Path, "stat", disappearing_stat)
    monkeypatch.setattr(Path, "is_symlink", still_not_a_symlink)

    assert main([str(tmp_path), "--duplicates"]) == 0
    captured = capsys.readouterr()
    assert captured.out == (
        "2 files, 4 bytes each, sha256 0967115f2813\n"
        "  good-a\n"
        "  good-b\n"
        "\n"
        "Duplicate groups: 1, wasted bytes: 4\n"
    )
    assert captured.err == "warning: cannot read: nested/bad\n"


def test_find_duplicates_does_not_open_file_when_stat_fails(tmp_path, monkeypatch):
    good_a = tmp_path / "good-a"
    good_b = tmp_path / "good-b"
    bad = tmp_path / "bad"
    good_a.write_bytes(b"same")
    good_b.write_bytes(b"same")
    bad.write_bytes(b"same")
    original_stat = Path.stat
    original_is_symlink = Path.is_symlink
    original_open = Path.open
    opened = []

    def disappearing_stat(path, *args, **kwargs):
        if path == bad:
            raise FileNotFoundError(path)
        return original_stat(path, *args, **kwargs)

    def still_not_a_symlink(path):
        if path == bad:
            return False
        return original_is_symlink(path)

    def tracking_open(path, *args, **kwargs):
        opened.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", disappearing_stat)
    monkeypatch.setattr(Path, "is_symlink", still_not_a_symlink)
    monkeypatch.setattr(Path, "open", tracking_open)

    assert find_duplicates(tmp_path)[0]["paths"] == ["good-a", "good-b"]
    assert opened == [good_a, good_b]


def test_find_duplicates_does_not_open_unique_sizes_and_reads_in_chunks(tmp_path, monkeypatch):
    (tmp_path / "unique").write_bytes(b"u")
    (tmp_path / "one.bin").write_bytes(b"a" * (1024 * 1024 + 1))
    (tmp_path / "two.bin").write_bytes(b"a" * (1024 * 1024 + 1))
    opened = []
    read_sizes = []
    original_open = Path.open

    class TrackingFile:
        def __init__(self, file):
            self.file = file

        def __enter__(self):
            self.file.__enter__()
            return self

        def __exit__(self, *args):
            return self.file.__exit__(*args)

        def read(self, size=-1):
            read_sizes.append(size)
            return self.file.read(size)

    def tracking_open(path, *args, **kwargs):
        opened.append(path.name)
        return TrackingFile(original_open(path, *args, **kwargs))

    monkeypatch.setattr("pathlib.Path.open", tracking_open)
    find_duplicates(tmp_path)
    assert "unique" not in opened
    assert read_sizes
    assert all(0 < size <= 1024 * 1024 for size in read_sizes)
    assert len(read_sizes) >= 4


def test_duplicates_cli_filters_and_uses_posix_nested_paths(tmp_path, capsys):
    nested = tmp_path / "sub"
    nested.mkdir()
    (nested / "a.log").write_bytes(b"excluded")
    (tmp_path / "excluded.log").write_bytes(b"excluded")
    (nested / "small-a.txt").write_bytes(b"no")
    (tmp_path / "small-b.txt").write_bytes(b"no")
    (nested / "b.txt").write_bytes(b"kept")
    (tmp_path / "copy.txt").write_bytes(b"kept")

    assert main([str(tmp_path), "--duplicates", "--min-size", "4", "--exclude", "log"]) == 0
    assert capsys.readouterr().out == (
        "2 files, 4 bytes each, sha256 79f076abdd19\n"
        "  copy.txt\n"
        "  sub/b.txt\n"
        "\n"
        "Duplicate groups: 1, wasted bytes: 4\n"
    )


def test_find_duplicates_skips_unreadable_file_with_warning(tmp_path, monkeypatch, capsys):
    (tmp_path / "good-a").write_bytes(b"same")
    (tmp_path / "good-b").write_bytes(b"same")
    unreadable = tmp_path / "bad"
    unreadable.write_bytes(b"same")
    original_open = Path.open

    def failing_open(path, *args, **kwargs):
        if path.name == "bad":
            raise OSError("permission denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    assert main([str(tmp_path), "--duplicates"]) == 0
    captured = capsys.readouterr()
    assert "  good-a\n  good-b\n" in captured.out
    assert "Duplicate groups: 1, wasted bytes: 4" in captured.out
    assert "warning: cannot read: bad" in captured.err


def test_duplicates_cli_text_human_json_and_empty(tmp_path, capsys):
    (tmp_path / "a").write_bytes(b"x" * 1536)
    (tmp_path / "b").write_bytes(b"x" * 1536)
    (tmp_path / "empty-a").write_bytes(b"")
    (tmp_path / "empty-b").write_bytes(b"")

    assert main([str(tmp_path), "--duplicates"]) == 0
    text = capsys.readouterr().out
    assert "2 files, 1536 bytes each" in text
    assert "Duplicate groups: 2, wasted bytes: 1536" in text

    assert main([str(tmp_path), "--duplicates", "--human"]) == 0
    human = capsys.readouterr().out
    assert "2 files, 1.5 KB each" in human
    assert "Duplicate groups: 2, wasted: 1.5 KB" in human

    assert main([str(tmp_path), "--duplicates", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["total_groups"] == 2
    assert data["total_wasted"] == 1536
    assert len(data["groups"][0]["sha256"]) == 64

    (tmp_path / "b").unlink()
    (tmp_path / "empty-b").unlink()
    assert main([str(tmp_path), "--duplicates"]) == 0
    assert capsys.readouterr().out == "Duplicate groups: 0, wasted bytes: 0\n"
    assert main([str(tmp_path), "--duplicates", "--human"]) == 0
    assert capsys.readouterr().out == "Duplicate groups: 0, wasted: 0 B\n"
    assert main([str(tmp_path), "--duplicates", "--human", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "groups": [],
        "total_groups": 0,
        "total_wasted": 0,
    }


@pytest.mark.parametrize("conflict", [["--top", "1"], ["--sort", "count"], ["--sort", "size"]])
def test_duplicates_cli_rejects_conflicting_options(tmp_path, conflict):
    result = subprocess.run(
        [sys.executable, "-m", "teamlab.filestats", str(tmp_path), "--duplicates", *conflict],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 2
    assert "--duplicates" in result.stderr
    assert conflict[0] in result.stderr
    assert result.stdout == ""


def test_duplicates_text_output_separates_multiple_groups_exactly(tmp_path, capsys):
    (tmp_path / "first-a").write_bytes(b"aa")
    (tmp_path / "first-b").write_bytes(b"aa")
    (tmp_path / "second-a").write_bytes(b"bbbb")
    (tmp_path / "second-b").write_bytes(b"bbbb")
    (tmp_path / "second-c").write_bytes(b"bbbb")

    assert main([str(tmp_path), "--duplicates"]) == 0

    assert capsys.readouterr().out == (
        "3 files, 4 bytes each, sha256 81cc5b170186\n"
        "  second-a\n"
        "  second-b\n"
        "  second-c\n"
        "\n"
        "2 files, 2 bytes each, sha256 961b6dd3ede3\n"
        "  first-a\n"
        "  first-b\n"
        "\n"
        "Duplicate groups: 2, wasted bytes: 10\n"
    )


def test_find_duplicates_sorts_equal_waste_by_first_path(tmp_path):
    nested = tmp_path / "sub"
    nested.mkdir()
    for name in ("a-small-a", "a-small-b", "a-small-c"):
        (nested / name).write_bytes(b"aa")
    for name in ("z-large-a", "z-large-b"):
        (tmp_path / name).write_bytes(b"bbbb")

    assert find_duplicates(tmp_path) == [
        {
            "bytes": 2,
            "count": 3,
            "wasted": 4,
            "sha256": "961b6dd3ede3cb8ecbaacbd68de040cd78eb2ed5889130cceb4c49268ea4d506",
            "paths": ["sub/a-small-a", "sub/a-small-b", "sub/a-small-c"],
        },
        {
            "bytes": 4,
            "count": 2,
            "wasted": 4,
            "sha256": "81cc5b17018674b401b42f35ba07bb79e211239c23bffe658da1577e3e646877",
            "paths": ["z-large-a", "z-large-b"],
        },
    ]


def test_duplicates_skip_unreadable_file_and_leave_no_group(tmp_path, monkeypatch, capsys):
    (tmp_path / "good").write_bytes(b"same")
    (tmp_path / "bad").write_bytes(b"same")
    original_open = Path.open

    def failing_open(path, *args, **kwargs):
        if path.name == "bad":
            raise OSError("permission denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)

    assert main([str(tmp_path), "--duplicates"]) == 0
    captured = capsys.readouterr()
    assert captured.out == "Duplicate groups: 0, wasted bytes: 0\n"
    assert captured.err == "warning: cannot read: bad\n"


def test_duplicates_warns_with_posix_nested_path(tmp_path, monkeypatch, capsys):
    nested = tmp_path / "nested"
    nested.mkdir()
    bad = nested / "bad"
    bad.write_bytes(b"same")
    (tmp_path / "good").write_bytes(b"same")
    original_open = Path.open

    def failing_open(path, *args, **kwargs):
        if path == bad:
            raise OSError("permission denied")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)

    assert main([str(tmp_path), "--duplicates"]) == 0
    captured = capsys.readouterr()
    assert captured.err == "warning: cannot read: nested/bad\n"


def test_duplicates_human_does_not_change_json_output(tmp_path, capsys):
    (tmp_path / "a").write_bytes(b"same")
    (tmp_path / "b").write_bytes(b"same")

    assert main([str(tmp_path), "--duplicates", "--json"]) == 0
    normal = capsys.readouterr().out
    assert main([str(tmp_path), "--duplicates", "--json", "--human"]) == 0

    assert capsys.readouterr().out == normal


def test_duplicates_json_has_complete_structure(tmp_path, capsys):
    (tmp_path / "a").write_bytes(b"same")
    (tmp_path / "b").write_bytes(b"same")
    (tmp_path / "c").write_bytes(b"same")
    expected_groups = find_duplicates(tmp_path)

    assert main([str(tmp_path), "--duplicates", "--json"]) == 0

    assert json.loads(capsys.readouterr().out) == {
        "groups": expected_groups,
        "total_groups": 1,
        "total_wasted": 8,
    }


def test_find_duplicates_ignores_file_and_directory_symlinks(tmp_path):
    target = tmp_path / "target"
    target.write_bytes(b"same")
    duplicate = tmp_path / "duplicate"
    duplicate.write_bytes(b"same")
    try:
        (tmp_path / "linked").symlink_to(target)
        (tmp_path / "linked-dir").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are unavailable")

    assert find_duplicates(tmp_path) == [
        {
            "bytes": 4,
            "count": 2,
            "wasted": 4,
            "sha256": "0967115f2813a3541eaef77de9d9d5773f1c0c04314b0bbfe4ff3b3b1c55b5d5",
            "paths": ["duplicate", "target"],
        }
    ]


def test_find_duplicates_rejects_same_invalid_inputs_as_collect_stats(tmp_path):
    file_path = tmp_path / "file"
    file_path.write_bytes(b"data")
    cases = [
        ({"min_size": -1}, ValueError),
        ({"exclude": ("",)}, ValueError),
        ({"directory": tmp_path / "missing"}, FileNotFoundError),
        ({"directory": file_path}, NotADirectoryError),
    ]

    for kwargs, expected_type in cases:
        find_args = {"directory": tmp_path}
        find_args.update(kwargs)
        collect_args = {"directory": tmp_path}
        collect_args.update(kwargs)
        with pytest.raises(expected_type) as find_error:
            find_duplicates(**find_args)
        with pytest.raises(expected_type) as collect_error:
            collect_stats(**collect_args)
        assert type(find_error.value) is type(collect_error.value)


def make_only_tree(tmp_path):
    """Two identical files per extension; sizes differ between extensions."""
    nested = tmp_path / "nested"
    nested.mkdir()
    for folder, txt_name in ((tmp_path, "a.txt"), (nested, "b.TXT")):
        (folder / txt_name).write_bytes(b"text")
        (folder / "c.log").write_bytes(b"log")
        (folder / "d.csv").write_bytes(b"1,2,3")
        (folder / "README").write_bytes(b"me")
    return tmp_path


def duplicate_paths(groups):
    return [group["paths"] for group in groups]


TXT_STAT = {"ext": ".txt", "count": 2, "bytes": 8}
LOG_STAT = {"ext": ".log", "count": 2, "bytes": 6}
NONE_STAT = {"ext": "(none)", "count": 2, "bytes": 4}
TXT_PATHS = ["a.txt", "nested/b.TXT"]
LOG_PATHS = ["c.log", "nested/c.log"]
NONE_PATHS = ["README", "nested/README"]


@pytest.mark.parametrize(
    ("only", "expected_stats", "expected_paths"),
    [
        (("txt",), [TXT_STAT], [TXT_PATHS]),
        ((".txt",), [TXT_STAT], [TXT_PATHS]),
        ((".TXT",), [TXT_STAT], [TXT_PATHS]),
        (("TXT", ".txt"), [TXT_STAT], [TXT_PATHS]),
        (("(none)",), [NONE_STAT], [NONE_PATHS]),
        (("(NONE)", "log"), [LOG_STAT, NONE_STAT], [LOG_PATHS, NONE_PATHS]),
        (("missing",), [], []),
    ],
)
def test_only_keeps_normalized_extensions(tmp_path, only, expected_stats, expected_paths):
    root = make_only_tree(tmp_path)

    assert collect_stats(root, only=only) == expected_stats
    assert duplicate_paths(find_duplicates(root, only=only)) == expected_paths
    # A one-shot iterable must behave like a tuple.
    assert collect_stats(root, only=iter(only)) == expected_stats
    assert duplicate_paths(find_duplicates(root, only=iter(only))) == expected_paths


def test_empty_only_does_not_filter(tmp_path):
    root = make_only_tree(tmp_path)

    assert [item["ext"] for item in collect_stats(root)] == [".csv", ".txt", ".log", "(none)"]
    assert len(find_duplicates(root)) == 4
    for empty in ((), [], iter(())):
        assert collect_stats(root, only=empty) == collect_stats(root)
    for empty in ((), [], iter(())):
        assert find_duplicates(root, only=empty) == find_duplicates(root)


@pytest.mark.parametrize("function", [collect_stats, find_duplicates])
@pytest.mark.parametrize("bad_value", ["", "."])
def test_only_rejects_empty_extension(tmp_path, function, bad_value):
    with pytest.raises(ValueError, match="only extension must not be empty or just a dot"):
        function(tmp_path, only=("txt", bad_value))


def test_exclude_wins_over_only(tmp_path):
    root = make_only_tree(tmp_path)

    assert collect_stats(root, only=("txt", "log"), exclude=(".LOG",)) == [TXT_STAT]
    assert duplicate_paths(find_duplicates(root, only=("txt", "log"), exclude=(".LOG",))) == [
        TXT_PATHS
    ]
    # Excluding everything in ``only`` selects nothing; it must not disable the filter.
    assert collect_stats(root, only=("txt",), exclude=("txt",)) == []
    assert find_duplicates(root, only=("txt",), exclude=("txt",)) == []


def test_cli_ext_supports_repeated_values(tmp_path, capsys):
    root = make_only_tree(tmp_path)

    assert main([str(root), "--ext", ".TXT", "--ext", "(none)", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [TXT_STAT, NONE_STAT]


def test_cli_ext_with_exclude(tmp_path, capsys):
    root = make_only_tree(tmp_path)

    args = [str(root), "--ext", "txt", "--ext", "log", "--exclude", "LOG", "--exclude", "csv"]
    assert main([*args, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [TXT_STAT]

    assert main([str(root), "--ext", "txt", "--exclude", "txt", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_cli_ext_with_min_size_sort_top_and_human(tmp_path, capsys):
    root = make_only_tree(tmp_path)
    (root / "extra.log").write_bytes(b"x" * 2048)
    (root / "extra.txt").write_bytes(b"12345")

    args = [str(root), "--ext", "txt", "--ext", "log", "--min-size", "4", "--sort", "count"]
    assert main([*args, "--top", "1", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == [
        {"ext": ".txt", "count": 3, "bytes": 13},
        {"ext": "(other)", "count": 1, "bytes": 2048},
    ]

    assert main([*args, "--human"]) == 0
    lines = capsys.readouterr().out.rstrip().splitlines()
    assert [line.split() for line in lines[2:]] == [
        [".txt", "3", "13", "B"],
        [".log", "1", "2.0", "KB"],
        ["Total", "4", "2.0", "KB"],
    ]


def test_cli_ext_with_duplicates(tmp_path, capsys):
    root = make_only_tree(tmp_path)

    args = [str(root), "--duplicates", "--ext", "TXT", "--ext", "log"]
    assert main([*args, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert duplicate_paths(data["groups"]) == [TXT_PATHS, LOG_PATHS]
    assert data["total_groups"] == 2
    assert data["total_wasted"] == 7

    assert main([*args, "--exclude", "log", "--human"]) == 0
    out = capsys.readouterr().out
    assert "  a.txt\n  nested/b.TXT\n" in out
    assert "c.log" not in out
    assert out.endswith("Duplicate groups: 1, wasted: 4 B\n")

    assert main([*args, "--min-size", "4", "--json"]) == 0
    assert duplicate_paths(json.loads(capsys.readouterr().out)["groups"]) == [TXT_PATHS]


@pytest.mark.parametrize("mode", [[], ["--duplicates"]])
@pytest.mark.parametrize("bad_value", ["", "."])
def test_cli_ext_rejects_empty_extension(tmp_path, mode, bad_value):
    result = subprocess.run(
        [sys.executable, "-m", "teamlab.filestats", str(tmp_path), *mode, "--ext", bad_value],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert result.stdout == ""
    assert "argument --ext" in result.stderr
    assert "empty or just a dot" in result.stderr
