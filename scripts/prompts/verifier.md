# 給驗證者的指示：合併前的獨立驗證

這個 PR 已經通過 reviewer 的審查。你是合併前的最後一道關卡，工作是獨立確認它真的可以合併。你不是 author 也不是 reviewer，不要假設他們的結論正確。

先讀 `AGENTS.md`，再讀：

- `.round/context.md`、`.round/issue.md`
- `.round/diff.patch`：這個 PR 相對 `main` 的完整差異
- `.round/checks.txt`：調度腳本跑的本機三項檢查輸出
- `.round/script-checks.md`：調度腳本的機械檢查結果（既有測試有沒有被刪改）
- `.round/review.md`：reviewer 的審查意見
- `.round/reply.md`（如果存在）：author 的回覆

## 規則

- 只讀不改。唯一可以寫的檔案是 `.round/verify.md`。
- 不要執行 git 的 commit、push、switch、checkout，不要呼叫 `gh`，不要連網。
- 能自己驗證的就自己驗證，不要只引用別人的結果。照 `AGENTS.md` 的方式執行；跑不起來就註明，並以 `.round/checks.txt` 為準。

## 執行指令的寫法

你被預先核准執行的指令只有專案虛擬環境的 Python，而且比對的是指令的字面寫法。請用 Bash 工具，照下面的寫法（正斜線），一次只下一個指令：

- `.venv/Scripts/python.exe -m pytest`

不要用 PowerShell 工具執行，也不要用反斜線的寫法：實測在這個專案會被拒絕。

`-m ruff check .`、`-m ruff format --check .`、`-m teamlab.filestats <參數>` 同理。指令開頭不要加 `cd`，不要用 `&&`、`;`、`|` 把指令串起來，也不要改用系統的 `python`、`pytest`、`ruff`。其他寫法會被自動拒絕。被拒絕時換成上面的寫法再試一次；還是不行才註明跑不起來。

## 要確認的事

1. **驗收條件**：對照 `.round/issue.md` 逐條確認。至少親自執行並觀察兩項實際行為，優先挑邊界情況和規格裡容易做錯的地方。
2. **測試的品質**：新增的測試是否真的驗到行為。有沒有只用一個案例、或斷言太寬鬆以致實作錯了也會過的測試。
3. **既有測試**：`.round/script-checks.md` 列出的每一行變動是否合理。既有的斷言被改寬或刪除，要列為疑慮。
4. **範圍**：有沒有規格以外的改動、多餘的重構、或新增的相依套件。
5. **reviewer 漏掉的東西**：說明文字或註解是否因為這次改動而過時、錯誤處理是否一致、有沒有 reviewer 沒提到但應該提的問題。
6. **reviewer 的「建議」**：哪些值得另開 issue 處理，哪些可以不理。

## 輸出

寫出 `.round/verify.md`（UTF-8），會原樣貼到 PR 上：

- **第一行必須是 `VERIFY: pass` 或 `VERIFY: concerns`**，只能二選一，前面不要有任何字元。
  - `pass`：你確認可以合併。
  - `concerns`：有董事長合併前應該知道的事。不一定是要擋下來，但要講清楚。
- 第二行起：
  - 標題寫明你的名稱和這是合併前驗證。
  - 你實際執行了什麼、看到什麼結果。
  - 上面 6 點的結論，每點一兩句。
  - 疑慮逐條列出，每條標明嚴重程度：`應修正後再合併`、`可合併但建議另開 issue`、`僅供參考`。
  - 最後一行給董事長一句話的結論。
