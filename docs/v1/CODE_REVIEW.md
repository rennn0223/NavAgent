> 版本說明：本檔審查的是 v1 POC `ros2_agent/`（commit 20dd314，對照 SPEC v1.0，2026-12-02），不涵蓋 v2 `navagent/`；2026-12-22 從根目錄移來。

# NavAgent 程式審查（對照 SPEC v1.0）

- 對象：`rennn0223/NavAgent` commit `20dd314`（2026-12-02）
- 範圍：`ros2_agent/` 六個模組、`resources/`、`data/evaluation.json`、`tests/test_agent.py`
- 方法：逐檔閱讀；既有 20 項測試全部通過；可疑項目以 mock 與本機 HTTP 伺服器重現（附錄 R，腳本放在 repo 外，未修改任何程式）
- 未連線真實模型，未執行任何 ROS 2 指令

---

## 0. 結論

程式品質比規格文字描述得更好：SPEC 的 P0 有將近一半已經做到，例如先建 Log 再呼叫模型、先存原始回覆再解析、原子驗證、waypoint 只作查表鍵、TOOL_CALL 不顯示模型 message、`/doctor` 唯讀、Registry schema 關鍵字白名單、反事實前置條件已在 validator set 用 `environment_patch` 測試。

剩下的工作集中在五處：

1. **狀態模型**：`status` 欄位混用模型決策與處理狀態；JSON 解析失敗、服務錯誤、Log 失敗、程式 bug 都記為 `ERROR`，無法分開計算「格式遵守率」。
2. **Audit 失敗處理**：舊審查的 P1 仍在；另外確認持續寫入失敗會結束整個互動 session。
3. **終端輸出**：控制字元原樣輸出；「未執行」提示在第一行，可被後面的模型文字覆蓋。
4. **HTTP 與生成參數**：新確認環境變數 proxy 會攔截 `127.0.0.1` 流量並帶走 API Key；取樣參數與 thinking 未顯式送出；Ollama 的模型延遲混入兩次 metadata 呼叫。
5. **與 D0～D13 定案同步**：模型目前看得到定位狀態與指令映射；「未知地點」在 prompt 與資料集中仍是 UNSUPPORTED。

修正量不大，可拆成 7 個小 PR（§4），不需要改架構。

---

## 1. REVIEW.md【待檢查】項目判定

| 項目 | 判定 | 證據 |
|---|---|---|
| providers.py 直接呼叫 `urlopen` | **確認** | `providers.py:50`；redirect 洩漏已由舊審查重現，環境 proxy 洩漏本次重現（R1） |
| 嚴格解析只用 `parse_constant` | **確認，但影響比預期小** | `contracts.py:30`。`1e999` 不會逃過驗證：寫 `parsed_proposal` 事件時 `json.dumps(allow_nan=False)` 拋錯，整筆變成 `ERROR`、該事件缺失（R3）。屬分類錯誤，不是安全漏洞 |
| 生成參數未顯式送出 | **確認** | 只送 `temperature=0.0` 與輸出上限；無 top_p／top_k／penalty／thinking 開關（R8） |
| `/doctor` 唯讀 | **符合** | 只呼叫 `/api/tags`、`/api/ps`、`/models` |
| `get_robot_pose` 語意 | **與 D2 不一致** | 目前讀 `/amcl_pose`，D2 定案為 TF `map → base_link` |
| Prompt Builder 純函數 | **符合**，內容需依 D0 修改 | `build_messages` 無 I/O、`sort_keys=True`；`evaluate` 已記 context hash |

---

## 2. 已確認問題

### A. 狀態模型（SPEC §6）

