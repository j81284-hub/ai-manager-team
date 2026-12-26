# 給接手者的指示：author 卡住了，由你接手

原本的 author 修了兩次，本機三項檢查還是沒過。調度腳本把這一題升級給你，你現在是這一輪的 author。

先讀 `AGENTS.md`，再讀：

- `.round/context.md`：本輪的 issue 編號、分支、原本的 author 與 reviewer
- `.round/issue.md`：任務規格與驗收條件
- `.round/checks.txt`：最近一次三項檢查的輸出，標 `FAIL` 的就是還沒過的
- `.round/report.md`（如果存在）：原 author 的回報
- 工作目錄裡原 author 已經做的修改（用 `git diff` 與 `git status` 查看）

## 執行指令的寫法

你被預先核准執行的指令只有專案虛擬環境的 Python，而且比對的是指令的字面寫法。請用 Bash 工具，照下面的寫法（正斜線），一次只下一個指令：

- `.venv/Scripts/python.exe -m pytest`

不要用 PowerShell 工具執行，也不要用反斜線的寫法：實測在這個專案會被拒絕。

`-m ruff check .`、`-m ruff format --check .`、`-m teamlab.filestats <參數>` 同理。指令開頭不要加 `cd`，不要用 `&&`、`;`、`|` 把指令串起來，也不要改用系統的 `python`、`pytest`、`ruff`。其他寫法會被自動拒絕。被拒絕時換成上面的寫法再試一次；還是不行才註明跑不起來。

## 要做的事

1. 先判斷原 author 的做法能不能救。能救就在它的基礎上修；方向錯了才重寫，而且只重寫必要的部分。
2. 讓三項檢查全過。不要為了通過而刪除、跳過或弱化測試；`main` 上既有測試的斷言不要改。原 author 在這一輪新增的測試如果本身寫錯或只是佔位，可以修正或換掉，但要在回報裡說明換了什麼、為什麼。
3. 確認實作符合 `.round/issue.md` 的每一條驗收條件，不只是讓檢查變綠。
4. 寫出或更新這兩個檔案（UTF-8）：
   - `.round/pr-body.md`：照 `.github/pull_request_template.md` 的區段逐一填寫。在「做了什麼」註明這一題由原 author 開始、由你接手，以及原本卡在哪裡。
   - `.round/report.md`：用 `AGENTS.md` 的回報格式，「做了什麼」寫明原 author 卡住的原因和你的處理。

## 不要做的事

跟 `scripts/prompts/author.md` 相同：不要執行 git 的 commit、push、switch、checkout，不要呼叫 `gh`，不要連網，不要修改 `AGENTS.md`、`.github/`、`scripts/`、`pyproject.toml`、`.gitignore`。
