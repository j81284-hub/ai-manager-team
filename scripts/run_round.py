"""Run one author/reviewer round for an issue, unattended.

The script is the orchestrator. It performs every git and GitHub operation
itself, as the person who launched it. The agents only edit files in the
working tree and write their outputs under ``.round/``; they never commit,
push, or talk to GitHub, so they need neither network access nor credentials.

Usage (from the repository root, with the project virtual environment):

    .venv\\Scripts\\python.exe scripts\\run_round.py 8

Who writes, who reviews, who takes over when the author is stuck and who
verifies before merge are set under "roles" in scripts/agents.json. --author
and --reviewer override the first two for one run.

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
MAX_CI_FIX_ATTEMPTS = 2
CI_LOG_MAX_CHARS = 20_000
CI_POLL_SECONDS = 15
# GitHub needs a moment to register checks for a new push; polling sooner can
# read the previous commit's result.
CI_SETTLE_SECONDS = float(os.environ.get("ROUND_CI_SETTLE_SECONDS", "20"))
CI_TIMEOUT_SECONDS = 15 * 60

# The step a round is at, shown on the issue as a "phase:<name>" label so the
# office board (board/index.html) can tell who has the task right now.
PHASE_PREFIX = "phase:"
PHASE_COLOR = "c5def5"
PHASES = {
    "author": "The author is writing",
    "checks": "Local checks are running",
    "fix": "The author is fixing check, CI or review findings",
    "ci": "Waiting for CI",
    "review": "The reviewer is reading",
    "escalation": "The escalation agent has the work",
    "verify": "The verifier is checking before merge",
}
AGENT_TIMEOUT_SECONDS = 30 * 60


class RoundError(RuntimeError):
    """A condition that stops the round and needs the chairman."""


class AgentFailed(RoundError):
    """An agent could not be started, timed out, or exited with an error."""


class CIFailed(RoundError):
    """CI reported a failure for the pull request's latest commit."""


# --------------------------------------------------------------------------
# Pure helpers (unit tested)
# --------------------------------------------------------------------------


def slugify(text: str, fallback: str = "task") -> str:
    """Make a short ASCII branch slug from an issue title."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    slug = "-".join(words)[:40].strip("-")
    return slug or fallback


def parse_first_line(text: str, label: str, choices: tuple[str, ...], filename: str) -> str:
    """Read a ``LABEL: choice`` marker from the first non-blank line of a file."""
    first = text.lstrip("\ufeff").strip().splitlines()[0] if text.strip() else ""
    pattern = rf"{label}:\s*({'|'.join(choices)})"
    match = re.fullmatch(pattern, first.strip(), flags=re.IGNORECASE)
    if not match:
        expected = " or ".join(f"'{label}: {choice}'" for choice in choices)
        raise RoundError(f"{filename} must start with {expected}; found: {first!r}")
    return match.group(1).lower()


def parse_verdict(review_text: str) -> str:
    """Return ``clean`` or ``blocking`` from the first line of a review file."""
    return parse_first_line(review_text, "VERDICT", ("clean", "blocking"), "review.md")


def parse_verify(verify_text: str) -> str:
    """Return ``pass`` or ``concerns`` from the first line of a verification file."""
    return parse_first_line(verify_text, "VERIFY", ("pass", "concerns"), "verify.md")


def split_config(raw: dict) -> tuple[dict, dict]:
    """Return (agents, roles) from agents.json, accepting the older flat layout."""
    if "agents" in raw:
        return raw["agents"], dict(raw.get("roles", {}))
    return raw, {}


def removed_test_lines(diff_text: str) -> list[str]:
    """List the lines a diff removes from files under tests/.

    Imports, comments and blank lines are ignored. Anything left is an
    existing test that was changed or deleted, which the chairman should see.
    """
    hits: list[str] = []
    path = ""
    in_hunk = False
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            path = line.rsplit(" b/", 1)[-1]
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif in_hunk and line.startswith("-") and path.startswith("tests/"):
            text = line[1:].strip()
            if text and not text.startswith(("import ", "from ", "#")):
                hits.append(f"{path}: {text}")
    return hits


def script_checks_markdown(removed: list[str]) -> str:
    """Describe the script's own mechanical findings for the PR."""
    lines = ["## Script checks", ""]
    if removed:
        lines.append("Existing test lines removed or changed by this PR:")
        lines += [f"- `{entry}`" for entry in removed[:40]]
        if len(removed) > 40:
            lines.append(f"- ... and {len(removed) - 40} more")
    else:
        lines.append("No existing test lines were removed or changed.")
    return "\n".join(lines) + "\n"


