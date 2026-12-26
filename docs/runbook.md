# Runbook — 一輪怎麼跑

第一階段由你手動調度。每一輪大約 15 到 30 分鐘。

## 開始前

- 這一題已經有 issue，驗收條件寫清楚。
- 決定本輪誰是 author、誰是 reviewer。第一輪建議 Codex 寫、Antigravity 審，第二輪對調。
- `main` 是最新的：`git switch main && git pull`

## 步驟 1：author 實作

在 repo 目錄啟動 author 的 CLI（`codex` 或 `agy`），貼上：

```
先讀 AGENTS.md。你是本輪的 author。
任務是 issue #<編號>，規格在 <issue 連結或 docs/first-task.md>。
從 main 開分支 task/<編號>-<簡述>，實作並補測試。
本機跑 ruff check .、ruff format --check .、pytest，全過後 push 分支並用 gh 開 PR，PR 依模板填寫。
碰到 AGENTS.md 的紅線就停手回報。最後用 AGENTS.md 的回報格式回報。
```

## 步驟 2：等 CI

到 PR 頁面看 `CI / check`。沒過就把失敗訊息貼回給 author，請它修到綠燈。

## 步驟 3：reviewer 審查

在同一個 repo 目錄啟動 reviewer 的 CLI，貼上：

```
先讀 AGENTS.md。你是本輪的 reviewer，不是 author。
請審查 PR #<編號>：對照 issue #<編號> 的驗收條件與 AGENTS.md 的審查清單。
只讀不改。每條意見標明等級（必改 / 建議 / 提問）並附證據。
用 gh pr review 把意見留在 PR 上，最後用回報格式回報。
```

## 步驟 4：author 回應（最多 2 輪）

把 reviewer 的意見交給 author：

```
reviewer 已在 PR #<編號> 留下意見。逐條回覆：採納就修改並 push，不採納就附證據說明。
這是第 <1 或 2> 輪。
```

兩輪後還有歧見，請雙方各寫 3 行摘要，由你裁決，並在 `docs/decisions/` 記一筆。

## 步驟 5：董事長拍板

- CI 綠燈、沒有未解的「必改」→ 你在 GitHub 上合併（建議用 Squash and merge）。
- 合併後刪除分支。

## 步驟 6：回顧（2 分鐘）

記下這一輪卡在哪裡。同樣的問題出現兩次，就把對應規則補進 `AGENTS.md`（這個檔只有你能改）。

## 什麼時候進下一階段

連續 3 到 5 輪符合以下條件，再加入 CEO（Muse Code）：

- 你不需要中途介入修正流程。
- CI 第一次就綠燈的比例過半。
- reviewer 的「必改」意見大多確實成立。
