# v2.4 提案：遠端大模型延遲或斷線時，由本地小模型接管（只寫，不實作、不載入任何模型）

依使用者 2026-12-16 第 13 輪要求。本文件只提案與評估，未經核准前不啟動任何模型服務或容器，也不改程式。

**情境**：遠端大模型回不來時，換成本地小模型接手。

- 遠端大模型用現有的 Qwen4-35B-A3B-FP8 加延遲控制來模擬。延遲控制用 `navagent/latency.py` 的 `TargetLatencyLLM`，以模擬時間計。
- 本地小模型是 Qwen3.5-4B 或 Qwen3.5-27B-FP8，兩者都已在 `~/.cache/huggingface/hub`：4B 8.8 GB，27B 29 GB。
- 世代提醒：Qwen3.5 和 Qwen4 是不同世代。

標示說明：「查證」= 讀現有資料或設定得到；「推論」= 估計，未經量測。

## 1. 同機跑兩個 vLLM 實例是否可行

### 1.1 目前占用（查證）

資料來源：

- v2.3 正式輪全部 72 次 runner 的 `resources.jsonl`，17556 筆，2026-12-15 12:56–18:19 UTC；
- 2026-12-16 當下唯讀的 `free`、`nvidia-smi`、`ps`；
- `docker inspect qwen4-vllm`。

**整機**：

- GB10 統一記憶體，總量 124613 MB（約 121.7 GiB）。
- v2.3 期間可用量（`mem_available`）最低 **33860 MB（約 33.1 GiB）**，中位數 34082 MB；已用最高 90753 MB。
- swap 已用約 3 GiB。

**各程式占用**：

| 程式 | 占用 |
|---|---|
| qwen4-vllm（35B） | GPU 51724 MiB + RSS 約 20 GB，其中 PLE 表約 19 GiB 在 CPU 端（v2.1_stage2 REPORT） |
| Isaac Sim | RSS 約 6.9 GB + GPU 4868 MiB |
| Nav2 | 8 個程序，RSS 約 0.7 GB |

**35B 的啟動參數**：

- `--gpu-memory-utilization 0.45`、`--kv-cache-memory 12884901888`（12 GiB）；
- `--max-num-seqs 4`、`--max-model-len 32768`、`--kv-cache-dtype nvfp4`；
- 綁定 127.0.0.1:8001。

### 1.2 兩個候選模型的需求

權重和速度是在 v2.1_stage2 B-3a 單獨載入時量到的（查證），出處是 `experiments/v2.1_stage2/REPORT.md` §1.2。

| 模型 | 權重（實測） | 一次決策完成時間中位數（實測，單獨跑） | 第二實例總需求估計（推論） |
|---|---|---|---|
| Qwen3.5-4B，載入時轉 FP8 | 5.03 GiB | 0.82 s（40.7 tok/s） | 權重 5 + KV 2–4 + runtime 約 3–5 = **10–14 GiB** |
| Qwen3.5-27B-FP8 | 28.42 GiB | 4.1 s（8.1 tok/s） | 權重 28.4 + KV 2–4 + runtime 約 3–5 = **34–38 GiB** |

KV 的估計：

- 兩個模型 3/4 的層是 linear attention，KV 只存在 full-attention 層：4B 每 token 約 32 KB（bf16），27B 約 64 KB。
- 一個回合的 prompt 約 550–800 token；用 `--max-model-len 8192`、`--max-num-seqs 2`，需要的 KV 都不到 1 GiB。B-3a 當時給了 12 GiB，遠超過實際需要。
- runtime 的 3–5 GiB（CUDA graph、activation、torch）是推論，沒有量過。

### 1.3 結論（推論）