def expand_command(command: list[str]) -> list[str]:
    """Replace the ``{python}`` placeholder with the interpreter running this script."""
    return [sys.executable if part == "{python}" else part for part in command]


def next_free_branch(base: str, taken: set[str]) -> str:
    """Return ``base``, or ``base-2``, ``base-3``... when earlier attempts used the name."""
    if base not in taken:
        return base
    attempt = 2
    while f"{base}-{attempt}" in taken:
        attempt += 1
    return f"{base}-{attempt}"


def missing_agents(agents: dict, roles: dict) -> dict[str, list[str]]:
    """Map each configured agent whose command is not on PATH to the roles it holds."""
    missing: dict[str, list[str]] = {}
    for role, name in roles.items():
        if name in agents and not shutil.which(expand_command(agents[name]["command"])[0]):
            missing.setdefault(name, []).append(role)
    return missing


def build_prompt(agent: dict, prompt_file: str) -> str:
    """Build the one-line instruction an agent is started with."""
    prompt = (
        f"Read the file {PROMPTS_DIR}/{prompt_file} and follow it exactly. "
        "The context for this run is in the .round folder."
    )
    if agent.get("notes"):
        prompt = (
            f"First read {agent['notes']}: it explains how to run commands in your "
            f"environment. Then {prompt[0].lower()}{prompt[1:]}"
        )
    return prompt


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


def phase_edit_args(issue: int, old: str | None, new: str | None) -> list[str]:
    """Build the ``gh issue edit`` arguments that swap one phase label for another."""
    args = ["issue", "edit", str(issue)]
    if old:
        args += ["--remove-label", PHASE_PREFIX + old]
    if new:
        args += ["--add-label", PHASE_PREFIX + new]
    return args


def work_phase(agent: str, escalation: str | None, first: bool) -> str:
    """Name the phase for an agent that is changing files."""
    if escalation and agent == escalation:
        return "escalation"
    return "author" if first else "fix"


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


# What set_phase() needs to remember between calls: which issue this round is
# for, which phase label it carries now, and who the escalation agent is.
_phase: dict = {"issue": None, "name": None, "escalation": None, "warned": False}


def set_phase(name: str | None) -> None:
    """Move the issue's phase label to ``name`` (None removes it).

    The label only feeds the office board. A label that cannot be changed must
    never stop a round, so failures are logged once and otherwise ignored.
    """
    issue = _phase["issue"]
    if issue is None or name == _phase["name"]:
        return
    args = phase_edit_args(issue, _phase["name"], name)
    try:
        try:
            gh(*args)
        except RoundError:
            if not name:
                raise
            # Most likely the label does not exist in this repo yet.
            gh(
                "label", "create", PHASE_PREFIX + name,
                "--color", PHASE_COLOR, "--description", PHASES[name], "--force",
            )  # fmt: skip
            gh(*args)
    except RoundError as error:
        if not _phase["warned"]:
            log(f"could not update the phase label on issue #{issue}; the board may lag ({error})")
            _phase["warned"] = True
        return
    _phase["name"] = name


def start_phases(issue: int, labels: list[str], escalation: str | None) -> None:
    """Begin tracking phases for ``issue``, clearing labels a killed round left behind."""
    _phase.update(issue=issue, name=None, escalation=escalation, warned=False)
    for stale in [label for label in labels if label.startswith(PHASE_PREFIX)]:
        _phase["name"] = stale[len(PHASE_PREFIX) :]
        set_phase(None)


# --------------------------------------------------------------------------
# Steps
# --------------------------------------------------------------------------


def load_config() -> tuple[dict, dict]:
    return split_config(json.loads(AGENTS_FILE.read_text(encoding="utf-8")))


def optional_agent(agents: dict, name: str | None, role: str, busy: tuple[str, ...]) -> str | None:
    """Return the agent for an optional role, or None when it cannot be used."""
    if not name:
        return None
    if name not in agents:
        raise RoundError(f"role '{role}' names unknown agent '{name}'")
    if name in busy:
        log(f"{role}: '{name}' already has another role this round, skipping this step")
        return None
    if not shutil.which(expand_command(agents[name]["command"])[0]):
        log(f"{role}: '{name}' is not installed on this machine, skipping this step")
        return None
    return name


