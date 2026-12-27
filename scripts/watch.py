"""Wait for queued issues and run a round for each one.

Leave this running in a terminal window on the machine that has the agents
installed. A round then starts when the chairman (or Claude, on the
chairman's instruction) puts the ``queued`` label on an issue, so rounds can
be started from a phone:

    .venv\\Scripts\\python.exe scripts\\watch.py

What it does, once a minute:

1. looks for open issues labelled ``queued`` that the repo owner opened;
2. swaps the label for ``running`` and runs ``scripts/run_round.py <issue>``
   in this same window, so the agents keep a real terminal;
3. comments the outcome on the issue and labels it ``ready-to-merge`` or
   ``needs-attention``.

It never merges anything. Only people with write access to the repo can put
labels on issues, and run_round.py itself refuses issues not opened by the
repo owner.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

import run_round
from run_round import ROOT, RoundError, gh, git, log

QUEUED = "queued"
RUNNING = "running"
READY = "ready-to-merge"
ATTENTION = "needs-attention"

LABELS = {
    QUEUED: ("0e8a16", "Start a round for this issue (chairman only)"),
    RUNNING: ("fbca04", "A round is running on the chairman's machine"),
    READY: ("1d76db", "The round finished; waiting for the chairman to merge"),
    ATTENTION: ("d93f0b", "The round stopped; the chairman needs to look"),
}

# run_round.py exit code -> (label, what to tell the chairman)
OUTCOMES = {
    0: (READY, "這一輪跑完了，審查通過，沒有待處理的疑慮。驗證的內容在 PR 的留言裡。"),
    4: (
        READY,
        "這一輪跑完了，審查通過，但驗證有疑慮，或這一輪沒有做獨立驗證。合併前請先看 PR 上的說明。",
    ),
    3: (ATTENTION, "兩輪審查後仍有必改項目，需要董事長裁決。"),
}
FAILED = (ATTENTION, "這一輪中途停止，沒有完成。")
MAX_REASON_CHARS = 1500
FENCE = "`" * 3

MIN_INTERVAL_SECONDS = 30


def pick_queued(issues: list[dict], owner: str) -> list[int]:
    """Return the queued issues the owner opened, oldest first."""
    return sorted(issue["number"] for issue in issues if issue["author"]["login"] == owner)


def find_pr(pulls: list[dict], issue: int) -> dict | None:
    """Return the newest pull request whose branch belongs to ``issue``."""
    matches = [pr for pr in pulls if pr["headRefName"].startswith(f"task/{issue}-")]
    return max(matches, key=lambda pr: pr["number"]) if matches else None


def outcome_for(code: int) -> tuple[str, str]:
    return OUTCOMES.get(code, FAILED)


def outcome_comment(code: int, pr_url: str | None, reason: str = "") -> str:
    """Build the comment left on the issue when a round ends."""
    _, text = outcome_for(code)
    lines = ["**調度腳本回報**", "", text, ""]
    if reason.strip():
        clipped = reason.strip()[:MAX_REASON_CHARS].replace(FENCE, "'" * 3)
        lines += ["原因：", "", FENCE, clipped, FENCE, ""]
    lines.append(f"PR：{pr_url}" if pr_url else "這一輪沒有開出 PR。")
    lines += ["", f"（結束代碼 {code}。合併只由董事長執行。）"]
    return "\n".join(lines) + "\n"


def keep_awake() -> None:
    """Ask Windows not to go to sleep while this script is running."""
    if os.name != "nt":
        return
    import ctypes

    es_continuous, es_system_required = 0x80000000, 0x00000001
    ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | es_system_required)


def report_agents() -> None:
    """Say which agents this terminal can start, before any round depends on them."""
    agents, roles = run_round.load_config()
    missing = run_round.missing_agents(agents, roles)
    required = [name for name, held in missing.items() if {"author", "reviewer"} & set(held)]
    if required:
        raise RoundError(
            f"{', '.join(required)} not found in this terminal; rounds cannot run. "
            "Open a new terminal window and start watch.py again"
        )
    ready = ", ".join(f"{role}={name}" for role, name in roles.items() if name not in missing)
    log(f"watch: agents ready: {ready}")
    for name, held in missing.items():
        log(
            f"watch: WARNING: '{name}' was not found in this terminal, so these steps will be "
            f"skipped: {', '.join(held)}. If it is installed, open a NEW terminal window and "
            "start watch.py again"
        )


def ensure_labels() -> None:
    for name, (color, description) in LABELS.items():
        gh("label", "create", name, "--color", color, "--description", description, "--force")


def relabel(issue: int, add: str, remove: str) -> None:
    gh("issue", "edit", str(issue), "--add-label", add, "--remove-label", remove)


def back_to_clean_main() -> None:
    """Put the checkout on an up-to-date main, so the next round runs the latest scripts."""
    branch = git("branch", "--show-current").strip()
    dirty = bool(run_round.changed_paths(git("status", "--porcelain")))
    if dirty and branch.startswith("task/"):
        subprocess.run([sys.executable, "scripts/run_round.py", "--reset"], cwd=ROOT, check=False)
    elif dirty:
        raise RoundError(
            f"the working tree on '{branch}' has changes this script did not make; "
            "commit or discard them, then start watch.py again"
        )
    git("switch", "main")
    before = git("rev-parse", "HEAD:scripts/watch.py").strip()
    git("pull", "--ff-only")
    if git("rev-parse", "HEAD:scripts/watch.py").strip() != before:
        log("watch: scripts/watch.py changed on main; restart this window to use the new version")


def run_issue(issue: int) -> int:
    """Run one round for ``issue`` and report the outcome on the issue."""
    relabel(issue, RUNNING, QUEUED)
    log(f"watch: starting a round for issue #{issue}")
    # Inherit this terminal: some agent CLIs drop their output without one.
    code = subprocess.run(
        [sys.executable, "scripts/run_round.py", str(issue)], cwd=ROOT, check=False
    ).returncode
    label, _ = outcome_for(code)
    pulls = json.loads(
        gh("pr", "list", "--state", "all", "--limit", "30", "--json", "number,url,headRefName")
    )
    pr = find_pr(pulls, issue)
    run_round.ROUND_DIR.mkdir(exist_ok=True)  # git-ignored scratch space
    error_file = run_round.ROUND_DIR / "last-error.txt"
    reason = ""
    if code not in OUTCOMES and error_file.exists():
        reason = error_file.read_text(encoding="utf-8", errors="replace")
    comment = run_round.ROUND_DIR / "watch-comment.md"
    comment.write_text(outcome_comment(code, pr["url"] if pr else None, reason), encoding="utf-8")
    gh("issue", "comment", str(issue), "--body-file", str(comment))
    relabel(issue, label, RUNNING)
    log(f"watch: issue #{issue} finished with exit code {code} -> {label}")
    return code


def poll_once(owner: str) -> int:
    """Run a round for every queued issue. Returns how many rounds ran."""
    issues = json.loads(
        gh(
            "issue", "list", "--label", QUEUED, "--state", "open",
            "--limit", "30", "--json", "number,author",
        )
    )  # fmt: skip
    queued = pick_queued(issues, owner)
    skipped = len(issues) - len(queued)
    if skipped:
        log(f"watch: ignoring {skipped} queued issue(s) not opened by {owner}")
    for issue in queued:
        back_to_clean_main()
        run_issue(issue)
    return len(queued)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run a round for every issue labelled 'queued'.")
    parser.add_argument("--interval", type=int, default=60, help="seconds between checks")
    parser.add_argument("--once", action="store_true", help="check once and exit")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    interval = max(args.interval, MIN_INTERVAL_SECONDS)
    try:
        repo = gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()
        owner = repo.split("/", 1)[0]
        ensure_labels()
        back_to_clean_main()
        report_agents()
    except RoundError as error:
        print(f"[round] watch: cannot start: {error}", file=sys.stderr)
        return 2
    keep_awake()
    log(f"watch: waiting for issues labelled '{QUEUED}' in {repo} (Ctrl+C to stop)")
    try:
        while True:
            try:
                poll_once(owner)
            except RoundError as error:
                # A network hiccup or a stuck checkout must not end the watch.
                print(f"[round] watch: {error}", file=sys.stderr)
            if args.once:
                return 0
            time.sleep(interval)
    except KeyboardInterrupt:
        log("watch: stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
