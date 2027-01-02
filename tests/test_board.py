"""The office board is plain HTML and JavaScript, so CI cannot run it.

These checks only make sure the page and the round script keep agreeing on the
label names they share.
"""

import re
from pathlib import Path

import run_round
import watch

BOARD = Path(__file__).resolve().parent.parent / "board" / "index.html"


def board_text() -> str:
    return BOARD.read_text(encoding="utf-8")


def test_board_knows_every_phase_the_round_script_can_set():
    block = re.search(r"const PHASE = \{(.*?)\n\};", board_text(), re.S)
    assert block, "the PHASE table was not found in board/index.html"
    known = set(re.findall(r"^\s*(\w+): \{", block.group(1), re.M))
    assert known == set(run_round.PHASES)


def test_board_uses_the_same_status_labels_as_the_watcher():
    text = board_text()
    for label in (watch.QUEUED, watch.RUNNING, watch.READY, watch.ATTENTION):
        assert f'"{label}"' in text
    assert f'startsWith("{run_round.PHASE_PREFIX}")' in text


def test_board_reads_this_repository():
    assert re.search(r'repo: "[\w.-]+/ai-manager-team"', board_text())
