# B-3a 預測（量測前寫下，2026-12-13）

本檔在任何 B-3a 量測之前 commit。量測後只會在 REPORT.md 並列實測值，本檔不改。
計算方式見 `predict.py`；數字來源為 `predictions_v1_nominal.json`。

## 量測條件（預先決定）

- **請求**：重播 v1.2 Log 裡 47 個真實請求（`build_replay.py`，取自 oracle 與相機兩輪的 trial 0）。
  - 決策類型：find 12、go_to 12、wait 12、done 11。
  - prompt 450–1224 token（中位數 653）。Qwen4 原本的回應長度 21–118 token（中位數 33）。
  - 重建後與 Log 記錄的 prompt token 數 47/47 完全一致。
- **取樣設定**：與 agent 相同（temperature 0.7 等、thinking 關、json_object、max_tokens 512、串流）。
- **跑法**：
  - 單一串流，請求一個接一個送。依原回合順序跑 3 輪。
  - 第 1 輪是「首次」；第 2、3 輪是「重複」，prompt 完全相同。
  - 另外跑固定長度解碼探針：一個 prompt、`ignore_eos`、256 token，重複 5 次，用來量純解碼速度。
- **每個模型兩種設定**：prefix caching 開與關，其他啟動參數盡量和 qwen4-vllm 相同。
- **模擬器**：量測時 Isaac Sim 停掉；Nav2（CPU）照常執行。GPU 上的其他程序會在量測時記錄（resmon 與 nvidia-smi）。

## 預測

假設：單串流解碼受記憶體頻寬限制。每個輸出 token 要讀的位元組包括：

- 語言模型的 dense 權重；
- MoE 模型中被選到的專家（8/256）；
- lm_head；
- 線性注意力的遞迴狀態，每個 token 讀寫一次（fp32）。

不計入：輸入 embedding、Qwen4 的 PLE n-gram 表（vLLM 放在 CPU 端，只查少數幾列）、視覺塔、MTP。

| 模型 | 版本 | 載入後權重（預測） | 每 token 讀取 | 每 token 啟用參數 | **名目 273 GB/s 解碼** |
|---|---|---|---|---|---|
| Qwen3.5-4B（載入時轉 FP8） | 851bf6e | 4.93 GiB | 4.94 GB | 4.21 B | **55.2 tok/s**（18.1 ms/token） |
| Qwen3.5-27B-FP8 | 97f5941 | 28.75 GiB | 27.23 GB | 25.63 B | **10.0 tok/s**（100 ms/token） |
| Qwen4-35B-A3B-FP8 | 96ea0a8 | 36.91 GiB（另有 PLE 約 19.1 GiB 在 CPU 端） | 5.72 GB | 3.30 B | **47.7 tok/s**（21.0 ms/token） |

**預測重點（先寫下）**

1. **4B 不會比 35B-A3B 快很多。** 兩者每 token 讀的位元組相近（4.9 vs 5.7 GB），因為：
   - 4B 的 lm_head 是 BF16，而且綁在 embedding 上（1.27 GB），每 token 都要讀；
   - 35B-A3B 每 token 只讀 8/256 的專家。
   - 預測 4B 解碼速度約是 35B-A3B 的 1.16 倍。
2. **27B 解碼約是 35B-A3B 的 1/5**（10 vs 48 tok/s）。一個 33 token 的回應約需 3.3 s（35B-A3B 約 0.7 s）。
3. **校正版的做法**：
   - 有效頻寬 = 4B 實測解碼速度 × 4.94 GB，只用 4B 的實測；
   - 用它預測 27B 與 35B-A3B 的解碼速度；
   - TTFT 依每 token 啟用參數比例縮放 4B 的實測（prefill 受算力限制）：27B ≈ 6.1 × 4B，35B-A3B ≈ 0.78 × 4B。
   - 名目版不預測 TTFT，因為我沒有可靠的 GB10 名目算力數字。
4. **預期誤差方向**：
   - 每步都有固定開銷（kernel 啟動、取樣、串流），會被一起算進「有效頻寬」。
   - 因此校正版可能高估 27B 的耗時：大模型的固定開銷占比較小，實測應比預測快。
   - MoE 的路由與 gather 開銷則可能讓 35B-A3B 比預測慢。
5. **Prefix caching**：
   - 首次輪：所有請求共用約 400 token 的 system prompt，開 caching 時 TTFT 應降低約 50%。
   - 重複輪：開 caching 時 TTFT 應降到只剩最後一個區塊與一次 forward 的時間，預測 < 首次輪的 30%。
   - 關 caching 時首次與重複輪相同。
   - 例外：Qwen3.5 與 Qwen4 都是混合注意力（線性注意力層有遞迴狀態）。如果這版 vLLM 對這類模型的 prefix caching 只在區塊邊界生效或有限制，效果會變小；量測時以 vLLM 的啟動 log 為準並記錄。
   - prefix caching 不影響解碼速度（±5%）。
6. **記憶體**：載入後權重如上表。KV cache 照原設定固定 12 GiB（`--kv-cache-memory`）。

**揭露**：寫這份預測前，我已在 qwen4-vllm 的啟動 log 看過 Qwen4 的實際載入量（36.5 GiB）。上表 Qwen4 的權重預測（36.91 GiB）並不是盲測。其他數字（4B、27B 的記憶體，三個模型的速度）都還沒量過。

**代差提醒**：Qwen3.5（4B、27B）與 Qwen4（35B-A3B）是不同世代的模型（架構、訓練資料、PLE 都不同）。這裡比的是硬體上的速度與記憶體，不能當作「同一家族只改大小」的比較。

## 校正版（2026-12-13，只用 4B 實測，在量 27B 之前 commit）

- **校正輸入**：4B、prefix caching 關。
  - 固定長度解碼探針中位數：40.65 tok/s。
  - 重播首次輪 TTFT 中位數：0.085 s。
- **有效頻寬** = 40.65 × 4.943 GB = **200.9 GB/s**，約為名目的 74%。
- **用同一個有效頻寬預測**：
  - Qwen3.5-27B-FP8：解碼 **7.4 tok/s**，TTFT **0.518 s**。
  - Qwen4-35B-A3B-FP8：解碼 **35.1 tok/s**，TTFT **0.067 s**。
- 數字來源：`predictions_v2_calibrated_4b.json`。

**順序揭露**：Qwen4 是在 4B 之前量的。它不必下載，又是原本的服務模型，所以先量了；結果是解碼 36.0 tok/s（cache 開）、31.4 tok/s（cache 關）。校正只用 4B 的兩個數字，計算方式在上面 commit 時就已固定（`predict.py`），沒有其他可調的參數。但 Qwen4 的校正預測不算盲測，只有 27B 是在量測前寫下的。