- **4B 和 35B 同時跑，加上模擬器與 Nav2：可行。** 需求 10–14 GiB，對比可用約 33 GiB，還剩約 19–23 GiB 餘量。
- **27B 和 35B 同時跑，加上模擬器與 Nav2：不可行。** 需求 34–38 GiB，已等於或超過可用的 33 GiB。在統一記憶體上，可能讓模擬器、Nav2 或 35B 被 OOM 終止。可行的替代：
  - a. **重啟 35B**，把 `--kv-cache-memory` 從 12 GiB 降到 4 GiB。實驗最多 4 個並行、每個 ≤ 32k token，4 GiB 仍足夠（推論）。約可釋放 8 GiB，27B 才放得下，但餘量只剩約 3–7 GiB，很薄。**需要核准重啟模型服務。**
  - b. **只做離線測試**（Gate 1、重播）時停掉模擬器和 Nav2，約可釋放 12 GiB。27B 可以和 35B 並存；測完重啟模擬器與 Nav2，重做檢查 a–f。
- **頻寬也會互搶（推論）。** GB10 的有效頻寬約 201 GB/s（B-3a 用 4B 校正）。兩個模型同時解碼時都會變慢：27B 每個 token 要讀約 28 GB 權重，會明顯拖慢 35B。接管設計上，兩個模型應盡量不要同時解碼（見第 4 節的 hedged 選項）。

## 2. 最便宜的第一個測試：Gate 1

**內容**：

- m1n 0.3.0，v2 題組 110 題（`experiments/gate1/prompts_m1n_v2.json`，SHA-256 `0ebe296c…`），每題 5 次，共 550 次回覆。
- 判準和 35B 相同：一題的回覆中出現連續 3 次無效，就算一次合約錯誤；錯誤率 ≤ 5% 才通過，附 Wilson 95% 信賴區間。
- 35B 的結果：0/110，信賴區間 [0, 0.034]。
- 不需要模擬器與 Nav2。

**時間估計**（推論，用 B-3a 單獨跑時的決策時間 × 550，依序送出）：

| 模型 | 純推論時間 | 加上載入與暖機（推論約 5–10 min） | 合計 |
|---|---|---|---|
| 4B | 550 × 0.82 s ≈ 7.5 min | | **約 15–20 min** |
| 27B | 550 × 4.1 s ≈ 38 min | | **約 45–50 min** |

**需要的核准**：

1. **啟動第二個 vLLM 容器**（每個模型一次），參數如下；測完由我停掉並刪除容器，35B 不動：
   - 綁定 127.0.0.1:8002；
   - 4B 用 `--quantization fp8`，和 B-3a 相同；
   - `--max-model-len 8192`、`--max-num-seqs 2`、`--kv-cache-memory` 2–4 GiB；
   - thinking 關閉，由 client 送 `chat_template_kwargs.enable_thinking=false`，和現行 `navagent/llm.py` 相同；
   - `--reasoning-parser` 用 Qwen3 的 parser，讓 content 與 reasoning 分開；reasoning 不讀、不存。
2. **27B 另外要擇一**：
   - 方案 b：測試期間停掉模擬器與 Nav2（這兩個是我啟動的 session），測完重啟，重做檢查 a–f，確認指紋；
   - 方案 a：重啟 35B 調低 KV。
   - 建議 b：不動模型服務，而且 Gate 1 本來就不需要模擬器。
3. **Gate 1 本身**：用 `experiments/gate1/screen.py --endpoint http://127.0.0.1:8002/v1 --model <served name>`，不改程式。

**建議順序**：

- 先跑 4B，因為最便宜，而且不用停任何東西。
- 如果 4B 沒通過，再決定要不要花 27B 的成本。

## 3. 回合中的任務狀態存在哪裡

**查證**（讀 `navagent/agent.py` 的 `Agent._run` 等）：

- LLM 呼叫是無狀態的 chat completions。
- **整段對話（`messages`）由 agent 保存並每次完整送出**，模型那一側沒有保存任何東西。
- 所謂「只存在 LLM 對話紀錄裡」的內容，實際上存在 agent 的 `messages` 裡。
- 但 `messages` 是 `_run` 的區域變數，目前沒有對外介面，也沒有逐輪完整記錄。log 只記解析後的 call 和 result，不記原始回覆文字。

