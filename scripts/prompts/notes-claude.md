# 給 Claude Code 的執行環境說明

不論你這一輪擔任哪個角色（審查、驗證、接手、代審、修 CI），都先讀完這一份，再讀角色的指示檔。

## 執行指令的寫法

你被預先核准執行的指令只有專案虛擬環境的 Python，而且比對的是指令的字面寫法。請用 Bash 工具，照下面的寫法（正斜線），一次只下一個指令：

- `.venv/Scripts/python.exe -m pytest`
- `.venv/Scripts/python.exe -m ruff check .`
- `.venv/Scripts/python.exe -m ruff format --check .`
- `.venv/Scripts/python.exe -m teamlab.filestats <參數>`（執行專案裡的模組）
- `.venv/Scripts/python.exe -c "<一小段 Python>"`（需要親手試某個函式時）

不要用 PowerShell 工具執行，也不要用反斜線的寫法：實測在這個專案會被拒絕。指令開頭不要加 `cd`，不要用 `&&`、`;`、`|` 把指令串起來，也不要改用系統的 `python`、`pytest`、`ruff`。其他寫法會被自動拒絕。

被拒絕時換成上面的寫法再試一次。還是不行，才在回報裡註明哪個指令跑不起來，並改用 `.round/checks.txt` 的結果。

## 其他

- pytest 不要加 `--basetemp`，也不要使用、修改或刪除 `.pytest_tmp` 資料夾。
- 讀檔、搜尋請用 Read、Glob、Grep；`git diff`、`git status`、`git log` 這類只讀的 git 指令可以直接用。
- 角色是審查、驗證或裁決時，除了指示檔要你寫的 `.round/` 檔案以外，不要改動任何檔案。