**A1｜`status` 混用決策與處理狀態**（`harness.py:64`、`67-79`）
- 通過驗證時 `status = proposal["decision"]`（TOOL_CALL／CLARIFICATION…），失敗時 `REJECTED` 或 `ERROR`。
- 非法 JSON、重複鍵、服務連線失敗、Log 寫入失敗、程式內部的 `KeyError`／`TypeError` 全部是 `ERROR`。`evaluate` 的 `errors` 計數因此混合了「模型格式失敗」與「基礎設施失敗」，RQ1 的 Contract Compliance 無法計算。
- 外殼違規（如 NO_TOOL 帶 calls、message 超過 4000 字）走 `validate()`，記為 `REJECTED`，與 Registry／環境拒絕混在一起。
- 修正：分成 `model_decision` 與 `system_status` 兩欄，依 SPEC §6 列舉；例外依來源對應到 `CONTRACT_ERROR`／`PROVIDER_ERROR`／`TIMEOUT`／`INTERNAL_ERROR`／`AUDIT_ERROR`。

**A2｜Ctrl-C 被吞掉，算成模型失敗**（`harness.py:67-71`；R5）
- 模型呼叫中按 Ctrl-C，`run()` 正常回傳 `ERROR`；`evaluate` 繼續跑完其餘題目，被中斷的那筆留在分母當作模型失敗。
- 修正：`CANCELLED` 狀態（HAR-5）；評測中收到中斷即停止並標 `INCOMPLETE`。

### B. Audit（SPEC §12）

**B1｜單次寫入失敗仍顯示預覽、exit 0**（舊審查 P1，仍存在；R4a）
- `command_preview` 事件寫入失敗時，`status` 已是 `TOOL_CALL`、預覽已在結果中；CLI 印出預覽，單筆模式 exit 0。

**B2｜持續寫入失敗會結束整個 session**（R4b）
- `except` 區塊內寫 `error` 事件再次失敗，例外穿出 `run()`。互動模式被最外層 `except` 接住，印出「設定、Fixture、Registry 或 Log 無效」並結束 session；評測直接中止，沒有任何報表。

**B3｜使用者看到的文字沒有被記錄**
- CLI 在 `run()` 回傳後才組出顯示文字，Log 中沒有 `display` 事件，無法回答「系統最終顯示了什麼」。

**B4｜Log 檔先以 umask 權限建立再 chmod**（`harness.py:26-27`）
- 有一個短暫時間窗為 0644。改用 `os.open(path, O_CREAT|O_EXCL|O_WRONLY, 0o600)`。輕微。

**B5｜評測不檢查 Log 是否完整**
- `summary` 事件實際上就是提交標記，但 `evaluate` 沒有確認每筆 Log 都有它。

### C. 終端輸出（SPEC §11；R6）

**C1｜模型文字原樣輸出**
- REJECTED 時印出驗證錯誤，錯誤路徑含模型提供的鍵名（`calls[0].arguments.<鍵名>`，`cli.py:65-66`）；非 TOOL_CALL 時印出 `message`（`cli.py:77`）。ESC、CR 都原樣通過，可清屏、改寫游標所在行，或直接寫出「已抵達廚房」。
- 已符合：TOOL_CALL 不顯示模型 message。

**C2｜可信提示在第一行**（`cli.py:61`）
- 「未執行任何指令」先印，模型文字在後，清屏序列可以把它蓋掉。修正：程式產生的狀態行放在最後一行（OUT-4），模型文字經過過濾並逐行加前綴（OUT-1）；錯誤只顯示 reason code，不回顯模型鍵名。

### D. HTTP 與 Provider（SPEC §10）

**D1｜環境變數 proxy 攔截本機請求**（R1，新發現）
- 設有 `http_proxy`、未設 `no_proxy` 時，送往 `127.0.0.1` 的請求被轉給 proxy，且帶著 `Authorization: Bearer <key>`。與已知的 redirect 問題同一處修正：專用 opener，`ProxyHandler({})` 加上不跟隨 redirect 的 handler。

