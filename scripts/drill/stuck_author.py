"""Stand-in author for the escalation drill. It never gets the checks green.

Use it to rehearse the hand-over to the escalation agent on a real issue:

    .venv\\Scripts\\python.exe scripts\\run_round.py <issue> --author drill-stuck

It writes one placeholder test that fails, reports that it is stuck, and changes
nothing when asked to fix. It is not a real agent and must never be the default author.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROUND = ROOT / ".round"
PLACEHOLDER = ROOT / "tests" / "test_drill_placeholder.py"

PLACEHOLDER_TEST = '''"""Placeholder written by the stand-in author of the escalation drill."""


def test_feature_is_implemented():
    raise AssertionError("the stand-in author did not implement the issue")
'''

REPORT = (
    "狀態：卡住\n"
    "做了什麼：我是升級演練用的替身 author（drill-stuck），沒有實作這一題。\n"
    "只新增了一個必定失敗的佔位測試 tests/test_drill_placeholder.py。\n"
    "證據：pytest 會在 tests/test_drill_placeholder.py 失敗。src/ 沒有任何改動。\n"
    "待董事長決定：無。接手者請照 .round/issue.md 從頭實作，\n"
    "並把這個佔位測試檔改寫成真正的測試（或改名、刪除）。\n"
)

PR_BODY = """## 對應 issue

（替身 author 沒有完成這一題，接手者請重寫這份 PR 說明）
"""


def main(argv: list[str]) -> int:
    prompt = argv[-1] if argv else ""
    ROUND.mkdir(exist_ok=True)
    if "author.md" in prompt:
        PLACEHOLDER.write_text(PLACEHOLDER_TEST, encoding="utf-8")
        (ROUND / "pr-body.md").write_text(PR_BODY, encoding="utf-8")
        (ROUND / "report.md").write_text(REPORT, encoding="utf-8")
        print("[drill-stuck] wrote a failing placeholder test and reported being stuck")
        return 0
    if "author-fix.md" in prompt:
        print("[drill-stuck] still stuck; nothing changed")
        return 0
    print(f"[drill-stuck] this stand-in only plays a stuck author; unexpected prompt: {prompt}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