| 只存在對話（`messages`）裡 | 存在 agent 狀態裡（有欄位） |
|---|---|
| 指令原文與第一個 observation（`instruction`、`known_labels`、起點 `robot.x/y`） | 目前目標 `_target`、目標位姿 `_goal`、上次 wait 結果 `_last_result` |
| 每輪 assistant 回覆（tool、args、`note`），包括 LLM 自己寫的意圖說明 | 最近一次 find 的 id 清單 `_last_find_ids` |
| 每輪工具結果的原文（find 的排序與距離、go_to 的 status、wait 的 drive 狀態） | 推測狀態 `_spec`（id、pose、arrived、failed、visible_state） |
| 合約錯誤的原始回覆與錯誤訊息 | 指令時的參考位姿 `_ref_pose`；goal 計數 `_goal_n`、`_goal_reported`、`_arrived_goal` |
| 已用輪數（隱含在訊息數量裡） | 重試剩餘 `_retries_left`；STUCK 偵測器與 ProximityArrival 的狀態；Nav2 的目標狀態 |

**新模型接續時需要的欄位**：

建議做法是把同一份 `messages` 原封不動交給新模型。工具合約與 system prompt 都和模型無關；不同模型只差在 chat template，由 vLLM 套用。

- `toolset` 與 system prompt 版本（m1n 0.3.0、`prompt_sha256`）；
- 完整 `messages`：system、第一個 observation、每輪 assistant（call 的 JSON）與 user（tool result）；
- 尚未回覆那一輪的狀態：送出時間、已等待的模擬時間、該輪 prompt 的位姿。這一輪會改由新模型回答，遠端的回覆若之後才到就丟棄並記錄；
- 剩餘輪數（`max_turns − turn`）、連續合約錯誤計數；
- 目前導航狀態摘要：`_target`、`_goal`、Nav2 狀態（active、succeeded、failed、idle）、推測是否在進行。這些不送給模型，因為原本的 `messages` 已包含模型該看到的部分；只用於記錄與切換判斷；
- 切換紀錄：切換時刻、原因（逾時或斷線）、新模型名稱。寫進 log 與 manifest。

**需要新增的實作**（本提案不做）：

- 一個 `FallbackLLM` 包裝器（和 `TargetLatencyLLM` 同一層），負責逾時判斷、轉送同一份 `messages`、丟棄晚到的回覆；
- 另外在 log 加一個逐輪的 `messages_sha256`，方便驗證交接內容。

## 4. 切換條件：用 Gate 2 的等待模型能否即時判斷

Gate 2 的模型（`docs/MODEL_PREDICTION.md` §4）：回合時間 T = M + O + K·s·L，阻擋等待只在車子靜止時累積。v2.3 證實這個形式在 L = 1–8 都預測得準，L = 8 時用下限規則。

**即時判斷**：在一輪請求已送出 e 秒、遠端還沒回的時刻比較兩邊。

- **繼續等的預期成本**：E[L_r − e | L_r > e] + (K_rem − 1)·E[L_r]，再乘上「這段時間車子是否靜止」的比例 s。
- **切換的預期成本**：h + K_rem·E[L_l] + p_dev·C_wrong + p_ce·C_ce。
- 當車子正在移動時（例如 S1 推測途中），等待不增加阻擋時間，**不需要切換**。
- 只有在車子靜止、而且 e 超過門檻 τ* 時才切換。τ* 由「繼續等的剩餘期望 = 切換成本」解出。

**需要的量**：

| 量 | 來源 | 能否即時取得 |
|---|---|---|
| e：本輪已等待（模擬時間） | agent 計時 | 是 |
| 車子是否靜止（s 的即時版） | Nav2 狀態 + 速度 | 是 |
| K_rem：剩餘輪數 | 依目前階段估計：find 後約 3 輪、go_to 後約 2 輪、wait 後約 1 輪；E3 / v2.3 中位數 4 輪 | 是（查表） |
| L_r 的分布與條件剩餘期望 | 模擬的網路模型（慢、斷線機率、斷線長度）；實際部署時用最近 n 輪的線上估計 | 模擬時已知；部署時需估計 |
| E[L_l]：本地模型延遲 | B-3a：4B 0.82 s、27B 4.1 s；兩個模型同時跑時需要重量 | 預先量 |
| h：交接成本 | 本地 prefill 完整 `messages`（TTFT：4B 0.08 s、27B 0.39 s）+ 取消遠端請求 | 預先量 |
| p_dev：本地模型與遠端的決策不一致率 | 第 5 節的重播 | 預先量 |
| C_wrong：一次錯誤決策的時間代價 | v2.3 事後分析 b：猜錯目標的代價約 +5–8 s（N3、K1 的 S1 配對差中位數 +4.8 s、+7.7 s） | 預先量 |
| p_ce、C_ce：合約錯誤率與重問成本 | Gate 1 + 重播 | 預先量 |

