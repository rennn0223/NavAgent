# 相關研究（2026-12-13 新增 8 篇；同日補讀 3 篇）

每篇寫三件事：它做了什麼、我們借了什麼、差在哪。

**閱讀程度**

| 標記 | 意思 |
|---|---|
| **部分全文** | 讀了 arXiv HTML 全文的前約 40% 原文（引言、方法，有的含部分實驗），其餘只看到自動摘要。只靠自動摘要得到的數字標「（摘要級）」。 |
| **只讀摘要頁** | 只讀到會議或 arXiv 的摘要頁，沒有全文。 |
| **未讀原文** | 抓取被擋或找不到。這幾篇只寫書目資訊和使用者給的一句定位，不憑摘要推論。 |

引用前都要再讀全文確認。

**論文軸**

- A：受控比較（LLM 輸出物件目標、速度或固定動作）
- B：推測式移動
- C：硬體感知配置

## C 軸：同一台邊緣裝置上的 LLM 與即時任務

**Ripple: Deadline-Aware CPU-GPU Sharing for Embodied Inference**（Zhang & Ma, arXiv 2611.01067, 2026-10）〔部分全文〕

- **做了什麼**：
  - 在 DGX Spark（GB10，128 GB LPDDR5X，273 GB/s）上做 CPU-GPU 共同排程器。
  - 把 LLM/VLM 的前向計算切成可暫停的層群組，再依各 CPU 任務的截止餘裕換算 GPU 記憶體流量預算。平台沒有頻寬計數器，所以預算是線上學出來的。
  - 實作在 SGLang 的 hook 上。工作負載：costmap、MPC 控制、ORB 等 CPU 任務，搭配 Qwen3-8B／32B-FP8 與 Qwen3-VL。
- **借什麼**：它在同一平台量到的數字可以直接對照我們的結果。
  - 實測 DRAM 吞吐 190–257 GB/s；我們用 4B 校正出 201 GB/s，落在這個範圍內。
  - CPU 任務在 LLM 解碼旁會變慢 1.7–2.5 倍。這和我們量到「LLM 生成時模擬器從 0.72× 掉到 0.18×」是同一種爭用。
- **差在哪**：它保護 CPU 任務的截止時間，代價是降低 LLM 吞吐；我們不做排程器（使用者已決定）。它沒有「停車等 LLM」這種任務層指標。

**EdgePace: Deadline- and Freshness-Aware LLM Scheduling on Unified-Memory Platforms**（Mei, Pei, Wang, Wu, Canini, Xiao；arXiv 2610.37307 v2，2026-12-08）〔部分全文：讀到 §3.3 Algorithm 1 前；§4 以後是摘要級〕

- **做了什麼**：在統一記憶體的邊緣裝置上，讓 LLM 推論和有截止時間的前景任務共用頻寬。
  - 把 prefill 和 decode 切成次層級的小段（平均 2.26 ms），每段之間可以暫停。
  - 用 CPU 的 PMU 計數器（LLC miss、記憶體停頓）偵測爭用，依此讓 LLM 繼續、放慢或暫停。
  - 前景任務的截止時間錯失減少 24.1–96.1%，LLM 吞吐保留 64.9–98.5%。機器人案例是 MuJoCo 的 Panda 手臂追蹤，截止時間 40 ms（摘要級）。
- **借什麼**：「LLM 的輸出有新鮮度期限」這個想法，可用來界定 B 軸裡 LLM 決策過期的門檻。它的硬體表（Jetson Thor 273 GB/s，摘要級）也和我們的 GB10 同頻寬級。
- **差在哪**：它靠排程器犧牲 LLM 吞吐，來保護前景任務；我們不寫排程器。它沒有從硬體規格預測延遲的公式（原文 Eq. 1 只是爭用指標），也沒有「停車等 LLM」這類任務層指標。

**Dancing in Fetters: Pareto-Optimal On-Device LLMs via Hardware Co-Design（PLAS）**（Sun et al., NeurIPS 2026 poster 151308）〔只讀摘要頁〕

- **做了什麼**：PLAS 在延遲與硬體限制下搜尋最佳的裝置端 LLM 架構。
  - 用 170 個模型（各訓練 10B token）擬合「架構 → loss」。
  - 用 roofline 硬體模型估延遲，在 Jetson Orin 上評估 1942 個候選架構。
  - 結果：在和 Qwen2.5-0.5B 相同的實測延遲下，WikiText-2 perplexity 低 19.42%。
- **借什麼**：「用 roofline 從硬體規格估延遲，再用少量實測校正」和我們 C 軸的做法相同（`docs/MODEL_PREDICTION.md`）。
- **差在哪**：它設計新架構、優化 perplexity；我們選現成模型，預測的是任務層的停車等待。摘要頁沒有延遲公式，細節要讀全文才能比。
- **注意**：
  - 會議頁的標題寫「via Hardware Co-Design」，不是我之前寫的「under Hardware Constraints」，已更正。
  - arXiv 2602.10377 標題是「Hardware Co-Design Scaling Laws via Roofline Modelling for On-Device LLMs」，摘要的數字完全相同（170 個模型、1942 個架構、Jetson Orin、19.42%）。但作者名單差一人（會議頁有 Jun Wang，arXiv 有 Jian Ying），會議頁也沒連到 arXiv。**兩者是否同一篇：未確認**，不當作同一篇引用。

**Embodied Foundation Models at the Edge: A Survey of Deployment Constraints and Mitigation Strategies**（Grover et al., arXiv 2603.16952）〔部分全文，只讀了相關章節〕

