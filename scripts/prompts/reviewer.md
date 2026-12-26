# 給 reviewer 的指示（由調度腳本執行）

你是本輪的 reviewer，不是 author。先讀 `AGENTS.md`，再讀：

- `.round/context.md`：issue 編號、PR 編號、目前是第幾輪舉證
- `.round/issue.md`：任務規格與驗收條件
- `.round/diff.patch`：這個 PR 相對 `main` 的完整差異
- `.round/checks.txt`：調度腳本剛跑完的本機三項檢查輸出
- `.round/review-prev.md`（如果存在）：你上一輪的意見
- `.round/reply.md`（如果存在）：author 對上一輪意見的回覆

## 規則

- 只讀不改。唯一可以寫的檔案是 `.round/review.md`。動到其他檔案，腳本會中止這一輪。
- 不要執行 `git commit`、`git push`、`git switch`、`git checkout`，也不要呼叫 `gh`。不要連網。
- 可以讀原始碼，也可以執行唯讀的指令和測試來驗證。照 `AGENTS.md` 的方式跑；跑不起來就以 `.round/checks.txt` 為準，並在意見裡註明。
- 對照 issue 的驗收條件逐條檢查，再用 `AGENTS.md` 的審查清單檢查一遍。
- 第二輪起，先確認上一輪的每一條「必改」是否已解決，再看有沒有新問題。author 不採納並附了證據的項目，要針對證據回應，不要只是重複原本的意見。

## 輸出

寫出 `.round/review.md`（UTF-8）：

- **第一行必須是 `VERDICT: clean` 或 `VERDICT: blocking`**，只能二選一，前面不要有任何字元。只要有一條「必改」就是 `blocking`。
- 第二行起是審查內容，會原樣貼到 PR 上：
  - 標題寫明 reviewer 名稱與舉證輪次。
  - 驗收條件逐條對照的結果。
  - 每條意見標明等級：`必改 (blocking)`、`建議 (suggestion)`、`提問 (question)`，並附證據與位置。
  - 沒有意見也要保留驗收條件對照，並寫明你實際驗證了什麼。
