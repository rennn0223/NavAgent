# 相關研究（2026-12-13 新增 8 篇）

每篇寫三件事：它做了什麼、我們借了什麼、差在哪。

**閱讀程度**

| 標記 | 意思 |
|---|---|
| **部分全文** | 讀了 arXiv HTML 全文的前約 40% 原文（引言、方法，有的含部分實驗），其餘只看到自動摘要。只靠自動摘要得到的數字標「（摘要級）」。 |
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

**EdgePace: Deadline- and Freshness-Aware LLM Scheduling on Unified-Memory Platforms**（Mei et al., arXiv 2610.37307）〔未讀原文：arXiv 抓取被擋〕

- 使用者給的定位：統一記憶體平台上兼顧截止時間與資料新舊的 LLM 排程，含機器人追蹤案例。
- 讀到原文前不寫內容。

**PLAS**：原清單寫作「Pareto-Optimal On-Device LLMs under Hardware Constraints」（NeurIPS 2026）〔未讀原文〕

- 搜尋到的完整標題是「Dancing in Fetters: Pareto-Optimal On-Device LLMs under Hardware Constraints」。另有一篇 arXiv 預印本 2602.10377（「Hardware Co-Design Scaling Laws via Roofline Modelling for On-Device LLMs」），搜尋結果說是同一個框架。兩者的關係與發表場合都還沒核對。
- 使用者給的定位：用 roofline 硬體模型估延遲、探索準確度與延遲的 Pareto 前緣，作為 C 軸的方法參考。
- 讀到原文前不寫內容。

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

**Slow Brain, Fast Planner**（Peng et al., arXiv 2606.20458）〔未讀原文：arXiv 抓取被擋〕

- 使用者給的定位：延遲實驗設計的參考（橫軸是延遲，對照組是停下來等）。
- 讀到原文前不寫內容。

## 待辦

- EdgePace、Slow Brain、PLAS：需要換一個可以讀 arXiv 的環境（例如使用者自己的瀏覽器）。
- 其他四篇：補讀後半部的實驗章節。