**結論（推論）**：

- 可以即時判斷。除了 L_r 的分布以外，其餘的量都能在開跑前量好，或在執行時直接讀到。
- **斷線時 L_r 的尾端是關鍵**：如果斷線是「長時間或永久」，條件剩餘期望會隨 e 增加；這時 τ* 很短，大約是幾個 E[L_r]。
- **另一個選項是 hedged 請求**：車子一靜止就同時送給本地模型，先回的有效回覆勝出。
  - 優點：不用估分布。
  - 缺點：兩個模型同時解碼會互搶頻寬（第 1.3 節），而且要定義「兩者不一致時以誰為準」。
  - 建議只當對照組。

## 5. 量測兩個模型在同一狀態的決定是否一致

**可以直接沿用的工具（查證）**：

- **`experiments/v2.1_stage2/build_replay.py`、`bench_llm.py`**（B-3a）：
  - 用 log 依 `Agent._run` 的方式重建每一輪的真實請求：system、第一個 observation，再加上每輪的 call 與 result；
  - 不需要模擬器，就能送給任一模型，並用 prompt token 數檢查重建是否正確。
  - **要補的地方**：目前只支援 m1 的 system prompt 和 v1 記憶的 known_labels，要加上 m1n 0.3.0 與記憶 v2.1；
  - **限制**：assistant 回覆是由 call 重新序列化，不是原文，token 數會有小差異。
- **v2.3 的 324 個回合 log**：每輪的 call 與 result 都在，可以在每一輪重建「同一狀態」。合計約 1400 個決策點（中位數 4–5 輪 × 324）。
- **一致性的判準可以沿用**：
  - `analyze_v22.py`：第一次 go_to 對下指令位姿的預期選擇，也就是偏離；
  - `analyze_v23.py`：A3 / N-c 的「第一次 go_to = S0 多數選擇」；
  - `classify.py`：謊報；
  - `parse_reply`：合約有效性。
- **`experiments/gate1/screen.py`**：第一輪的合約有效性（第 2 節）。

**建議的一致性指標**：

- 每個決策點比較 tool 是否相同、args 是否相同（go_to / done 的 id、find 的 label 與 near）；
- 依階段分開報（find、go_to、wait、done）；
- 對 N/K 另外報「選到的物件是否在答案集合內」。
- 35B 自己對同一請求重複 5 次的一致率當上限（temperature 0.7），用來區分「模型差異」和「取樣變異」。

**估計時間**（推論）：

- 1400 個決策點 × 每點 3 次 × 0.82 s ≈ 1 h（4B）；
- 27B 約 4.8 h；
- 35B 的自我一致性約 1.5 h。

## 需要使用者決定的事項

1. 是否核准第 2 節的 Gate 1：先 4B（啟動、測完停止第二個 vLLM 容器，127.0.0.1:8002）；27B 是否也做，以及採方案 b（暫停模擬器與 Nav2）或 a（重啟 35B 調低 KV）。
2. 網路變慢與斷線的模擬模型（延遲分布、斷線機率與長度）要不要我先提一份草案。
3. 第 5 節的重播一致性測試，要不要排在 Gate 1 之後（需要補 `build_replay.py` 的 m1n 與 v2.1 支援）。
4. 接管的實作（`FallbackLLM`、逐輪 `messages_sha256`）要等 Gate 1 與重播的結果再決定。
