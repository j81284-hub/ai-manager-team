# 給 author 的指示：本機檢查沒過，請修正

你是本輪的 author。調度腳本剛跑完本機三項檢查，有項目沒過。

先讀：

- `.round/checks.txt`：三項檢查的輸出，標 `FAIL` 的就是要修的
- `.round/context.md`、`.round/issue.md`：本輪的任務

## 要做的事

1. 找出失敗原因並修正。修的是你這一輪的改動，不要為了讓檢查通過而刪除、跳過或弱化測試。
2. 更新 `.round/report.md`，寫明修了什麼。

## 不要做的事

跟 `scripts/prompts/author.md` 相同：不要執行 git 的 commit、push、switch、checkout，不要呼叫 `gh`，不要連網，不要修改 `AGENTS.md`、`.github/`、`scripts/`、`pyproject.toml`、`.gitignore`。
