# 給 author 的指示（由調度腳本執行）

你是本輪的 author。先讀 `AGENTS.md`，再讀：

- `.round/context.md`：本輪的 issue 編號、分支、author 與 reviewer
- `.round/issue.md`：任務規格與驗收條件

這一輪由調度腳本 `scripts/run_round.py` 負責所有 git 與 GitHub 操作。分支已經建好，你現在就在上面。

## 不要做的事

- 不要執行 `git commit`、`git push`、`git switch`、`git checkout`，也不要呼叫 `gh`。
- 不要連網。
- 不要修改 `AGENTS.md`、`.github/`、`scripts/`、`pyproject.toml`、`.gitignore`。動到這些檔案，腳本會中止這一輪。
- 不要修改 `.round/context.md` 和 `.round/issue.md`。

## 要做的事

1. 依規格修改程式並補測試。只改任務需要的檔案，規格沒寫到的事不要順手做。
2. 照 `AGENTS.md` 的方式跑本機三項檢查，盡量修到全過。跑不起來就照實寫進回報。腳本之後會自己再跑一次當作關卡，沒過會把結果交回給你修。
3. 寫出這兩個檔案（UTF-8）：
   - `.round/pr-body.md`：PR 內文。照 `.github/pull_request_template.md` 的區段逐一填寫，每個區段都要保留，沒有內容就寫「無」。「對應 issue」寫 `Closes #<issue 編號>`。author、reviewer 照 context 填，舉證輪次寫 `0 / 2`。
   - `.round/report.md`：用 `AGENTS.md` 的回報格式。

碰到 `AGENTS.md` 的紅線就停手，把原因寫進 `.round/report.md`，狀態寫「碰到紅線」。
