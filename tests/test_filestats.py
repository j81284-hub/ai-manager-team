import json
import subprocess
import sys

import pytest

from teamlab.filestats import apply_top, collect_stats, main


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
