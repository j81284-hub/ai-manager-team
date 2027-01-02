# AI 經理團 — 第一階段練習場

多個 AI 代理（agent）在同一個 repo 裡分工、互審，由人類董事長拍板。第一階段只用兩個代理（Codex 與 Antigravity），由你手動調度，先把流程跑順。

## 架構

```
董事長（你）
   │  指派 author / reviewer、合併 PR
   ▼
Codex  ⇄  Antigravity      互審 (mutual review)
   │
   ▼
Git repo + CI               共享狀態、驗收關卡
```

之後再依序加入：CEO（Muse Code，負責立案與驗收）→ 第二視角（非 Meta 的模型）→ Orca（自動派工）。

## 檔案導覽

| 路徑 | 用途 |
|---|---|
| `AGENTS.md` | 所有代理的工作規則、決策規則、紅線 |
| `docs/runbook.md` | 一輪怎麼跑，含可直接貼給代理的提示詞 |
| `docs/first-task.md` | 第一題的規格，照著開成 issue #1 |
| `docs/decisions/` | 爭議裁決紀錄 |
| `docs/retros/` | 每一輪的回顧紀錄 |
| `.github/workflows/ci.yml` | CI：lint、格式、測試 |
| `.github/workflows/release.yml` | CD：打 `v*` tag 時建置並發佈到 GitHub Releases |
| `.github/workflows/pages.yml` | CD：`board/` 有變動並合併到 `main` 時，部署辦公室看板到 GitHub Pages |
| `board/index.html` | 辦公室看板：從 issue 標籤讀出每件任務現在在誰手上，手機可看 |
| `.github/ISSUE_TEMPLATE/task.md` | 任務規格模板 |
| `.github/pull_request_template.md` | PR 模板 |
| `scripts/run_round.py` | 調度腳本：一個指令跑完一輪（author → 檢查 → PR → reviewer），停在合併之前 |
| `scripts/agents.json` | 角色分工（誰寫、誰審、誰接手、誰驗證）與各代理的啟動指令 |
| `scripts/prompts/` | 調度腳本交給代理的指示檔 |
| `scripts/check-env.ps1` | 檢查 Windows 上需要的工具是否裝好 |
| `scripts/hooks/pre-push` | 本機擋下直接 push 到 `main` |

## 第一次設定

1. 檢查環境（Windows PowerShell）：

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\check-env.ps1
   ```

   缺什麼就照提示安裝，再登入 `gh auth login`、`codex login`，以及第一次執行 `agy` 時的登入。

2. 啟用本機 hook，建立虛擬環境並安裝開發相依。Windows 上要用全機共用的 Python 來建，沙盒裡的代理才看得到：

   ```powershell
   git config core.hooksPath scripts/hooks
   winget install --id Python.Python.3.12 --scope machine
   & "C:\Program Files\Python312\python.exe" -m venv .venv
   .venv\Scripts\python.exe -m pip install -e ".[dev]"
   ```

3. 確認三項檢查全過：

   ```powershell
   .venv\Scripts\python.exe -m ruff check .
   .venv\Scripts\python.exe -m ruff format --check .
   .venv\Scripts\python.exe -m pytest
   ```

   macOS 或 Linux 把 `.venv\Scripts\python.exe` 換成 `.venv/bin/python` 即可。

4. 把 `docs/first-task.md` 開成 issue #1，然後照 `docs/runbook.md` 跑第一輪。

## 辦公室看板

網址：<https://j81284-hub.github.io/ai-manager-team/>（第一次要先到 Settings → Pages，把 Source 設成「GitHub Actions」）。

看板只讀公開的 issue 標籤，不需要登入，也不會改任何東西：

| 標籤 | 畫面 |
|---|---|
| `queued` | 待辦牆上多一張便利貼 |
| `running` 加上 `phase:*` | 對應的角色開始工作，頭上顯示幾號任務、做到哪一步 |
| `ready-to-merge` | 董事長桌上多一份文件，檯燈亮黃燈 |
| `needs-attention` | 董事長桌上閃紅燈 |

`phase:*` 由 `scripts/run_round.py` 在每一站自動更換（`author`、`checks`、`fix`、`ci`、`review`、`escalation`、`verify`），一輪結束時移除。標籤換不成功不會中斷那一輪，只是看板會慢一拍。

網址後面加 `?demo` 可以看示範資料。

## 分支保護

GitHub 的分支保護是否能用在 private repo，取決於帳號方案。能用的話，到 Settings → Branches 對 `main` 設定：必須走 PR、必須通過 `CI / check`。不能用的話，靠 `AGENTS.md` 的紅線加上 `scripts/hooks/pre-push` 這道本機護欄。

## 發版

合併到 `main` 後，由董事長打 tag：

```
git tag v0.1.0
git push origin v0.1.0
```

`release.yml` 會建置套件並掛到 GitHub Releases。

## filestats

統計資料夾內各副檔名的檔案數量與總大小：

```powershell
python -m teamlab.filestats <資料夾路徑> [--json] [--top N] [--min-size BYTES] [--exclude EXT]... [--ext EXT]... [--sort {size,count,ext}] [--human]
```

`--ext` 只統計指定的副檔名，`--exclude` 則是排除；兩者都可以重複給多次，也可以併用，同一個副檔名兩邊都有時以排除為準。`txt`、`.txt`、`.TXT` 視為同一個，`(none)` 代表沒有副檔名的檔案。

找出內容完全相同的檔案，並算出重複佔掉的空間（不能與 `--top`、`--sort` 併用）：

```powershell
python -m teamlab.filestats <資料夾路徑> --duplicates [--json] [--human] [--min-size BYTES] [--exclude EXT]... [--ext EXT]...
```

## integrate

`teamlab.integrate` 提供純 Python 的數值定積分函式：`trapezoid`（複合梯形法）、`simpson`（複合 Simpson 1/3 法）與 `adaptive_simpson`（自適應 Simpson 法）。例如：

```python
import math

from teamlab.integrate import adaptive_simpson

result = adaptive_simpson(math.sin, 0, math.pi)
print(result.value)  # 約 2.0
```
