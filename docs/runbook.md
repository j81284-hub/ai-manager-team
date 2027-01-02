# Runbook — 一輪怎麼跑

有兩種跑法：用調度腳本一鍵跑完，或照步驟 1 到 6 手動調度。兩種都停在合併之前，合併一律由你來按。

## 一鍵跑一輪（調度腳本）

先確認這一題已經有 issue，而且是你自己開的。然後在 PowerShell：

```
cd $HOME\ai-manager-team
.venv\Scripts\python.exe scripts\run_round.py <issue 編號>
```

誰寫、誰審、誰在卡住時接手、誰做合併前驗證，寫在 `scripts/agents.json` 的 `roles`。預設是 Codex 寫、Antigravity 審、Claude 負責接手與驗證。想臨時改派，加上 `--author agy --reviewer codex`。

腳本會依序做完這些事，中間不用你操作：

1. 更新 `main`，開分支 `task/<編號>-<簡述>`。
2. 啟動 author。author 只改檔案，並把 PR 內文寫到 `.round/`。
3. 自動排版，跑本機三項檢查。沒過就把結果交回 author 修，最多 2 次。還是沒過，升級給 escalation 角色接手，同樣最多修 2 次。
4. commit、push、開 PR，等 CI 綠燈。CI 失敗就把 CI 的輸出交回 author 修，最多 2 次；還是失敗，升級給 escalation 角色，同樣最多 2 次。
5. 啟動 reviewer。reviewer 只讀，把意見寫到 `.round/review.md`，腳本貼到 PR 上。reviewer 完全跑不起來時（例如額度用完），改由 `reviewer_fallback` 指定的代理代審，這一輪就不做獨立驗證，結果會是 `DONE WITH CONCERNS`。
6. 有「必改」就交回 author 回覆與修正，再審一次，最多 2 輪。兩輪後仍有必改，escalation 角色會把裁決建議貼在 PR 上，然後腳本停下來等你裁決。
7. 審查通過後，腳本檢查既有測試有沒有被刪改，再由 verifier 做合併前驗證，結果貼在 PR 上。

最後一行會是其中一種：

- `DONE`：PR 可以合併了，後面附 PR 連結。你看過再按 Squash and merge。
- `DONE WITH CONCERNS`：審查過了，但驗證有話要說，或這一輪沒有做獨立驗證（發生過升級接手，或設定的 verifier 在那個視窗裡找不到）。先讀 PR 上的說明再決定。
- `STOPPED`：腳本停下來了，後面會寫原因。什麼都沒有被合併。

### 升級與驗證需要 Claude Code

escalation 和 verifier 預設由 Claude Code 擔任。沒有安裝的話腳本照樣能跑，只是會跳過這兩個步驟，開頭會顯示 `escalation=none verifier=none`。

安裝（Windows PowerShell）：

```
winget install Anthropic.ClaudeCode
```

裝完重開 PowerShell，執行一次 `claude` 依畫面指示登入，再用 `claude --version` 確認。Claude Code 需要付費方案的帳號。

`STOPPED` 之後想放棄這次嘗試、回到乾淨的 `main`，執行：

```
.venv\Scripts\python.exe scripts\run_round.py --reset
```

幾個要知道的地方：

- 所有 git 和 GitHub 操作都由腳本用你的身分執行，代理不需要連網，也碰不到你的登入憑證。
- 腳本只接受你自己開的 issue。公開 repo 上別人開的 issue 不會被當成任務。
- 代理動到 `AGENTS.md`、`.github/`、`scripts/` 這些受保護的檔案，或 reviewer 改了任何檔案，腳本會直接中止。
- 每一輪的中間產物都在 `.round/` 資料夾：`report.md` 是 author 的回報，`review.md` 是審查意見，`checks.txt` 是檢查輸出。這個資料夾不會被推上 GitHub。
- 兩個代理的啟動指令寫在 `scripts/agents.json`，要換模型或調參數改那裡。

### 升級接手的演練

平常 author 很少連續失敗三次，所以升級接手這條路不容易自然發生。要確認它在你的電腦上真的能運作，可以用替身 author 演練一次：

