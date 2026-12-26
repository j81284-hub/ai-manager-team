import pytest
import run_round
from run_round import (
    RoundError,
    changed_paths,
    parse_verdict,
    parse_verify,
    pr_number_from_url,
    protected_changes,
    removed_test_lines,
    script_checks_markdown,
    slugify,
    split_config,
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


def test_main_requires_an_issue_unless_reset(capsys):
    with pytest.raises(SystemExit) as excinfo:
        run_round.main(["--author", "codex"])
    assert excinfo.value.code == 2
    assert "required" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("text", "expected"),
    [("VERIFY: pass\n\nfine", "pass"), ("verify: Concerns\n- stale docstring", "concerns")],
)
def test_parse_verify_reads_first_line(text, expected):
    assert parse_verify(text) == expected


def test_parse_verify_rejects_a_verdict_marker():
    with pytest.raises(RoundError):
        parse_verify("VERDICT: clean")


def test_split_config_accepts_new_and_old_layouts():
    new = {"roles": {"author": "codex"}, "agents": {"codex": {"command": ["codex"]}}}
    assert split_config(new) == ({"codex": {"command": ["codex"]}}, {"author": "codex"})
    old = {"codex": {"command": ["codex"]}}
    assert split_config(old) == (old, {})


DIFF = """\
diff --git a/src/teamlab/filestats.py b/src/teamlab/filestats.py
--- a/src/teamlab/filestats.py
+++ b/src/teamlab/filestats.py
@@ -1,3 +1,3 @@
-    return old_value
+    return new_value
diff --git a/tests/test_filestats.py b/tests/test_filestats.py
--- a/tests/test_filestats.py
+++ b/tests/test_filestats.py
@@ -1,8 +1,8 @@
-from teamlab.filestats import collect_stats
+from teamlab.filestats import collect_stats, sort_stats
-
-# an old comment
-    assert result == 3
+    assert result >= 3
+def test_new():
+    assert True
"""


def test_removed_test_lines_reports_only_real_test_changes():
    assert removed_test_lines(DIFF) == ["tests/test_filestats.py: assert result == 3"]
    assert removed_test_lines("") == []


def test_script_checks_markdown_states_the_finding():
    assert "No existing test lines" in script_checks_markdown([])
    text = script_checks_markdown(["tests/test_x.py: assert a == 1"])
    assert "tests/test_x.py: assert a == 1" in text


def test_expand_command_replaces_python_placeholder():
    import sys

    assert run_round.expand_command(["{python}", "x.py"]) == [sys.executable, "x.py"]
    assert run_round.expand_command(["codex", "-m", "{python}x"]) == ["codex", "-m", "{python}x"]


def test_drill_agent_is_never_a_default_role():
    import json
    from pathlib import Path

    raw = json.loads((Path(run_round.ROOT) / "scripts" / "agents.json").read_text("utf-8"))
    agents, roles = run_round.split_config(raw)
    assert "drill-stuck" in agents
    assert "drill-stuck" not in roles.values()
