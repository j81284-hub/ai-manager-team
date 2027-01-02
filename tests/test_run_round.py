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


def test_tail_text_keeps_the_end_at_a_line_boundary():
    assert run_round.tail_text("short", 100) == "short"
    text = "".join(f"line {n}\n" for n in range(100))
    kept = run_round.tail_text(text, 50)
    assert kept.startswith("[... earlier output cut ...]\nline ")
    assert kept.endswith("line 99\n")
    assert len(kept) < 50 + 40


def test_ci_failure_log_picks_the_failed_run_of_the_current_commit(monkeypatch):
    import json

    runs = [
        {"databaseId": 3, "headSha": "new", "conclusion": "failure"},
        {"databaseId": 2, "headSha": "old", "conclusion": "failure"},
        {"databaseId": 1, "headSha": "new", "conclusion": "success"},
    ]
    asked = []

    def fake_gh(*args, check=True):
        asked.append(args[:3])
        return json.dumps(runs) if args[:2] == ("run", "list") else "FAILED test_x\n"

    monkeypatch.setattr(run_round, "git", lambda *args, check=True: "new\n")
    monkeypatch.setattr(run_round, "gh", fake_gh)
    assert run_round.ci_failure_log("task/1-x") == "FAILED test_x\n"
    assert asked[-1] == ("run", "view", "3")

    runs.clear()
    assert "could not be found" in run_round.ci_failure_log("task/1-x")


def test_next_free_branch_numbers_later_attempts():
    assert run_round.next_free_branch("task/5-x", set()) == "task/5-x"
    assert run_round.next_free_branch("task/5-x", {"task/5-x"}) == "task/5-x-2"
    assert run_round.next_free_branch("task/5-x", {"task/5-x", "task/5-x-2"}) == "task/5-x-3"
    assert run_round.next_free_branch("task/5-x", {"task/5-x-2"}) == "task/5-x"


def test_missing_agents_lists_roles_whose_command_is_not_on_path(monkeypatch):
    agents = {
        "a": {"command": ["tool-a"]},
        "b": {"command": ["tool-b", "-p"]},
        "c": {"command": ["{python}", "x.py"]},
    }
    roles = {"author": "a", "reviewer": "c", "escalation": "b", "verifier": "b"}
    monkeypatch.setattr(run_round.shutil, "which", lambda cmd: None if cmd == "tool-b" else cmd)
    assert run_round.missing_agents(agents, roles) == {"b": ["escalation", "verifier"]}
    monkeypatch.setattr(run_round.shutil, "which", lambda cmd: cmd)
    assert run_round.missing_agents(agents, roles) == {}


def test_reviewer_fallback_is_configured_and_is_not_the_reviewer():
    import json
    from pathlib import Path

    raw = json.loads((Path(run_round.ROOT) / "scripts" / "agents.json").read_text("utf-8"))
    agents, roles = run_round.split_config(raw)
    assert roles["reviewer_fallback"] in agents
    assert roles["reviewer_fallback"] not in (roles["author"], roles["reviewer"])


def test_agent_failed_is_a_round_error():
    assert issubclass(run_round.AgentFailed, run_round.RoundError)


def test_build_prompt_points_at_the_role_file_and_optional_notes():
    plain = run_round.build_prompt({"command": ["x"]}, "reviewer.md")
    assert plain.startswith("Read the file scripts/prompts/reviewer.md and follow it exactly.")
    noted = run_round.build_prompt(
        {"command": ["x"], "notes": "scripts/prompts/n.md"}, "reviewer.md"
    )
    assert noted.startswith("First read scripts/prompts/n.md")
    assert "Then read the file scripts/prompts/reviewer.md and follow it exactly." in noted
    # the stand-in agents and the round script find the role by this marker
    assert "prompts/reviewer.md " in noted


