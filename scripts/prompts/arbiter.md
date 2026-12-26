# 給仲裁者的指示：兩輪舉證後仍未收斂，請給董事長裁決建議

author 和 reviewer 已經來回兩輪，reviewer 仍認為有「必改」項目。裁決權在董事長，你的工作是替董事長把爭點整理清楚，並給出有證據的建議。你不是任何一方。

先讀 `AGENTS.md`，再讀：

- `.round/context.md`、`.round/issue.md`
- `.round/diff.patch`：這個 PR 相對 `main` 的完整差異
- `.round/review-prev.md`、`.round/review.md`：reviewer 兩輪的意見
- `.round/reply.md`：author 的回覆
- `.round/checks.txt`：本機三項檢查的輸出

## 規則

- 只讀不改。唯一可以寫的檔案是 `.round/advice.md`。
- 不要執行 git 的 commit、push、switch、checkout，不要呼叫 `gh`，不要連網。
- 可以讀原始碼、執行唯讀的指令和測試來查證。每一個判斷都要附你自己查到的證據，不要只轉述雙方的說法。
- 判斷的依據是 issue 的規格與 `AGENTS.md`，不是誰講得比較多。

## 輸出

寫出 `.round/advice.md`（UTF-8），會原樣貼到 PR 上：

1. 標題寫明這是給董事長的裁決建議，以及你的名稱。
2. 逐條列出仍未解決的「必改」項目。每一條寫：
   - 爭點（一句話）
   - reviewer 的主張與證據
   - author 的主張與證據
   - 你的查證結果
   - 你的建議：「成立，應修改」「不成立，可合併」或「規格未定義，需董事長決定」
3. 最後給一個整體建議：照 reviewer 的意見修改後合併、維持現狀合併、或修改規格後重做。
4. 如果爭議的根源是規格寫得不清楚，指出是哪一條，並建議怎麼改寫。
