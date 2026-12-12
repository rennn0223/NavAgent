# NavAgent — Claude Code 專案規則

本 repo 有兩個部分：

- **v1 `ros2_agent/`**：「僅預覽」的 ROS 2 Agent POC：自然語言 → 單次模型提案 → 確定性驗證 → 指令預覽 → 稽核紀錄。內容凍結。
- **v2 `navagent/`**（碩士論文）：LLM 做高階決策，經 Nav2 實際控制機器人（SPEC Part IV）。

下面「v1 規則」只適用於 `ros2_agent/` 與其測試；「v2 規則」適用於 `navagent/` 與 `experiments/`。共通規則兩者都適用。

## 必讀文件

- `SPEC.md`：規範。帶編號的需求（如 `STS-1`、`LOG-6`）是 MUST／SHOULD 的依據。
- `CODE_REVIEW.md`：已確認問題（A1～G3）與修正計畫（PR1～PR7）。

## v1 規則（`ros2_agent/`）

- 不得執行任何 ROS 2 指令、shell 指令或預覽字串。套件內不得匯入 `subprocess`、`os.system`、`os.exec*`、`os.spawn*`、`pty`（TB-5）。
- 不得呼叫真實模型服務；不得啟動、停止、重啟或載入 vLLM／Ollama 模型（TB-7）。測試只能用 fake provider、`unittest.mock` 與本機 `http.server`。
- 不得新增第三方相依套件。只用 Python 3.10+ 標準函式庫。
- 不得把模型文字原樣印到終端；一律經過 `display.py` 的過濾（PR4 完成後）。

## v2 規則（`navagent/`、`experiments/`）

- 可以在模擬中執行 ROS 2 指令、啟動 Isaac Sim（headless 優先）與 Nav2，也可以呼叫本機模型服務跑實驗。單元測試仍只用 fake 介面，不得呼叫真實模型或 ROS 2。
- 不得啟動、停止、重啟或刪除模型服務與容器，除非使用者要求。
- 實體車：每次實驗前都要使用者明確同意（NTB-5）。
- 遵守 SPEC §23 的 NTB-1～NTB-8：LLM 不輸出速度；目標先經確定性驗證；快層不等 LLM；模擬真值只用於評分或標示清楚的 oracle 條件。
- 核心邏輯只用標準函式庫，可在沒有 ROS 2 的環境測試；`rclpy` 等 ROS 2 相依只放在轉接模組。新增第三方相依前先說明理由並寫進 README。
- 實驗條件（任務指令集、成功半徑、場景、燈光、感知條件）只有使用者同意才能改；每輪實驗保存 manifest。

## 共通規則

- 不得在 Log 或終端輸出中保存或顯示：API Key、`Authorization` 標頭、服務錯誤 body、模型推理內容（`reasoning_content`、`thinking`）。

## 範圍控制

- 只做當前任務指定的修改。不要順手重構、改命名或調整無關檔案。
- 下列內容屬於實驗條件，只有任務明確指示時才能改，且要逐字照任務給的內容：system prompt（`harness.py` 的 `SYSTEM`）、`resources/tools.json`、`resources/environment.json`、`data/evaluation.json` 的期望答案。
- `ros2_agent/` 除了 `display.py`、`replay.py`，不要新增模組檔案；不要新增抽象層。`navagent/` 依 SPEC Part IV 需要新增模組，但不做用不到的抽象。
- 遇到規格沒寫清楚、或任務與 SPEC 衝突時，停下來問我，不要自行決定。

## 測試與提交

- 每個修正都要有回歸測試。測試名稱或 docstring 寫上對應的 SPEC 編號或 CODE_REVIEW 項目（例如 `# PRV-1, CODE_REVIEW D1`）。
- 既有測試若因規格改變而需要修改：改斷言，不要刪測試；在 commit 訊息中列出改了哪些測試與原因。
- 提交前執行 `python3 -m unittest discover -s tests -v`，必須全部通過。
- 每個任務一個分支、一個或少數幾個 commit。完成後回報修改摘要與測試結果。完成的分支推到 GitHub 備份（repo 公開：推之前檢查沒有金鑰、IP、實驗 Log）；不要合併進 main，除非我要求。
- 使用者可見的行為改變時，同步更新 README 對應段落。
