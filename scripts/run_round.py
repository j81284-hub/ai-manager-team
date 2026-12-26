"""Run one author/reviewer round for an issue, unattended.

The script is the orchestrator. It performs every git and GitHub operation
itself, as the person who launched it. The agents only edit files in the
working tree and write their outputs under ``.round/``; they never commit,
push, or talk to GitHub, so they need neither network access nor credentials.

Usage (from the repository root, with the project virtual environment):

    .venv\\Scripts\\python.exe scripts\\run_round.py 8 --author codex --reviewer agy

The script stops before merging. Merging stays with the chairman.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ROUND_DIR = ROOT / ".round"
# ROUND_AGENTS_FILE lets a test point the script at stand-in agents.
AGENTS_FILE = Path(os.environ.get("ROUND_AGENTS_FILE", ROOT / "scripts" / "agents.json"))
PROMPTS_DIR = "scripts/prompts"

# Paths an agent must never change. A round that touches one is aborted.
PROTECTED_PREFIXES = (
    "AGENTS.md",
    ".github/",
    "scripts/",
    "pyproject.toml",
    ".gitignore",
    ".gitattributes",
)

CHECKS = (
    ("ruff check", ["-m", "ruff", "check", "."]),
    ("ruff format --check", ["-m", "ruff", "format", "--check", "."]),
    ("pytest", ["-m", "pytest", "-q"]),
)

MAX_FIX_ATTEMPTS = 2
CI_POLL_SECONDS = 15
# GitHub needs a moment to register checks for a new push; polling sooner can
# read the previous commit's result.
CI_SETTLE_SECONDS = float(os.environ.get("ROUND_CI_SETTLE_SECONDS", "20"))
CI_TIMEOUT_SECONDS = 15 * 60
AGENT_TIMEOUT_SECONDS = 30 * 60


class RoundError(RuntimeError):
    """A condition that stops the round and needs the chairman."""


# --------------------------------------------------------------------------
# Pure helpers (unit tested)
# --------------------------------------------------------------------------


def slugify(text: str, fallback: str = "task") -> str:
    """Make a short ASCII branch slug from an issue title."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    slug = "-".join(words)[:40].strip("-")
    return slug or fallback


def parse_verdict(review_text: str) -> str:
    """Return ``clean`` or ``blocking`` from the first line of a review file."""
    first = review_text.lstrip("\ufeff").strip().splitlines()[0] if review_text.strip() else ""
    match = re.fullmatch(r"VERDICT:\s*(clean|blocking)", first.strip(), flags=re.IGNORECASE)
    if not match:
        raise RoundError(
            f"review.md must start with 'VERDICT: clean' or 'VERDICT: blocking'; found: {first!r}"
        )
    return match.group(1).lower()


def changed_paths(porcelain: str) -> list[str]:
    """Extract paths from ``git status --porcelain`` output."""
    paths: list[str] = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        entry = line[3:]
        if " -> " in entry:
            entry = entry.split(" -> ", 1)[1]
        paths.append(entry.strip().strip('"'))
    return paths


def protected_changes(paths: list[str]) -> list[str]:
    """Return the changed paths that agents are not allowed to touch."""
    hits = []
    for path in paths:
        normalized = path.replace("\\", "/")
        if any(
            normalized == prefix or normalized.startswith(prefix) for prefix in PROTECTED_PREFIXES
        ):
            hits.append(path)
    return hits


def pr_number_from_url(text: str) -> int:
    """Pull the PR number out of the URL printed by ``gh pr create``."""
    match = re.search(r"/pull/(\d+)", text)
    if not match:
        raise RoundError(f"could not find a PR number in: {text!r}")
    return int(match.group(1))


def summarize_checks(checks: list[dict]) -> str:
    """Reduce ``gh pr checks --json bucket`` rows to pass / fail / pending."""
    if not checks:
        return "pending"
    buckets = {row.get("bucket", "pending") for row in checks}
    if buckets & {"fail", "cancel"}:
        return "fail"
    if buckets <= {"pass", "skipping"}:
        return "pass"
    return "pending"


