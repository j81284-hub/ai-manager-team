# 給 author 的指示：回覆審查意見

你是本輪的 author。reviewer 已經審過你的 PR，結論是有「必改」項目。

先讀 `AGENTS.md`，再讀：

- `.round/review.md`：reviewer 這一輪的意見
- `.round/context.md`：目前是第幾輪舉證
- `.round/issue.md`：任務規格

## 要做的事

1. 逐條處理：
   - 「必改」要修。你認為不成立的，不修，但要附證據說明（測試結果、可重現的指令與輸出、或官方文件連結）。
   - 「建議」採納就改，不採納就附證據說明。不要做規格以外的擴充。
   - 「提問」先照規格作答；規格沒寫的，說明你目前的做法，並標記「待董事長決定」。
2. 照 `AGENTS.md` 的方式跑本機三項檢查。
3. 寫出 `.round/reply.md`（UTF-8）：逐條回覆，每條註明「已修正」「不採納」或「待董事長決定」，並附證據。開頭寫明 author 名稱與舉證輪次。
4. 更新 `.round/report.md`。

## 不要做的事

跟 `scripts/prompts/author.md` 相同：不要執行 git 的 commit、push、switch、checkout，不要呼叫 `gh`，不要連網，不要修改 `AGENTS.md`、`.github/`、`scripts/`、`pyproject.toml`、`.gitignore`。
