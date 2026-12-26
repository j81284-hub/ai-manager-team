import pytest
import run_round
from run_round import (
    RoundError,
    changed_paths,
    parse_verdict,
    pr_number_from_url,
    protected_changes,
    slugify,
    summarize_checks,
)


def test_slugify_keeps_ascii_words_and_falls_back():
    assert slugify("Add --min-size option to filestats") == "add-min-size-option-to-filestats"
    assert slugify("第三題：filestats 加上 --exclude") == "filestats-exclude"
    assert slugify("第三題") == "task"
    assert len(slugify("word " * 40)) <= 40


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("VERDICT: clean\n\nlooks fine", "clean"),
        ("verdict:blocking\n- must fix", "blocking"),
        ("\ufeffVERDICT: Clean\n", "clean"),
        ("\n\nVERDICT: blocking", "blocking"),
    ],
)
def test_parse_verdict_reads_first_line(text, expected):
    assert parse_verdict(text) == expected


@pytest.mark.parametrize("text", ["", "Looks good to me", "VERDICT: maybe", "## VERDICT: clean"])
def test_parse_verdict_rejects_anything_else(text):
    with pytest.raises(RoundError):
        parse_verdict(text)


def test_changed_paths_handles_renames_and_untracked():
    porcelain = " M src/teamlab/filestats.py\n?? tests/test_new.py\nR  old.py -> new.py\n"
    assert changed_paths(porcelain) == ["src/teamlab/filestats.py", "tests/test_new.py", "new.py"]


def test_protected_changes_flags_rules_ci_and_tooling():
    paths = [
        "src/teamlab/filestats.py",
        "README.md",
        "AGENTS.md",
        ".github/workflows/ci.yml",
        "scripts\\run_round.py",
        "pyproject.toml",
    ]
    assert protected_changes(paths) == [
        "AGENTS.md",
        ".github/workflows/ci.yml",
        "scripts\\run_round.py",
        "pyproject.toml",
    ]


def test_pr_number_from_url():
    assert pr_number_from_url("https://github.com/o/r/pull/12\n") == 12
    with pytest.raises(RoundError):
        pr_number_from_url("no url here")


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([], "pending"),
        ([{"bucket": "pass"}], "pass"),
        ([{"bucket": "pass"}, {"bucket": "skipping"}], "pass"),
        ([{"bucket": "pass"}, {"bucket": "pending"}], "pending"),
        ([{"bucket": "pass"}, {"bucket": "fail"}], "fail"),
        ([{"bucket": "cancel"}], "fail"),
    ],
)
def test_summarize_checks(rows, expected):
    assert summarize_checks(rows) == expected


def test_main_requires_issue_and_agents_unless_reset(capsys):
    with pytest.raises(SystemExit) as excinfo:
        run_round.main(["--author", "codex"])
    assert excinfo.value.code == 2
    assert "required" in capsys.readouterr().err