```
.venv\Scripts\python.exe scripts\run_round.py <issue 編號> --author drill-stuck
```

`drill-stuck` 不是真的代理。它只會寫一個必定失敗的佔位測試、回報卡住，被要求修正時什麼都不改。腳本會照正常流程讓它修 2 次，然後升級給 escalation 角色接手實作。之後的審查由 reviewer 照常進行，審查意見由接手者回覆。

因為接手者寫了程式，這一輪不做獨立驗證，最後一行會是 `DONE WITH CONCERNS`，請董事長自己多看一眼。這是預期的結果。

## 用手機派工（不必坐在電腦前下指令）

讓電腦自己等任務。在電腦上雙擊 `scripts\start-watch.bat`，或在 PowerShell 執行：

```
cd $HOME\ai-manager-team
.venv\Scripts\python.exe scripts\watch.py
```

視窗開著的期間，它每分鐘檢查一次有沒有貼著 `queued` 標籤的 issue。有的話就把標籤換成 `running`，在同一個視窗裡跑 `run_round.py`，跑完在 issue 上留言回報，並把標籤換成：

- `ready-to-merge`：跑完了，等董事長合併。留言會註明驗證有沒有疑慮。
- `needs-attention`：審查不收斂，或中途停止。留言會附原因。

所以派工的動作只剩一個：把 `queued` 標籤貼到 issue 上。可以在 GitHub 手機 App 上貼，也可以在對話裡請 Claude 開 issue 時一併貼上。

要注意的事：

- 啟動時會列出這個視窗找得到哪些代理。出現 `WARNING: 'claude' was not found` 代表升級與驗證會被跳過：通常是這個視窗比 Claude Code 更早開啟，關掉它、開一個新視窗再啟動即可。
- 電腦要開著、登入著，這個視窗不能關。腳本執行期間會要求 Windows 不要進入睡眠，但蓋上筆電或手動睡眠仍然會中斷。
- 它不會合併任何東西。合併仍然只由董事長決定。
- 只有對 repo 有寫入權限的人能貼標籤，而且 `run_round.py` 只接受 repo 擁有者開的 issue。別人開的 issue 就算被貼了標籤也會被略過。
- 一次只跑一輪，多個排隊的 issue 會依編號由小到大依序跑。
- 同一張 issue 可以重跑：重新貼上 `queued` 即可。新的一次會用新的分支名稱（結尾加上 `-2`、`-3`）開新的 PR，舊的 PR 請關掉。
- 要停止就關掉視窗或按 Ctrl+C。正在跑的那一輪會中斷，下次啟動時會先把沒做完的本機改動清掉。

## 看現在做到哪（辦公室看板）

手機或電腦開 <https://j81284-hub.github.io/ai-manager-team/>。畫面每 90 秒自己更新，也可以按「重新整理」。

- 哪個角色在動，任務就在誰手上；頭上的泡泡寫著 issue 編號和目前這一站。
- 董事長桌上有文件、檯燈亮黃燈：有 PR 等你合併。閃紅燈：有一輪停下來了，點泡泡看原因。
- 畫面的依據是 issue 上的標籤。調度腳本每換一站會換一個 `phase:` 開頭的標籤，這些標籤不要手動改。