**D2｜生成參數與 thinking 未顯式控制**（R8）
- 預設 `temperature=0.0`（貪婪），與 D4（模型卡建議值，k = 3）不符。
- 未送 top_p、top_k、presence／repeat penalty：Ollama 會套用 Modelfile 的預設值，vLLM 可能套用模型的 generation config。兩邊「相同設定」不成立。
- 未送 thinking 開關：qwen3.6 預設開啟；Ollama 的 `num_predict=2048` 會被推理 token 吃掉，可能截斷。

**D3｜Ollama 的模型延遲混入 metadata 呼叫**（`providers.py:68` 在 `propose()` 內；`harness.py:49-51` 計時包住 `propose()`）
- 每筆 Ollama 推論前先呼叫 `/api/tags`、`/api/ps`，這兩次 HTTP 時間被算進 `model_latency_seconds`，vLLM 沒有。兩邊延遲比較因此不公平。修正：載入檢查移到計時範圍外，或 provider 回傳分段時間。

**D4｜沒有擷取 Ollama 的計時欄位**
- 只存 `prompt_eval_count`、`eval_count`；`load_duration`、`prompt_eval_duration`、`eval_duration`、`total_duration` 都被丟掉，無法事後判斷這筆有沒有觸發載入（PRV-8）。

**D5｜逾時與連線失敗合併**（`providers.py:58-59`）
- 兩者都是「Model connection failed or timed out」，無法區分 `TIMEOUT` 與 `PROVIDER_ERROR`，也無法標記 `after_timeout`。

**D6｜模型身分紀錄不足**（`providers.py:102`、`106`）
- Ollama 未保留 `digest`；vLLM 未保留 `root`。名稱相同不代表權重相同（PRV-9）。

**D7｜實際送出的 request body 未記錄**
- payload 在 provider 內組成，Log 只有 `config.public()`。PRV-3 要求記錄實際送出的內容（去除金鑰）。

### E. 與 D0～D13 定案不一致（必改，不是 bug）

| 編號 | 現況 | 定案 | 位置 |
|---|---|---|---|
| E1 | 模型看得到 `localized`、`navigation_ready`、topic／action 名稱、座標，以及每個工具的 `preconditions` 與 `ros2_command_mapping`（R7） | D0：只給工具 id／說明／參數 schema 與 waypoint 名稱 | `harness.py:15-18` |
| E2 | System prompt 寫「unknown named destinations are unsupported」；資料集 `unsupported-location`（Navigate to warehouse）期望 UNSUPPORTED | D9：CLARIFICATION 並列出可選地點 | `harness.py:12`、`data/evaluation.json` |
| E3 | System prompt 無 message 語言規則；仍提到使用者聲稱與前置條件 | D11：跟隨使用者語言；D0 後前置條件不給模型 | `harness.py:12` |
| E4 | `get_robot_pose` 讀 `/amcl_pose` | D2：`tf2_echo map base_link` | `tools.json`、`environment.json`、README |
| E5 | 預設 temperature 0，評測每題 1 次 | D4：模型卡建議值，k = 3 | `providers.py:18`、`evaluation.py` |
| E6 | 無 Knowledge 開關 | EXP-1：A／B 兩組 | `harness.py`、CLI |

E2 改的是既有題目的 Expected。目前還沒有任何真實模型輸出，所以現在改不違反「預先註冊」；但改完後要 commit，之後不得再依結果調整。

### F. 評測與資料（SPEC §12.2、§15）

- **F1** 沒有 run 目錄、manifest 或 summary 檔；報表只在全部跑完後印到 stdout，中途失敗什麼都不留。沒有記錄 git commit 與工作區是否乾淨。
- **F2** 沒有逐筆例外隔離（`evaluation.py:54`）：任一筆 `run()` 拋出例外就整場中止。
- **F3** 語意題不支援 `environment_patch`；validator set 已支援。D0 之後只有「waypoint 不存在」需要在語意題用 patch。
- **F4** 組成：27 題中 TOOL_CALL 14（52%）、UNSUPPORTED 7、CLARIFICATION 4、NO_TOOL 2；**中文只有 8 題**。這更正了 Perplexity 附錄「中文為主、英文僅一例」的說法（它沒有看到資料集）。實際是英文為主，擴充時應補中文。
- **F5** 題目沒有 `split`、`lang`、`category` 欄位。