# --------------------------------------------------------------------------
# Process helpers
# --------------------------------------------------------------------------


def log(message: str) -> None:
    print(f"[round] {message}", flush=True)


def resolve(tool: str) -> str:
    path = shutil.which(tool)
    if not path:
        raise RoundError(f"'{tool}' was not found on PATH")
    return path


def run(args: list[str], *, check: bool = True, capture: bool = True) -> str:
    """Run a command in the repo root and return its stdout."""
    args = [resolve(args[0]), *args[1:]]
    result = subprocess.run(
        args,
        cwd=ROOT,
        capture_output=capture,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RoundError(f"command failed ({result.returncode}): {' '.join(args[1:])}\n{detail}")
    return (result.stdout or "") if capture else ""


def git(*args: str, check: bool = True) -> str:
    return run(["git", *args], check=check)


def gh(*args: str, check: bool = True) -> str:
    return run(["gh", *args], check=check)


def write(name: str, text: str) -> None:
    (ROUND_DIR / name).write_text(text, encoding="utf-8")


def read(name: str) -> str:
    path = ROUND_DIR / name
    if not path.exists():
        raise RoundError(f"expected the agent to write .round/{name}, but it is missing")
    return path.read_text(encoding="utf-8")


# --------------------------------------------------------------------------
# Steps
# --------------------------------------------------------------------------


def load_agents() -> dict:
    return json.loads(AGENTS_FILE.read_text(encoding="utf-8"))


def run_agent(agents: dict, name: str, prompt_file: str) -> None:
    """Start an agent headlessly and wait for it to finish.

    The agent's output is left attached to this terminal on purpose: some
    CLIs drop their output when stdout is not a terminal. Results come back
    through files under .round/ instead.
    """
    if name not in agents:
        raise RoundError(f"unknown agent '{name}'; known: {', '.join(agents)}")
    prompt = (
        f"Read the file {PROMPTS_DIR}/{prompt_file} and follow it exactly. "
        "The context for this run is in the .round folder."
    )
    command = [*agents[name]["command"], prompt]
    command[0] = resolve(command[0])
    log(f"starting {name} with {prompt_file} (this can take several minutes)")
    try:
        result = subprocess.run(command, cwd=ROOT, check=False, timeout=AGENT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise RoundError(
            f"{name} did not finish within {AGENT_TIMEOUT_SECONDS // 60} min"
        ) from error
    if result.returncode != 0:
        raise RoundError(f"{name} exited with code {result.returncode}")


def run_checks() -> tuple[bool, str]:
    """Format, then run the three checks. Returns (all passed, combined output)."""
    subprocess.run(
        [sys.executable, "-m", "ruff", "format", "."],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    passed = True
    chunks = []
    for label, args in CHECKS:
        result = subprocess.run(
            [sys.executable, *args],
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        status = "PASS" if result.returncode == 0 else "FAIL"
        passed = passed and result.returncode == 0
        output = ((result.stdout or "") + (result.stderr or "")).strip()
        chunks.append(f"## {label}: {status}\n\n{output[-4000:]}\n")
        log(f"{label}: {status}")
    return passed, "\n".join(chunks)


def guard_protected() -> None:
    hits = protected_changes(changed_paths(git("status", "--porcelain")))
    if hits:
        raise RoundError(
            "an agent changed protected paths (red line), nothing was committed:\n  "
            + "\n  ".join(hits)
        )


def guard_unchanged(who: str) -> None:
    dirty = changed_paths(git("status", "--porcelain"))
    if dirty:
        raise RoundError(
            f"{who} was supposed to be read-only but the working tree changed:\n  "
            + "\n  ".join(dirty)
        )


def author_until_green(agents: dict, author: str, first_prompt: str) -> str:
    """Run the author, then loop on check failures. Returns the checks output."""
    run_agent(agents, author, first_prompt)
    for attempt in range(MAX_FIX_ATTEMPTS + 1):
        guard_protected()
        passed, output = run_checks()
        write("checks.txt", output)
        if passed:
            return output
        if attempt == MAX_FIX_ATTEMPTS:
            break
        log(f"checks failed, asking {author} to fix (attempt {attempt + 1}/{MAX_FIX_ATTEMPTS})")
        run_agent(agents, author, "author-fix.md")
    raise RoundError(
        f"local checks still fail after {MAX_FIX_ATTEMPTS} fix attempts; see .round/checks.txt"
    )


def commit_and_push(branch: str, message: str) -> bool:
    git("add", "-A")
    if not git("status", "--porcelain").strip():
        return False
    identity = []
    if not git("config", "user.name", check=False).strip():
        login = gh("api", "user", "--jq", ".login").strip()
        identity = [
            "-c",
            f"user.name={login}",
            "-c",
            f"user.email={login}@users.noreply.github.com",
        ]
    git(*identity, "commit", "-m", message)
    git("push", "-u", "origin", branch)
    return True


def wait_for_ci(pr: int) -> None:
    log(f"waiting for CI on PR #{pr}")
    time.sleep(CI_SETTLE_SECONDS)
    deadline = time.monotonic() + CI_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        raw = gh("pr", "checks", str(pr), "--json", "name,bucket", check=False).strip()
        state = summarize_checks(json.loads(raw)) if raw.startswith("[") else "pending"
        if state == "pass":
            log("CI passed")
            return
        if state == "fail":
            raise RoundError(f"CI failed on PR #{pr}; open the PR to see the log")
        time.sleep(CI_POLL_SECONDS)
    raise RoundError(f"CI on PR #{pr} did not finish within {CI_TIMEOUT_SECONDS // 60} min")


def write_context(**fields: object) -> None:
    lines = ["# Round context (written by scripts/run_round.py)", ""]
    lines += [f"- {key}: {value}" for key, value in fields.items()]
    write("context.md", "\n".join(lines) + "\n")


def run_round(args: argparse.Namespace) -> int:
    agents = load_agents()
    for name in (args.author, args.reviewer):
        if name not in agents:
            raise RoundError(f"unknown agent '{name}'; known: {', '.join(agents)}")
    if args.author == args.reviewer:
        raise RoundError("author and reviewer must be different agents")
    for module in ("ruff", "pytest"):
        probe = subprocess.run([sys.executable, "-m", module, "--version"], capture_output=True)
        if probe.returncode != 0:
            raise RoundError(
                f"{module} is not available in this Python; run the script with the "
                "project virtual environment (.venv)"
            )

    # --- preflight -----------------------------------------------------
    if changed_paths(git("status", "--porcelain")):
        raise RoundError("the working tree is not clean; commit or discard changes first")
    git("switch", "main")
    git("pull", "--ff-only")

    issue = json.loads(gh("issue", "view", str(args.issue), "--json", "title,body,state,author"))
    repo = gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()
    owner = repo.split("/", 1)[0]
    if issue["state"] != "OPEN":
        raise RoundError(f"issue #{args.issue} is not open")
    if issue["author"]["login"] != owner:
        raise RoundError(
            f"issue #{args.issue} was opened by {issue['author']['login']}, not the repo "
            f"owner {owner}; only the owner's issues are treated as tasks"
        )

    branch = f"task/{args.issue}-{args.slug or slugify(issue['title'])}"
    log(f"issue #{args.issue}: {issue['title']}")
    log(f"author={args.author} reviewer={args.reviewer} branch={branch}")

    if ROUND_DIR.exists():
        shutil.rmtree(ROUND_DIR)
    ROUND_DIR.mkdir()
    git("switch", "-c", branch)
    write("issue.md", f"# {issue['title']}\n\n{issue['body']}\n")
    write_context(
        issue=args.issue,
        branch=branch,
        author=args.author,
        reviewer=args.reviewer,
        review_round=0,
        pr="not opened yet",
    )

    # --- author --------------------------------------------------------
    author_until_green(agents, args.author, "author.md")
    read("pr-body.md")
    message = f"{issue['title']} (#{args.issue})\n\nAuthor-agent: {args.author}"
    if not commit_and_push(branch, message):
        raise RoundError("the author made no changes; nothing to open a PR for")
    pr_url = gh(
        "pr", "create", "--base", "main", "--head", branch,
        "--title", issue["title"], "--body-file", str(ROUND_DIR / "pr-body.md"),
    )  # fmt: skip
    pr = pr_number_from_url(pr_url)
    log(f"opened PR #{pr}")
    wait_for_ci(pr)

    # --- review / reply loop --------------------------------------------
    verdict = "blocking"
    for review_round in range(1, args.max_review_rounds + 1):
        write_context(
            issue=args.issue,
            branch=branch,
            author=args.author,
            reviewer=args.reviewer,
            review_round=f"{review_round} of {args.max_review_rounds}",
            pr=pr,
        )
        write("diff.patch", git("diff", "main...HEAD"))
        review_file = ROUND_DIR / "review.md"
        if review_file.exists():
            review_file.replace(ROUND_DIR / "review-prev.md")
        run_agent(agents, args.reviewer, "reviewer.md")
        guard_unchanged(f"the reviewer ({args.reviewer})")
        review = read("review.md")
        verdict = parse_verdict(review)
        gh("pr", "review", str(pr), "--comment", "--body-file", str(review_file))
        log(f"review round {review_round}: {verdict}")
        if verdict == "clean":
            break
        if review_round == args.max_review_rounds:
            break

        reply_file = ROUND_DIR / "reply.md"
        if reply_file.exists():
            reply_file.unlink()
        author_until_green(agents, args.author, "author-reply.md")
        read("reply.md")
        pushed = commit_and_push(branch, f"Address review round {review_round} (#{args.issue})")
        gh("pr", "comment", str(pr), "--body-file", str(reply_file))
        if pushed:
            wait_for_ci(pr)

    # --- hand over -------------------------------------------------------
    url = f"https://github.com/{repo}/pull/{pr}"
    if verdict == "clean":
        log(f"DONE. PR #{pr} is ready for the chairman to merge: {url}")
        return 0
    log(
        f"STOPPED. PR #{pr} still has blocking review items after "
        f"{args.max_review_rounds} rounds. The chairman needs to rule: {url}"
    )
    return 3


def reset_after_failure() -> int:
    """Throw away an unfinished round and go back to a clean main."""
    branch = git("branch", "--show-current").strip()
    if not branch.startswith("task/"):
        raise RoundError(
            f"--reset only works on a task/ branch; you are on '{branch}', nothing was changed"
        )
    git("reset", "--hard")
    git("clean", "-fd")
    git("switch", "main")
    git("branch", "-D", branch)
    log(f"deleted local branch {branch}")
    if ROUND_DIR.exists():
        shutil.rmtree(ROUND_DIR)
    log("working tree is clean and on main")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run one author/reviewer round for an issue.")
    parser.add_argument("issue", type=int, nargs="?", help="issue number to work on")
    parser.add_argument("--author", help="agent name from scripts/agents.json")
    parser.add_argument("--reviewer", help="agent name from scripts/agents.json")
    parser.add_argument("--slug", help="branch suffix; default is derived from the issue title")
    parser.add_argument("--max-review-rounds", type=int, default=2)
    parser.add_argument(
        "--reset",
        action="store_true",
        help="discard an unfinished round's local changes and return to main",
    )
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    if not args.reset and (args.issue is None or not args.author or not args.reviewer):
        parser.error("issue, --author and --reviewer are required (or use --reset)")
    try:
        if args.reset:
            return reset_after_failure()
        return run_round(args)
    except RoundError as error:
        print(f"\n[round] STOPPED: {error}", file=sys.stderr)
        print(
            "[round] Nothing was merged. To discard this attempt and start over, run this "
            "script with --reset.",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
