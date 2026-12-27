import json

import pytest
import watch


def issue(number, login):
    return {"number": number, "author": {"login": login}}


def test_pick_queued_keeps_only_the_owners_issues_oldest_first():
    issues = [issue(9, "owner"), issue(3, "stranger"), issue(5, "owner")]
    assert watch.pick_queued(issues, "owner") == [5, 9]
    assert watch.pick_queued([], "owner") == []


def test_find_pr_matches_the_issue_number_exactly():
    pulls = [
        {"number": 30, "url": "u30", "headRefName": "task/2-old"},
        {"number": 31, "url": "u31", "headRefName": "task/23-ext"},
        {"number": 35, "url": "u35", "headRefName": "task/23-ext-retry"},
        {"number": 40, "url": "u40", "headRefName": "fix/23-something"},
    ]
    assert watch.find_pr(pulls, 23)["url"] == "u35"
    assert watch.find_pr(pulls, 2)["url"] == "u30"
    assert watch.find_pr(pulls, 3) is None


@pytest.mark.parametrize(
    ("code", "label"),
    [
        (0, watch.READY),
        (4, watch.READY),
        (3, watch.ATTENTION),
        (2, watch.ATTENTION),
        (1, watch.ATTENTION),
    ],
)
def test_outcome_label_for_each_exit_code(code, label):
    assert watch.outcome_for(code)[0] == label


def test_outcome_comment_mentions_the_pr_or_its_absence():
    with_pr = watch.outcome_comment(4, "https://example.invalid/pull/7")
    assert "PR：https://example.invalid/pull/7" in with_pr
    assert "結束代碼 4" in with_pr
    assert "沒有開出 PR" in watch.outcome_comment(2, None)


def test_run_issue_relabels_before_running_and_reports_after(monkeypatch, tmp_path):
    calls = []

    def fake_gh(*args, check=True):
        calls.append(args)
        if args[:2] == ("pr", "list"):
            return json.dumps([{"number": 8, "url": "u8", "headRefName": "task/5-thing"}])
        return ""

    class Finished:
        returncode = 4

    def fake_run(command, **kwargs):
        calls.append(("round", command[-1]))
        return Finished()

    monkeypatch.setattr(watch, "gh", fake_gh)
    monkeypatch.setattr(watch.subprocess, "run", fake_run)
    monkeypatch.setattr(watch.run_round, "ROUND_DIR", tmp_path / ".round")

    assert watch.run_issue(5) == 4
    assert calls[0] == (
        "issue",
        "edit",
        "5",
        "--add-label",
        watch.RUNNING,
        "--remove-label",
        "queued",
    )
    assert calls[1] == ("round", "5")
    assert calls[-1] == (
        "issue", "edit", "5", "--add-label", watch.READY, "--remove-label", watch.RUNNING,
    )  # fmt: skip
    assert "PR：u8" in (tmp_path / ".round" / "watch-comment.md").read_text(encoding="utf-8")


def test_poll_once_ignores_issues_from_other_people(monkeypatch):
    ran = []
    listing = json.dumps([issue(4, "stranger"), issue(6, "owner")])
    monkeypatch.setattr(watch, "gh", lambda *args, check=True: listing)
    monkeypatch.setattr(watch, "back_to_clean_main", lambda: None)
    monkeypatch.setattr(watch, "run_issue", ran.append)
    assert watch.poll_once("owner") == 1
    assert ran == [6]


def test_outcome_comment_carries_the_failure_reason_clipped():
    fence = "`" * 3
    text = watch.outcome_comment(2, None, f"boom {fence}x{fence} " + "y" * 5000)
    assert "原因：" in text
    assert "boom '''x'''" in text
    assert len(text) < watch.MAX_REASON_CHARS + 300
    assert "原因：" not in watch.outcome_comment(0, "u", "")


def test_back_to_clean_main_updates_main_before_a_round(monkeypatch):
    calls = []

    def fake_git(*args, check=True):
        calls.append(args)
        if args[0] == "branch":
            return "task/5-thing\n"
        if args[0] == "rev-parse":
            return "same\n"
        return ""

    monkeypatch.setattr(watch, "git", fake_git)
    watch.back_to_clean_main()
    assert ("switch", "main") in calls
    assert calls.index(("switch", "main")) < calls.index(("pull", "--ff-only"))


def test_back_to_clean_main_refuses_foreign_changes(monkeypatch):
    def fake_git(*args, check=True):
        return "main\n" if args[0] == "branch" else " M README.md\n"

    monkeypatch.setattr(watch, "git", fake_git)
    with pytest.raises(watch.RoundError):
        watch.back_to_clean_main()


def test_report_agents_warns_about_optional_and_refuses_without_required(monkeypatch, capsys):
    agents = {"a": {"command": ["a"]}, "b": {"command": ["b"]}, "c": {"command": ["c"]}}
    roles = {"author": "a", "reviewer": "b", "escalation": "c", "verifier": "c"}
    monkeypatch.setattr(watch.run_round, "load_config", lambda: (agents, roles))

    monkeypatch.setattr(
        watch.run_round, "missing_agents", lambda *_: {"c": ["escalation", "verifier"]}
    )
    watch.report_agents()
    out = capsys.readouterr().out
    assert "agents ready: author=a, reviewer=b" in out
    assert "WARNING: 'c' was not found" in out
    assert "escalation, verifier" in out

    monkeypatch.setattr(watch.run_round, "missing_agents", lambda *_: {"b": ["reviewer"]})
    with pytest.raises(watch.RoundError):
        watch.report_agents()