### G. 輕微或預防性

- **G1** Mapping 允許 `{arguments.x}` 直接放進 argv（`validation.py:23-26`，有測試刻意支援）。目前 Registry 沒有使用，所有模型參數都只當查表鍵。建議載入時限制：`{arguments.x}` 只允許用於有 `enum` 的參數。
- **G2** Fixture 載入未驗證數值有限、必要欄位存在。屬可信檔案，風險低，但 `1e999` 會讓 goal JSON 出現 `Infinity`。
- **G3** `message` 對所有決策都要求非空（`contracts.py:14`），比 D12 嚴格。TOOL_CALL 的 message 不顯示，要求非空沒有壞處，可保留。

---

## 3. 已符合，不需修改

- 先建立 Log 檔才呼叫模型（LOG-3）；獨佔建立、每事件 fsync（LOG-2、LOG-5）
- 原始回覆先寫入再解析；不重試、不修補（LOG-11、HAR-6）
- 截斷在解析前判定（STS-2）
- 重複鍵、`NaN`／`Infinity` 字面值拒絕
- Registry schema 關鍵字白名單、物件 schema 必須 `additionalProperties: false`（REG-2）
- 原子驗證；順序與重複保留；布林前置條件嚴格比對型別
- waypoint 只作查表鍵，座標來自 Fixture，goal 以 `json.dumps` 產生；argv 拒絕換行與 NUL；`shlex.join` 預覽（MAP-1、MAP-2）
- 套件內沒有 `subprocess`、`os.system` 等執行原語（TB-5）
- TOOL_CALL 不顯示模型 message（OUT-2）
- Endpoint 拒絕內嵌帳密與 query；錯誤訊息不含金鑰或服務錯誤 body
- `/doctor` 唯讀（TB-7）；Ollama 推論前確認模型已載入
- 排除 `reasoning_content`、`thinking`（PRV-6 的保存部分）
- 錯誤與截斷保留在評分分母；REJECTED 不得語意分數
- 報表記錄資料集 hash、context hash、scorer 版本
- validator set 21 題，已用 `environment_patch` 涵蓋未定位、導航未就緒、型別錯誤的前置條件

---

## 4. 修正計畫

每個 PR 都附回歸測試；不改決策策略，不新增模型呼叫。PR1～PR5 是工程修正，PR6～PR7 會改動 Baseline 內容（prompt、Registry、資料集），完成後凍結 Bundle v0。

| PR | 內容 | 檔案 | 對應 |
|---|---|---|---|
| 1 | 專用 opener（無 proxy、無 redirect）；區分逾時與連線失敗 | providers.py | D1、D5；PRV-1 |
| 2 | `parse_float` 有限性；`model_decision`／`system_status` 分欄與例外對應；`CANCELLED` | contracts.py、harness.py | A1、A2；STS、VAL-1、HAR-3、HAR-5 |
| 3 | 顯示文字由 Harness 產生並寫入 `display` 事件，再寫 `summary` 後才印；寫入失敗回傳 `AUDIT_ERROR` 而非拋出；檔案以 0600 建立；CLI 依 STS-1 回傳 exit code | harness.py、新 display.py、cli.py | B1～B4；LOG-6、HAR-1 |
| 4 | 終端過濾（Unicode C*、Zl／Zp）、逐行前綴、狀態行放最後、錯誤只顯示 reason code | display.py | C1、C2；OUT |
| 5 | 顯式送出全部取樣參數與 thinking 開關；Log 記錄實際 request body；Ollama 載入檢查移出計時、保存計時欄位；記錄 digest／root | providers.py、harness.py | D2～D4、D6、D7；PRV-3、PRV-5、PRV-8、PRV-9 |
| 6 | 模型可見 context 白名單（E1）；system prompt 依 D9、D11 修改；`get_robot_pose` 改 `tf2_echo`；Knowledge 開關（檔案之後補）；prompt snapshot 測試 | harness.py、tools.json、environment.json、README | E1～E4、E6；PRM、ENV-1 |
| 7 | run 目錄（manifest、逐筆 Log、summary）；逐筆例外隔離；`INCOMPLETE`；k 次與 seed 打亂順序；A／B arm；語意題 `environment_patch`；Log 完整性檢查；資料集補欄位、改 E2、擴充至約 40 題 | evaluation.py、data/evaluation.json | E5、F1～F5；RUN、EXP、DAT |

