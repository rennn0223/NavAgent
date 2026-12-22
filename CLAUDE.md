# NavAgent — Claude Code 專案規則

- **v2 `navagent/`、`experiments/`**（碩士論文）：LLM 做高階決策，經 Nav2 控制機器人（規則見 `docs/RULES_v2.md`，即 SPEC Part IV）。
- **v1 `ros2_agent/`**：僅預覽的 POC，凍結；規則見附錄。

必讀：`docs/RULES_v2.md`（v2 現行規則 NTB-1～NTB-8）、`docs/v1/SPEC.md`（編號需求為 MUST／SHOULD 依據）、`docs/v1/CODE_REVIEW.md`、`experiments/CONDITIONS.md`。

## 一、固定規則

### 服務與執行環境
- 模型服務與容器的啟動、停止、重啟、重載、刪除都要使用者核准；核准只涵蓋當次指定的動作與對象。
- 模擬器與 Nav2 的啟動、停止、重啟都要使用者核准。只停自己啟動的程式。
- 執行中 Nav2 參數的任何修改（含探測）先講，一律用參數檔加重啟。
- 實體車每一次移動或實驗前都要使用者明確同意（NTB-5）。
- 長時間實驗有鎖定檔；動 tmux session 或送信號前先確認。

### 實驗條件與預測
- 實驗條件（指令集、答案、成功半徑、場景、燈光、感知、地圖與 keepout、接近點、取樣、prompt 與工具、Nav2 參數）只有使用者同意才能改。
- 改了就是新版本：寫進 `experiments/CONDITIONS.md`、更新 runner 版本號，重啟前 commit。
- 每輪保存 manifest；runner 拒絕在未 commit 的工作樹上執行。
- 預測在第一個回合前 commit 並記錄 SHA-256；之後只用勘誤檔補充。

### 真值與分析
- 模擬真值只用於評分或標明的 oracle 條件；非 oracle 條件不讀真值（NTB-6）。
- 跑完才決定的分析標明「事後分析」。

### 不得保存、顯示或推送
- Log 與終端輸出不得保存或顯示：API Key、`Authorization` 標頭、服務錯誤 body、模型推理內容（`reasoning_content`、`thinking`）。
- 不得推送：原始實驗 log、內網位址、帳號、金鑰、使用者的電子郵件。repo 公開，推前檢查。

### v2 程式規則
- 遵守 `docs/RULES_v2.md` §23 NTB-1～NTB-8（LLM 不輸出速度；目標先經確定性驗證；快層不等 LLM）。
- 核心邏輯只用標準函式庫；ROS 2 相依只放轉接模組；新增第三方相依先說明理由並寫進 README。
- 單元測試只用 fake 介面，不呼叫真實模型或 ROS 2。

### 範圍、測試與提交
- 只做當前任務指定的修改；規格不清或與 SPEC 衝突時停下來問。
- 每個修正附回歸測試，名稱或 docstring 寫明對應的 SPEC 編號或決定。
- 改既有測試只改斷言、不刪測試，commit 訊息列出改了哪些斷言與原因。
- 提交前執行 `python3 -m unittest discover -s tests -v`，必須全部通過。
- 完成的分支推到 GitHub 備份，不合併進 main。使用者可見的行為改變時同步更新 README。

## 二、教訓（2026-12-12～16）

- 不用 `ros2 param set`，只改參數檔再重啟（d29288d、84cc91b）。
- Nav2 重啟後先比對參數指紋，再跑檢查表 a–g（7855360、8228d37；`experiments/v2.3/env_v1.8/RESTART_CHECK.md`）。
- 訂閱的 topic 要確認有發布者（4f57131；CONDITIONS.md 缺陷 #4）。
- 註解不要和程式寫在同一行（a4d0442）。
- 牆鐘欄位不能拿來逐欄比對兩次執行（2896e67）。
- costmap 圖層順序與膨脹要實際取圖檢查（a728b22、3cf95c0、f84944a；缺陷 #2、#3）。
- 不要假設原廠設定正確，感測覆蓋範圍與 costmap 內容要實際取資料驗證（掃描只轉前方 180°：6505a10、8228d37；voxel 位元高低位寫反：a728b22）。
- 正式輪前每一組先跑開發檢查（712f8d5；`experiments/v2.3/RESULTS_V23.md`）。
- 停住要看 DWB 評分，不要猜（59f3482 `experiments/v2.3/r12/STALL_DIAG.md`；84cc91b、9b7b642）。
- 預測檔寫錯不改原檔，用勘誤檔（59f3482 `experiments/v2.3/PREDICTIONS_v23.errata.md`）。

## 三、回報格式

- 繁體中文，結論先行，每項一段，附依據（檔案、commit、數字）。
- 每個結論標明「已查證」或「推論」；失敗、跳過、偏離計畫照實寫。
- 最後列「需要使用者決定的事項」；要核准的動作單獨放最後一段，寫明動作與對象。

## 附錄：v1 規則（`ros2_agent/`）

- 不得執行任何 ROS 2 指令、shell 指令或預覽字串；不得匯入 `subprocess`、`os.system`、`os.exec*`、`os.spawn*`、`pty`（TB-5）。
- 不得呼叫真實模型服務（TB-7）；測試只用 fake provider、`unittest.mock` 與本機 `http.server`。
- 只用 Python 3.10+ 標準函式庫；模型文字一律經 `display.py` 過濾再顯示。
