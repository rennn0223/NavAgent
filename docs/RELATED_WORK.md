# 相關研究（2026-12-13 新增 8 篇）

閱讀程度標示：**摘要**＝只讀了 arXiv 摘要頁，**未讀原文**＝全文沒讀過。這 8 篇目前都只讀到摘要或完全找不到，所以「與本研究的關係」是根據摘要推論，引用前要讀全文確認。

對應的論文軸：A 受控比較（LLM 決策 vs 循序基線）、B 推測式移動／等待時間、C 硬體感知配置（同一台 DGX Spark 上 LLM、模擬器、感知共用 GPU 與統一記憶體）。

## C 軸：統一記憶體上的 LLM 與即時任務

**Ripple: Deadline-Aware CPU-GPU Sharing for Embodied Inference**（Zhang & Ma, arXiv 2611.01067, 2026-10）〔摘要；未讀原文〕
- 問題：在統一記憶體的邊緣設備上，LLM/VLM 推論的記憶體流量會讓同機的 CPU 感知、控制任務錯過截止時間。
- 方法：把推論切成可暫停的逐層單元，再把每個 CPU 工作的截止餘裕換算成 GPU 可用的記憶體位元組預算。
- 結果：在 **DGX Spark** 上測了四組機器人 CPU 任務組合。它是唯一同時守住 2% CPU 截止違約率與 VLM 截止時間、又保有 LLM 吞吐的方法。
- 關係：和本研究同一個平台、同一種爭用。我們量到 LLM 生成時模擬器只剩 0.18× 速度（stage 2 報告）。但使用者已決定不自己寫排程器，這篇只當作 C 軸的背景與對照。

**EdgePace: Deadline- and Freshness-Aware LLM Scheduling on Unified-Memory Platforms**（Mei et al., arXiv 2610.37307, v2 2026-12）〔摘要；未讀原文〕
- 方法：在 prefill 與 decode 中插入安全暫停點，再依爭用風險、截止餘裕與輸出新鮮度排程 LLM。
- 結果：在 OnePlus 13 與三種 Jetson 上，前景截止違約減少 24.1–96.1%，吞吐保留 64.9–98.5%。
- 關係：它的「輸出新鮮度」概念對應我們的 memory_age_s 與決策時的位姿差（pose_shift）。

**Embodied Foundation Models at the Edge: A Survey of Deployment Constraints and Mitigation Strategies**（Grover et al., arXiv 2603.16952, 2026-03）〔摘要；未讀原文〕
- 這是綜述，不是方法論文。它把部署限制整理成八個彼此耦合的障礙，稱為「Deployment Gauntlet」。
- 指出自回歸 VLA 主要受記憶體頻寬限制，並建議把快速控制和慢速語意推理分開。
- 關係：支持我們 B-3a 用頻寬模型預測解碼速度的做法，也和「LLM 慢層／Nav2 快層」的分工一致（SPEC §23）。

## B 軸：推測執行、邊想邊做

**Speculative Actions: A Lossless Framework for Faster Agentic Systems**（Ye et al., arXiv 2510.04371, v2 2026-04；搜尋結果顯示為 ICLR 2026 版本）〔摘要；未讀原文〕
- 方法：用較快的模型預測下一步動作並平行執行，預測和真正的決策一致才採用（無損）。
- 結果：在遊戲、電商、網頁搜尋上，下一步預測準確率最高 55%，延遲最多減少 20%。
- 關係：這是 B 軸「推測式移動」最直接的前身。差別在我們的動作是實體移動，猜錯的代價是走錯路，不能直接丟掉結果。

**Speculate with Memory: Lossless Acceleration for LLM Agents**（Li et al., arXiv 2607.12236, 2026-07）〔摘要；未讀原文〕
- 方法：給推測模型加三種線上記憶：轉移表、相似片段的情節記憶、壓制重複錯誤的混淆追蹤。
- 結果：動作預測準確率相對提升 19–39%，觀測預測最高 2.5 倍。推測只在閒置時跑，實際軌跡和不推測時相同。
- 關係：我們的任務重複性高（同一棟建築、同一組物件），可借用它的「推測者也從歷史學習」。

**Parallelizing Tool Execution and LLM Generation for Low-Latency Agent Serving**（系統名 PASTE；Sui et al., arXiv 2603.18897, v3 2026-06）〔摘要；未讀原文〕
- 備註：原清單寫的「Act While Thinking」並不是這篇的標題，標題以 arXiv 頁面為準。
- 方法：預測接下來的工具呼叫，在 LLM 還在生成時就先推測執行；結果先隔離，等 LLM 確認才採用。
- 結果：平均完成時間減少 43.5%，工具延遲降為 1/1.8。
- 關係：概念上就是「LLM 生成時讓 Nav2 先動」。我們量到 go_to 決策從組 prompt 到 Nav2 接受約 2 s，其中生成占 1.2–1.5 s，這段就是它要藏起來的時間。

**Slow Brain, Fast Planner: Latency-Resilient VLM-Augmented Urban Navigation**（Peng et al., arXiv 2606.20458, 2026-06）〔摘要；未讀原文〕
- 方法：VLM 從即時規劃器提出的候選軌跡中選一條。它的選擇會延遲 1–3 s，由一個免訓練的融合層用幾何相似度加指數衰減，套用到即時評分上。
- 結果：約 2000 個真實場景中 ADE 比規劃器自己選低 30%；模擬中延遲到 5 s 仍維持 80% 以上成功率。
- 關係：這是機器人領域最接近的「慢腦、快規劃」做法。它處理的「過時決策」正好對應我們 B-2 量的 pose_shift 與決策延遲。

## 未找到

**PLAS**（NeurIPS 2026）〔未讀原文；找不到〕
- 一般網路搜尋「PLAS NeurIPS 2026」找不到相符的論文。搜到的相近工作有 Dynamic Speculative Agent Planning（arXiv 2509.01920，ICLR 2026）與 IdleSpec（arXiv 2605.22154），但都不是 PLAS。
- 需要完整標題、作者或連結才能補上。