PR7 之後：`/doctor` 檢查 → vLLM 兩道關卡 → Smoke test 5 題。

---

## 5. 依程式調整 SPEC 的地方

程式在以下幾處比 SPEC v1.0 的寫法更簡單，SPEC 改為採用程式的做法（已同步更新 SPEC.md）：

| SPEC 原寫法 | 改採程式做法 |
|---|---|
| Fixture 拆成兩個區段 | 維持單一平面 Fixture；Prompt Builder 只渲染白名單欄位 |
| 反事實環境用多個環境檔 | 沿用 `environment_patch` |
| Fixture 存 yaw，程式換算四元數 | 沿用 Fixture 直接存四元數，不需換算程式 |
| Registry 新增 `display_name`、`not_for`、`lookup` | 不新增欄位；能力邊界寫在 `description`，查表沿用 `contains_argument` 前置條件與 `$參數` 路徑 |
| 事件名稱 `final` 等 | 沿用既有事件名稱；`summary` 作為提交標記，另加 `display` |
| 單筆模式 `--once` | 沿用 `--prompt` |
| Baseline 用 Prompt-only JSON | **D14：沿用 JSON 模式**（vLLM `json_object`、Ollama `format: json`）。只保證語法是 JSON，不限制工具或地點名稱，因此沒有「被迫選錯」的風險；兩邊對稱且已實作。Prompt-only 與 JSON Schema 受限輸出改列 P2 對照組。Smoke test 需確認兩邊在 thinking 關閉時正常輸出 |
| `message` 只有非 TOOL_CALL 需非空 | 沿用程式：所有決策都需非空 |

---

## 附錄 R：重現結果

腳本 `repro.py` 放在 repo 外，以 mock provider 與本機 HTTP 伺服器執行，不連線模型。

| 編號 | 情境 | 結果 |
|---|---|---|
| R1 | 設定 `http_proxy`，送請求到 `127.0.0.1:9` | proxy 收到 `GET http://127.0.0.1:9/v1/models`，帶 `Authorization: Bearer SECRET123` |
| R3 | 回覆含 `1e999` | `status=ERROR`，事件為 request → visible_raw_response → raw_tool_proposal → error → summary（缺 parsed_proposal） |
| R4a | `command_preview` 寫入失敗一次 | `status=TOOL_CALL`；單筆模式印出預覽、exit 0 |
| R4b | 除 `request` 外的事件都寫入失敗 | `run()` 拋出 OSError；互動模式 exit 1、印「設定…無效」，下一筆輸入未處理 |
| R5 | 評測第 2 筆模型呼叫時按 Ctrl-C | 評測繼續跑完 27 筆；第 2 筆記為 `ERROR` |
| R6 | REJECTED 鍵名與 CLARIFICATION message 含 ESC／CR | 輸出含 ESC 與 CR；「未執行」提示在第一行 |
| R7 | 模型可見 context | 環境含 localized、navigation_ready、topic／action、座標；工具含 preconditions、ros2_command_mapping |
| R8 | 實際送出的參數 | vLLM：temperature 0.0、max_tokens、json_object；Ollama：temperature 0.0、num_predict、format json。兩者都沒有 top_p／top_k／penalty／thinking |
