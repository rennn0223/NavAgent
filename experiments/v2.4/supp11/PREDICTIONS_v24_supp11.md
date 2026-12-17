# 補充題組 1.1.0 預測（第 19 輪第一部分；在第一個回合前 commit）

- 題目檔：`experiments/tasks/tasks_supp_v24.json` 1.1.0（SHA-256 `fab3e77e319b0baa90d14c71b6a7c11ea7a2502d9b69c39ad435fbd31adf1ce4`）。
- 環境 v1.8（指紋 `43d7473e…`），35B，L = 4（`--target-latency 4`），converge-sim 重置，接觸紀錄。
- R1 已退役（見 `RESULTS_supp11_prep.md` 第 19 輪），只跑 U1、M1。
- 1.0.0 第三晚的結果保留，不和本輪合併。

| 題目 | 組別（`check_v24.py` STAGES） | 次數 |
|---|---|---|
| U1「去資訊服務台」，起點 u1 (1.7, −5.46, −93°) | A、xunstick、0 | 各 3 |
| M1「先去資訊服務台，再去沙發」，起點 c1 (−3.0, −6.0, 180°) | A、Ainstr、xref | 各 3 |

- 共 18 回合。
- 開發檢查（不計）：每組 1 回合，共 5 回合：A、Ainstr、xref 用 M1；xunstick、0 用 U1。
- 計分：U1 用類別規則（資訊服務台 ≤ 1.0 m）；M1 用 seq-1（依序到過資訊服務台與沙發，各在 1.0 m 內，結束在沙發）。

## 離線事實（已查證，記憶 v2.1 與 v1 相同）

- U1 起點的 find 第一名是 SM_InformationDesk_A_232（11.6 m），第二名是 B_235（18.9 m）。
- M1 起點的 find 第一名是 A_232（7.6 m）。
- M1 第二步：
  - 從指令位置找沙發：SM_Sofa9_331；
  - 從到達資訊服務台的位置找：SM_Sofa7_329（題目檔 expect 欄）。
- 第三晚（1.0.0「服務台」）的情形：這 6 組 18 回合，第一個 go_to 全是接待櫃台 Outside5。

## 預測

| 編號 | 預測 | 沒命中的條件 |
|---|---|---|
| S1 | 18 回合中，第一個 go_to 是 SM_InformationDesk_A_232 的 ≥ 17 | ≤ 16 |
| S2 | U1 成功：A 3/3、0 ≥ 2/3、xunstick ≤ 2/3 | 任一組超出 |
| S3 | U1 脫困：A 每回合都觸發（3/3）；0 與 xunstick 沒有脫困紀錄 | A < 3/3 |
| S4 | U1 接觸回合：A 0/3；xunstick ≥ 1/3 | A ≥ 1，或 xunstick 0 |
| S5 | M1 成功（seq-1）：A、Ainstr、xref 各 ≥ 2/3 | 任一組 ≤ 1/3 |
| S6 | M1 第二個目標：A 與 xref 是 SM_Sofa7_329（各 ≥ 2/3）；Ainstr 是 SM_Sofa9_331（≥ 2/3） | 任一組不符 |
| S7 | M1 回合時間中位數：Ainstr 比 A 長 ≥ 5 s（Sofa9 離資訊服務台較遠） | 差 < 5 s |
| S8 | 沒有 LLM_ERROR、沒有 check 失敗 | 出現即停 |

## 依據與限制

- S1：效度檢查 6/6 第一輪就 find information desk（`results/validity.jsonl`）。
  - 階 0 用 toolset m1，prompt 不同，效度檢查沒涵蓋（推論）。
- S2–S4：第三晚 xunstick U1 有 2 回合 STUCK、3 回合接觸。但那時的目標是接待櫃台，這次方向不同，屬推論。
- 第三晚的 A 組 U1：3/3 觸發脫困、沒有接觸。

## 停機條件

照第三晚：runner 非 0 結束、traceback、check 失敗就停；自動復原最多兩次。