- **做了什麼**：綜述，沒有自己的實驗。它把邊緣部署的限制整理成八個障礙。
  - §2.2：邊緣上的 VLA 執行主要受記憶體流量限制，而不是算力。
  - §3.3.1：邊緣 SoC 的頻寬通常是 25–204 GB/s。
  - §3.2.2：在 Jetson Orin 上，CPU 端的 kernel 啟動開銷可占自回歸解碼端到端延遲的 30–60%。
- **借什麼**：用來支持 B-3a 的頻寬模型。也用來解釋為什麼「有效頻寬」低於名目值：固定的每步開銷被算進去了。
- **差在哪**：它的建議（快速控制與慢速語意推理分開，見 §5，該節只讀到自動摘要）是我們 SPEC §23 已採用的架構。我們要量化的是兩層之間的等待成本。

## B 軸：推測執行、邊想邊做

**Speculative Actions: A Lossless Framework for Faster Agentic Systems**（Ye et al., arXiv 2510.04371 v2；使用者清單標 ICLR 2026）〔部分全文〕

- **做了什麼**：慢的 Actor 在想的同時，快的 Speculator 預測下一個動作並先送出，對了才採用。
  - 測試環境：西洋棋、τ-bench 電商、HotpotQA、OS 參數調整。
  - 摘要寫的效果：準確率最高 55%，延遲最多減 20%。命題 1 證明延遲減少的上限是 50%。
- **限制**：原文明確要求推測出去的副作用只能是冪等、可逆或在沙盒裡，猜錯要有回滾或補償。OS 調參例外，用「最後寫入為準」，不回滾。
- **借什麼**：框架本身，以及「延遲減少有上限」這種分析。
- **差在哪**：車子的移動不能回滾，但可以「部分正確」。往兩個候選目標的共同方向走，猜錯也還在路上。這是 B 軸和它的根本差異。

**Speculate with Memory: Lossless Acceleration for LLM Agents**（Li et al., arXiv 2607.12236）〔部分全文〕

- **做了什麼**：推測者（GPT-4.1-mini）在閒置時間預測下一個動作或觀測。它有三種線上記憶：轉移表、相似片段的情節記憶、重複錯誤追蹤。
  - 表 2，回放評估：WebArena 準確率 19.8 → 23.7，ALFWorld 16.3 → 40.0。
- **限制**：原文 §2.1 規定只能先執行無副作用的操作（LLM 呼叫、唯讀查詢）。寫入類動作排除，猜錯直接丟掉。
- **借什麼**：讓推測者從歷史學習。我們的任務重複性高（同一棟建築），可借用。
- **差在哪**：它完全排除有副作用的動作，而移動一定有副作用。

**Parallelizing Tool Execution and LLM Generation for Low-Latency Agent Serving**（系統名 PASTE；Sui et al., arXiv 2603.18897 v3）〔部分全文〕

- 註：使用者清單寫的「Act While Thinking」不是它的標題，以 arXiv 頁面為準。
- **做了什麼**：
  - 從反覆出現的 session 模式預測下一個工具呼叫（含參數），在 LLM 生成時先執行。
  - 結果先放在 session 狀態外，LLM 發出相同呼叫才採用。
  - 另有共同排程器，避免省下的工具時間變成 vLLM 排隊時間。
  - 在 8×A100 上量到工具執行占端到端延遲 45–57%。平均完成時間減 43.5%（摘要級：p99 最多減 55.4%）。
- **限制**：有副作用的工具要經過政策核准或改用不改狀態的版本。超過 2 萬個推測動作中，602 個被標為有副作用，全部被擋下沒有提交（摘要級）。
- **借什麼**：「生成時先動、確認後才算」的流程，以及 top-k 預測。
- **差在哪**：它的瓶頸是工具延遲；我們的瓶頸是 LLM 本身（go_to 決策中生成占 1.2–1.5 s／2 s）。而且我們先動就無法撤回。

**Slow Brain, Fast Planner: Latency-Resilient VLM-Augmented Urban Navigation**（Peng, He, Li, Ma, Zhou；arXiv 2606.20458 v1，2026-06-18）〔部分全文：§1–§4.2 原文，§4.3 實車結果以後是摘要級〕

- **做了什麼**：
  - 快的局部規劃器每個控制週期（5–20 Hz）產生候選軌跡。慢的 VLM 只從編號候選裡選一條，或選「停」。
  - VLM 以固定頻率（預設 1 Hz）持續送出查詢，不等上一個回覆。車子不停，用最新到達的回覆。
  - 過期的選擇先用里程計補償位移，再依時間衰減加權融入新候選的評分（Eq. 2–3，τ 3–5 s）。
  - 閉環模擬（§4.2）用「延遲的 oracle VLM」，延遲 0–5 s：分數融合在 5 s 時仍有 > 80% 成功；「停下來等 VLM」（VLM Hold）在 4 s 時接近 0。
- **借什麼**：
  - 實驗設計：用人工延遲的 oracle 當橫軸，和我們 `--inject-delay` 的先導實驗相同。
  - 「停下來等」當對照組。
  - 用時間衰減處理過期決策，可以當 B 軸策略 S3 的參考。
- **差在哪**：
  - 它的 VLM 選的是幾公尺內的局部軌跡；我們的 LLM 選的是物件目標，Nav2 負責整段路徑。
  - 它沒有從硬體和模型配置預測延遲（Table 2 只列各模型實測延遲 1.7–22 s）。
  - 它的主要指標是 ADE 和接管次數，不是停車時間占比。

## 待辦

- EdgePace、Slow Brain：補讀實驗章節的原文（目前是摘要級）。
- PLAS：讀全文，取得延遲公式；確認是否就是 arXiv 2602.10377。
- 其他四篇：補讀後半部的實驗章節。