## 手動調度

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
照 AGENTS.md 的方式跑本機三項檢查（Windows 用 .venv\Scripts\python.exe -m ...），全過後 push 分支並用 gh 開 PR。
本機檢查跑不起來就停手回報，不要 push，也不要改靠 CI。
PR 內文保留模板的每個區段並填寫，沒有內容就寫「無」。
碰到 AGENTS.md 的紅線就停手回報。最後用 AGENTS.md 的回報格式回報。
```

如果 author 回報本機檢查跑不起來，由你在自己的 PowerShell 代跑（見文末「Windows 環境備註」），再把結果告訴它。

## 步驟 2：等 CI

到 PR 頁面看 `CI / check`。沒過就把失敗訊息貼回給 author，請它修到綠燈。

## 步驟 3：reviewer 審查

在同一個 repo 目錄啟動 reviewer 的 CLI，貼上：

```
先讀 AGENTS.md。你是本輪的 reviewer，不是 author。
請審查 PR #<編號>：對照 issue #<編號> 的驗收條件與 AGENTS.md 的審查清單。
只讀不改，不要切換分支、不要修改任何檔案。每條意見標明等級（必改 / 建議 / 提問）並附證據。
用 gh pr review <編號> --comment 把意見留在 PR 上（共用同一個 GitHub 帳號，不能 approve 或 request changes）。
最後用 AGENTS.md 的回報格式回報。
```

reviewer 如果提出「提問」，由你先裁示，再把裁示寫進步驟 4 的提示詞。

## 步驟 4：author 回應（最多 2 輪）

把 reviewer 的意見交給 author：

```
reviewer 已在 PR #<編號> 留下意見，這是第 <1 或 2> 輪（共 2 輪）。
用 gh pr view <編號> --comments 讀取後逐條回覆：必改項目要修；建議項目採納就改，不採納就附證據說明，不要做規格以外的擴充。
董事長對提問的裁示：<逐條寫上，沒有就寫「無」>。
push 前先跑本機三項檢查，跑不起來就停手回報。
修改後 push 到同一分支，用 gh pr comment <編號> 把逐條回覆留在 PR 上，最後用 AGENTS.md 的回報格式回報。
```

兩輪後還有歧見，請雙方各寫 3 行摘要，由你裁決，並在 `docs/decisions/` 記一筆。

## 步驟 5：董事長拍板

- CI 綠燈、沒有未解的「必改」→ 你在 GitHub 上合併（建議用 Squash and merge）。
- 合併後刪除分支。

## 步驟 6：回顧（2 分鐘）

記下這一輪卡在哪裡，在 `docs/retros/` 新增一個檔案。同樣的問題出現兩次，就把對應規則補進 `AGENTS.md`（這個檔只有你能改）。

## 什麼時候進下一階段

連續 3 到 5 輪符合以下條件，再加入 CEO（Muse Code）：

- 你不需要中途介入修正流程。
- CI 第一次就綠燈的比例過半。
- reviewer 的「必改」意見大多確實成立。

## Windows 環境備註

- **新開的 PowerShell 可能停在 `C:\WINDOWS\system32`**：先 `cd $HOME\ai-manager-team` 再做事。
- **提示詞要貼在代理的介面裡**：提示字元還是 `PS C:\...>` 時是在 PowerShell，要先輸入 `codex` 或 `agy` 進到代理的介面。
- **Codex 出現「model is not supported when using Codex with a ChatGPT account」**：輸入 `/model`，換成清單裡帳號可用的模型。
- **Codex 的沙盒看不到個人資料夾**：Codex 在 Windows 用權限較低的沙盒帳號執行指令，進不去 `C:\Users\<你>\AppData\...`。裝在那裡的 Python 它看不到，pytest 預設放在那裡的暫存檔它也寫不進去。解法有兩部分：
  - 安裝全機共用的 Python，並在專案內建立虛擬環境（只需做一次，步驟見 README 的「第一次設定」）。代理一律用 `.venv\Scripts\python.exe -m ...` 執行檢查。
  - 沙盒內的代理（目前是 Codex）跑 pytest 時加上 `--basetemp=.pytest_tmp`，把測試暫存檔建在專案內。這個資料夾的擁有者是沙盒帳號，你和不在沙盒內的代理（目前是 Antigravity）都進不去，所以其他人不要加這個參數，照預設跑就好。
- **代理還是跑不起來時由你代跑**：

  ```
  .venv\Scripts\python.exe -m ruff check .
  .venv\Scripts\python.exe -m ruff format --check .
  .venv\Scripts\python.exe -m pytest
  ```

  只有排版沒過時，執行 `.venv\Scripts\python.exe -m ruff format .` 讓它自動排好，再告訴 author 檔案被你排版過。
- **symlink 測試在 Windows 會跳過**：屬正常現象，由 Linux CI 把關。
