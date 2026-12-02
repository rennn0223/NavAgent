# NavAgent — Claude Code 專案規則

這是一個「僅預覽」的 ROS 2 Agent POC：自然語言 → 單次模型提案 → 確定性驗證 → 指令預覽 → 稽核紀錄。

## 必讀文件

- `SPEC.md`：規範。帶編號的需求（如 `STS-1`、`LOG-6`）是 MUST／SHOULD 的依據。
- `CODE_REVIEW.md`：已確認問題（A1～G3）與修正計畫（PR1～PR7）。

## 絕對不可做

- 不得執行任何 ROS 2 指令、shell 指令或預覽字串。套件內不得匯入 `subprocess`、`os.system`、`os.exec*`、`os.spawn*`、`pty`（TB-5）。
- 不得呼叫真實模型服務；不得啟動、停止、重啟或載入 vLLM／Ollama 模型（TB-7）。測試只能用 fake provider、`unittest.mock` 與本機 `http.server`。
- 不得新增第三方相依套件。只用 Python 3.10+ 標準函式庫。
- 不得在 Log 或終端輸出中保存或顯示：API Key、`Authorization` 標頭、服務錯誤 body、模型推理內容（`reasoning_content`、`thinking`）。
- 不得把模型文字原樣印到終端；一律經過 `display.py` 的過濾（PR4 完成後）。

## 範圍控制

- 只做當前任務指定的修改。不要順手重構、改命名或調整無關檔案。
- 下列內容屬於實驗條件，只有任務明確指示時才能改，且要逐字照任務給的內容：system prompt（`harness.py` 的 `SYSTEM`）、`resources/tools.json`、`resources/environment.json`、`data/evaluation.json` 的期望答案。
- 除了 `display.py`、`replay.py`，不要新增模組檔案；不要新增抽象層。
- 遇到規格沒寫清楚、或任務與 SPEC 衝突時，停下來問我，不要自行決定。

## 測試與提交

- 每個修正都要有回歸測試。測試名稱或 docstring 寫上對應的 SPEC 編號或 CODE_REVIEW 項目（例如 `# PRV-1, CODE_REVIEW D1`）。
- 既有測試若因規格改變而需要修改：改斷言，不要刪測試；在 commit 訊息中列出改了哪些測試與原因。
- 提交前執行 `python3 -m unittest discover -s tests -v`，必須全部通過。
- 每個任務一個分支、一個或少數幾個 commit。完成後停下，回報修改摘要與測試結果，等我檢查；不要 push，除非我要求。
- 使用者可見的行為改變時，同步更新 README 對應段落。