def test_every_notes_file_in_the_config_exists():
    import json
    from pathlib import Path

    root = Path(run_round.ROOT)
    raw = json.loads((root / "scripts" / "agents.json").read_text("utf-8"))
    agents, _ = run_round.split_config(raw)
    noted = {name: cfg["notes"] for name, cfg in agents.items() if cfg.get("notes")}
    assert "claude" in noted
    for path in noted.values():
        assert (root / path).is_file()


def test_phase_edit_args_swaps_one_label_for_another():
    assert run_round.phase_edit_args(7, None, "author") == [
        "issue", "edit", "7", "--add-label", "phase:author",
    ]  # fmt: skip
    assert run_round.phase_edit_args(7, "author", "ci") == [
        "issue", "edit", "7", "--remove-label", "phase:author", "--add-label", "phase:ci",
    ]  # fmt: skip
    assert run_round.phase_edit_args(7, "verify", None) == [
        "issue", "edit", "7", "--remove-label", "phase:verify",
    ]  # fmt: skip


def test_work_phase_tells_the_author_from_a_fix_and_from_a_takeover():
    assert run_round.work_phase("codex", "claude", first=True) == "author"
    assert run_round.work_phase("codex", "claude", first=False) == "fix"
    assert run_round.work_phase("claude", "claude", first=False) == "escalation"
    assert run_round.work_phase("codex", None, first=False) == "fix"
    assert set(run_round.PHASES) >= {"author", "fix", "escalation"}


@pytest.fixture
def phase_calls(monkeypatch):
    """Record gh calls made by set_phase and start from a clean phase state."""
    calls = []
    monkeypatch.setattr(run_round, "gh", lambda *args, check=True: calls.append(args) or "")
    monkeypatch.setattr(
        run_round, "_phase", {"issue": None, "name": None, "escalation": None, "warned": False}
    )
    return calls


def test_set_phase_does_nothing_until_a_round_has_started(phase_calls):
    run_round.set_phase("author")
    assert phase_calls == []


def test_set_phase_moves_the_label_and_skips_repeats(phase_calls):
    run_round.start_phases(12, ["queued", "running"], "claude")
    run_round.set_phase("author")
    run_round.set_phase("author")
    run_round.set_phase("checks")
    run_round.set_phase(None)
    assert phase_calls == [
        ("issue", "edit", "12", "--add-label", "phase:author"),
        ("issue", "edit", "12", "--remove-label", "phase:author", "--add-label", "phase:checks"),
        ("issue", "edit", "12", "--remove-label", "phase:checks"),
    ]


def test_start_phases_clears_a_label_left_by_a_killed_round(phase_calls):
    run_round.start_phases(12, ["running", "phase:review"], None)
    assert phase_calls == [("issue", "edit", "12", "--remove-label", "phase:review")]
    assert run_round._phase["name"] is None


def test_set_phase_creates_a_missing_label_then_retries(monkeypatch, phase_calls):
    seen = []

    def fake_gh(*args, check=True):
        seen.append(args)
        if args[:2] == ("issue", "edit") and len(seen) == 1:
            raise RoundError("label not found")
        return ""

    monkeypatch.setattr(run_round, "gh", fake_gh)
    run_round.start_phases(3, [], None)
    run_round.set_phase("ci")
    assert [call[:2] for call in seen] == [
        ("issue", "edit"),
        ("label", "create"),
        ("issue", "edit"),
    ]
    assert seen[1][2] == "phase:ci"
    assert run_round._phase["name"] == "ci"


def test_set_phase_never_stops_a_round_when_github_refuses(monkeypatch, phase_calls, capsys):
    def failing_gh(*args, check=True):
        raise RoundError("no network")

    monkeypatch.setattr(run_round, "gh", failing_gh)
    run_round.start_phases(3, [], None)
    run_round.set_phase("author")
    run_round.set_phase("checks")
    assert run_round._phase["name"] is None
    assert capsys.readouterr().out.count("could not update the phase label") == 1