def run_agent(agents: dict, name: str, prompt_file: str) -> None:
    """Start an agent headlessly and wait for it to finish.

    The agent's output is left attached to this terminal on purpose: some
    CLIs drop their output when stdout is not a terminal. Results come back
    through files under .round/ instead.
    """
    if name not in agents:
        raise RoundError(f"unknown agent '{name}'; known: {', '.join(agents)}")
    prompt = build_prompt(agents[name], prompt_file)
    command = [*expand_command(agents[name]["command"]), prompt]
    command[0] = resolve(command[0])
    log(f"starting {name} with {prompt_file} (this can take several minutes)")
    try:
        result = subprocess.run(command, cwd=ROOT, check=False, timeout=AGENT_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise AgentFailed(
            f"{name} did not finish within {AGENT_TIMEOUT_SECONDS // 60} min"
        ) from error
    if result.returncode != 0:
        raise AgentFailed(f"{name} exited with code {result.returncode}")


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


def author_until_green(
    agents: dict, author: str, first_prompt: str, escalation: str | None = None
) -> str:
    """Run the author, then loop on check failures.

    When the author cannot get the checks green in MAX_FIX_ATTEMPTS tries, the
    escalation agent (if any) takes the work over and gets the same number of
    tries. Returns the name of the agent whose work finally passed.
    """
    set_phase(work_phase(author, _phase["escalation"], first_prompt == "author.md"))
    run_agent(agents, author, first_prompt)
    fixer = author
    attempts = 0
    while True:
        guard_protected()
        set_phase("checks")
        passed, output = run_checks()
        write("checks.txt", output)
        if passed:
            return fixer
        if attempts < MAX_FIX_ATTEMPTS:
            attempts += 1
            log(f"checks failed, asking {fixer} to fix (attempt {attempts}/{MAX_FIX_ATTEMPTS})")
            set_phase(work_phase(fixer, _phase["escalation"], False))
            run_agent(agents, fixer, "author-fix.md")
            continue
        if escalation and fixer != escalation:
            log(f"{fixer} could not get the checks green; escalating to {escalation}")
            fixer, attempts = escalation, 0
            set_phase("escalation")
            run_agent(agents, fixer, "escalation.md")
            continue
        who = f" by {fixer} after escalation" if fixer != author else ""
        raise RoundError(
            f"local checks still fail after {MAX_FIX_ATTEMPTS} fix attempts{who}; "
            "see .round/checks.txt"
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
    set_phase("ci")
    time.sleep(CI_SETTLE_SECONDS)
    deadline = time.monotonic() + CI_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        raw = gh("pr", "checks", str(pr), "--json", "name,bucket", check=False).strip()
        state = summarize_checks(json.loads(raw)) if raw.startswith("[") else "pending"
        if state == "pass":
            log("CI passed")
            return
        if state == "fail":
            raise CIFailed(f"CI failed on PR #{pr}; open the PR to see the log")
        time.sleep(CI_POLL_SECONDS)
    raise RoundError(f"CI on PR #{pr} did not finish within {CI_TIMEOUT_SECONDS // 60} min")


def tail_text(text: str, max_chars: int = CI_LOG_MAX_CHARS) -> str:
    """Keep the end of a long log, where the failure is, cut at a line boundary."""
    if len(text) <= max_chars:
        return text
    kept = text[-max_chars:]
    return "[... earlier output cut ...]\n" + kept[kept.find("\n") + 1 :]


def ci_failure_log(branch: str) -> str:
    """Fetch the failed steps' output of the CI run for the current commit."""
    sha = git("rev-parse", "HEAD").strip()
    raw = gh(
        "run", "list", "--branch", branch, "--limit", "10",
        "--json", "databaseId,headSha,conclusion", check=False,
    ).strip()  # fmt: skip
    runs = json.loads(raw) if raw.startswith("[") else []
    failed = [run for run in runs if run["headSha"] == sha and run["conclusion"] == "failure"]
    if not failed:
        return f"The CI log for commit {sha} could not be found. Open the PR to read it.\n"
    log_text = gh("run", "view", str(failed[0]["databaseId"]), "--log-failed", check=False)
    if not log_text.strip():
        return f"The CI log for commit {sha} was empty. Open the PR to read it.\n"
    return tail_text(log_text)


def wait_for_green_ci(
    agents: dict, acting: str, escalation: str | None, pr: int, branch: str, issue: int
) -> str:
    """Wait for CI; when it fails, hand its log back to be fixed.

    The local checks already passed, so a CI failure usually means the code or a
    test depends on the machine it ran on. ``acting`` gets MAX_CI_FIX_ATTEMPTS
    tries, then the escalation agent (if any) gets the same. Returns the name of
    the agent whose commit CI finally accepted.
    """
    fixer = acting
    attempts = 0
    while True:
        try:
            wait_for_ci(pr)
            return fixer
        except CIFailed:
            pass
        if attempts >= MAX_CI_FIX_ATTEMPTS:
            if escalation and fixer != escalation:
                log(f"{fixer} could not get CI green; escalating to {escalation}")
                fixer, attempts = escalation, 0
            else:
                raise RoundError(
                    f"CI still fails on PR #{pr} after {MAX_CI_FIX_ATTEMPTS} fix attempts "
                    f"by {fixer}; see .round/ci-failure.txt and the PR"
                )
        attempts += 1
        write("ci-failure.txt", ci_failure_log(branch))
        note = ROUND_DIR / "ci-fix.md"
        if note.exists():
            note.unlink()
        log(f"CI failed, asking {fixer} to fix (attempt {attempts}/{MAX_CI_FIX_ATTEMPTS})")
        fixer = author_until_green(
            agents, fixer, "author-ci-fix.md", escalation if fixer == acting else None
        )
        read("ci-fix.md")
        if not commit_and_push(branch, f"Fix CI failure (#{issue})\n\nFixed-by: {fixer}"):
            raise RoundError(
                f"CI failed on PR #{pr} and {fixer} changed nothing; see .round/ci-failure.txt"
            )
        gh("pr", "comment", str(pr), "--body-file", str(note))


def write_context(**fields: object) -> None:
    lines = ["# Round context (written by scripts/run_round.py)", ""]
    lines += [f"- {key}: {value}" for key, value in fields.items()]
    write("context.md", "\n".join(lines) + "\n")


def run_round(args: argparse.Namespace) -> int:
    agents, roles = load_config()
    author = args.author or roles.get("author")
    reviewer = args.reviewer or roles.get("reviewer")
    if not author or not reviewer:
        raise RoundError(
            "no author or reviewer: set them under 'roles' in scripts/agents.json "
            "or pass --author and --reviewer"
        )
    for name in (author, reviewer):
        if name not in agents:
            raise RoundError(f"unknown agent '{name}'; known: {', '.join(agents)}")
    if author == reviewer:
        raise RoundError("author and reviewer must be different agents")
    escalation = optional_agent(agents, roles.get("escalation"), "escalation", (author,))
    verifier = optional_agent(agents, roles.get("verifier"), "verifier", (author, reviewer))
    stand_in = optional_agent(
        agents, roles.get("reviewer_fallback"), "reviewer_fallback", (author, reviewer)
    )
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

    issue = json.loads(
        gh("issue", "view", str(args.issue), "--json", "title,body,state,author,labels")
    )
    repo = gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()
    owner = repo.split("/", 1)[0]
    if issue["state"] != "OPEN":
        raise RoundError(f"issue #{args.issue} is not open")
    if issue["author"]["login"] != owner:
        raise RoundError(
            f"issue #{args.issue} was opened by {issue['author']['login']}, not the repo "
            f"owner {owner}; only the owner's issues are treated as tasks"
        )

    base = f"task/{args.issue}-{args.slug or slugify(issue['title'])}"
    local = git("branch", "--list", f"task/{args.issue}-*", "--format", "%(refname:short)")
    remote = git("ls-remote", "--heads", "origin", f"task/{args.issue}-*")
    taken = set(local.split()) | {
        line.split("refs/heads/", 1)[1] for line in remote.splitlines() if "refs/heads/" in line
    }
    branch = next_free_branch(base, taken)
    if branch != base:
        log(f"an earlier attempt already used {base}; this attempt uses {branch}")
    log(f"issue #{args.issue}: {issue['title']}")
    log(f"author={author} reviewer={reviewer} branch={branch}")
    log(f"escalation={escalation or 'none'} verifier={verifier or 'none'}")
    log(f"reviewer_fallback={stand_in or 'none'}")

    if ROUND_DIR.exists():
        shutil.rmtree(ROUND_DIR)
    ROUND_DIR.mkdir()
    git("switch", "-c", branch)
    start_phases(args.issue, [label["name"] for label in issue.get("labels", [])], escalation)
    write("issue.md", f"# {issue['title']}\n\n{issue['body']}\n")
    write_context(
        issue=args.issue,
        branch=branch,
        author=author,
        reviewer=reviewer,
        review_round=0,
        pr="not opened yet",
    )

    # --- author --------------------------------------------------------
    escalated_to = None
    replaced_reviewer = None
    fixer = author_until_green(agents, author, "author.md", escalation)
    if fixer != author:
        escalated_to = fixer
    read("pr-body.md")
    message = f"{issue['title']} (#{args.issue})\n\nAuthor-agent: {author}"
    if escalated_to:
        message += f"\nEscalated-to: {escalated_to}"
    if not commit_and_push(branch, message):
        raise RoundError("the author made no changes; nothing to open a PR for")
    pr_url = gh(
        "pr", "create", "--base", "main", "--head", branch,
        "--title", issue["title"], "--body-file", str(ROUND_DIR / "pr-body.md"),
    )  # fmt: skip
    pr = pr_number_from_url(pr_url)
    log(f"opened PR #{pr}")
    acting = escalated_to or author
    fixer = wait_for_green_ci(
        agents, acting, None if escalated_to else escalation, pr, branch, args.issue
    )
    if fixer != acting:
        escalated_to = fixer

    # --- review / reply loop --------------------------------------------
    verdict = "blocking"
    for review_round in range(1, args.max_review_rounds + 1):
        write_context(
            issue=args.issue,
            branch=branch,
            author=author,
            taken_over_by=escalated_to or "nobody",
            reviewer=reviewer,
            review_round=f"{review_round} of {args.max_review_rounds}",
            pr=pr,
        )
        write("diff.patch", git("diff", "main...HEAD"))
        review_file = ROUND_DIR / "review.md"
        if review_file.exists():
            review_file.replace(ROUND_DIR / "review-prev.md")
        set_phase("review")
        try:
            run_agent(agents, reviewer, "reviewer.md")
        except AgentFailed as error:
            # The reviewer could not run at all (quota, crash, timeout). Let the
            # stand-in review instead of losing the whole round, unless it wrote
            # part of this PR.
            guard_unchanged(f"the reviewer ({reviewer})")
            if not stand_in or stand_in == reviewer or stand_in == escalated_to:
                raise
            log(f"the reviewer could not run ({error}); {stand_in} reviews this round instead")
            replaced_reviewer, reviewer = reviewer, stand_in
            if escalation == reviewer:
                # It cannot take the code over and review it too.
                escalation = None
            write_context(
                issue=args.issue,
                branch=branch,
                author=author,
                taken_over_by=escalated_to or "nobody",
                reviewer=reviewer,
                review_round=f"{review_round} of {args.max_review_rounds}",
                pr=pr,
            )
            run_agent(agents, reviewer, "reviewer.md")
        guard_unchanged(f"the reviewer ({reviewer})")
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
        # Once someone has taken over, that agent owns the code and answers the review.
        acting = escalated_to or author
        fixer = author_until_green(
            agents, acting, "author-reply.md", None if escalated_to else escalation
        )
        if fixer != acting:
            escalated_to = fixer
        read("reply.md")
        pushed = commit_and_push(branch, f"Address review round {review_round} (#{args.issue})")
        gh("pr", "comment", str(pr), "--body-file", str(reply_file))
        if pushed:
            acting = escalated_to or author
            fixer = wait_for_green_ci(
                agents, acting, None if escalated_to else escalation, pr, branch, args.issue
            )
            if fixer != acting:
                escalated_to = fixer

    url = f"https://github.com/{repo}/pull/{pr}"
    if escalated_to:
        log(f"note: {author} got stuck on the checks and {escalated_to} took over")
    if replaced_reviewer:
        log(f"note: {replaced_reviewer} could not review, so {reviewer} reviewed instead")

    # --- still blocking: ask for advice, then hand to the chairman -------
    if verdict != "clean":
        if escalation and escalation == escalated_to:
            log(f"{escalation} wrote part of this PR, so it was not asked for ruling advice")
        elif escalation:
            set_phase("escalation")
            run_agent(agents, escalation, "arbiter.md")
            guard_unchanged(f"the arbiter ({escalation})")
            read("advice.md")
            gh("pr", "comment", str(pr), "--body-file", str(ROUND_DIR / "advice.md"))
            log(f"{escalation} posted ruling advice on the PR")
        log(
            f"STOPPED. PR #{pr} still has blocking review items after "
            f"{args.max_review_rounds} rounds. The chairman needs to rule: {url}"
        )
        return 3

    # --- verification before hand-over -----------------------------------
    write("diff.patch", git("diff", "main...HEAD"))
    removed = removed_test_lines(read("diff.patch"))
    write("script-checks.md", script_checks_markdown(removed))
    outcome = "concerns" if removed else "pass"
    if verifier and verifier in (escalated_to, reviewer):
        # The verifier ended up writing or reviewing this PR, so it cannot also
        # be the independent check on it.
        if verifier == reviewer:
            why = (
                f"`{verifier}` stood in as reviewer because `{replaced_reviewer}` could not "
                "run, so it did not also verify the PR it reviewed."
            )
            did = "reviewed"
        else:
            why = (
                f"`{verifier}` took over as author after the original author got stuck, so "
                "it did not verify its own work."
            )
            did = "wrote part of"
        note = (
            script_checks_markdown(removed)
            + f"\n**No independent verification this round.** {why} "
            "The chairman should read this PR more closely than usual.\n"
        )
        write("script-checks.md", note)
        gh("pr", "comment", str(pr), "--body-file", str(ROUND_DIR / "script-checks.md"))
        log(f"{verifier} {did} this PR, so it was not used as the verifier")
        outcome = "concerns"
    elif verifier:
        set_phase("verify")
        run_agent(agents, verifier, "verifier.md")
        guard_unchanged(f"the verifier ({verifier})")
        outcome = parse_verify(read("verify.md"))
        gh("pr", "comment", str(pr), "--body-file", str(ROUND_DIR / "verify.md"))
        log(f"verification by {verifier}: {outcome}")
    elif roles.get("verifier"):
        # A verifier is configured but could not be used. Say so instead of
        # letting a round without verification look like one that passed it.
        wanted = roles["verifier"]
        note = (
            script_checks_markdown(removed)
            + f"\n**No independent verification this round.** The verifier `{wanted}` could "
            "not be used on the machine that ran this round (not found in that terminal, or "
            "it already had another role). The chairman should read this PR more closely "
            "than usual.\n"
        )
        write("script-checks.md", note)
        gh("pr", "comment", str(pr), "--body-file", str(ROUND_DIR / "script-checks.md"))
        log(f"the verifier '{wanted}' was not available, so this round was not verified")
        outcome = "concerns"
    elif removed:
        gh("pr", "comment", str(pr), "--body-file", str(ROUND_DIR / "script-checks.md"))
        log("script checks found changed existing tests; posted them on the PR")

    # --- hand over -------------------------------------------------------
    if outcome == "pass":
        log(f"DONE. PR #{pr} is ready for the chairman to merge: {url}")
        return 0
    log(
        f"DONE WITH CONCERNS. PR #{pr} passed review, but read the verification "
        f"notes on the PR before merging: {url}"
    )
    return 4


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
    parser.add_argument("--author", help="override the author role for this run")
    parser.add_argument("--reviewer", help="override the reviewer role for this run")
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
    if not args.reset and args.issue is None:
        parser.error("an issue number is required (or use --reset)")
    try:
        if args.reset:
            return reset_after_failure()
        return run_round(args)
    except RoundError as error:
        # Kept on disk so watch.py can pass the reason on to someone who is not at this screen.
        ROUND_DIR.mkdir(exist_ok=True)
        (ROUND_DIR / "last-error.txt").write_text(str(error), encoding="utf-8")
        print(f"\n[round] STOPPED: {error}", file=sys.stderr)
        print(
            "[round] Nothing was merged. To discard this attempt and start over, run this "
            "script with --reset.",
            file=sys.stderr,
        )
        return 2
    finally:
        # However the round ended, nobody is working on the issue any more.
        set_phase(None)


if __name__ == "__main__":
    raise SystemExit(main())
