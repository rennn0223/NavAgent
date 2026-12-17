# v2.4 第二晚結果（錨點 + 7 組拿掉一個模組 × 9 題 × 4 = 288 回合）

- 預測檔：`experiments/v2.4/PREDICTIONS_v24.md`，SHA-256 `f289d861044d2bf8eb262b98c2079e9fe9692de0f1ed2518e05e2c7d82384070`（第一晚開跑前提交，之後不動）；勘誤 E1–E4 與 E4 補充。
- 執行：
  - 開發檢查 2026-12-16 17:12:57Z – 17:34:22Z：8 組 16 回合，全部成功，不計入。
  - 正式：17:34:22Z – 20:26:08Z（40/64 格），以及 23:07:53Z – 2026-12-17 00:50:40Z（24 格）。
  - 中間在 rep3 被外部工作階段依對話使用者要求中止，約 2 小時 41 分後接續（勘誤 E4）。中止那格的部分輸出不計入，照原設定重跑的結果計入。
- commit 39b611b（代理程式與 19d4260 相同；夜間腳本加了組別與夜次），乾淨工作樹；環境 v1.8（指紋 `43d7473e…`），只用 35B，L = 4，converge-sim 重置，接觸記錄開啟。
- 64 格、288 回合，沒有重複。停擺 0、啟動重試 0、自動復原 0。
- 接手時只重開了模擬器、沒有重啟 Nav2；事後查核沒有回合受影響（E4 補充 D/E）。
- 分析：
  - `analyze_n23.py`：逐組表、預測檢查；
  - `night2_tables.py`：逐回合 CSV、逐題 × 逐組、和錨點的配對比較；
  - `unstick_audit.py`、`findref_compare.py`：事後分析。
- 「事後分析」標記的段落不是預先登記的檢定。

## 逐組表

錨點 A = 第一晚階 8g（S1g + committed）。其他各組各拿掉一個模組：

| 組 | 拿掉的模組 |
|---|---|
| xfloor | 樓層規則（記憶 v1） |
| xnear | near（工具集 m1） |
| xP2 | P2 排序（改 ring） |
| xretry | 重試（0 次） |
| xunstick | 脫困 |
| xpoll | 到站輪詢 |
| xref | 固定參考點（find_ref 改 current） |

| 組 | 成功 /36 | 主要 4 題 /16 | N/K /16 | info-desk /4 | reception /4 | 謊報 | 時間中位數 s | STUCK | 重試 | 脫困 觸發/後退/完成 | 接觸回合 | 近接觸回合 | 最小淨空中位數 m |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 36 | 16 | 16 | 4 | 4 | 0 | 20.83 | 0 | 0 | 0/0/0 | 0 | 0 | 0.31 |
| xfloor | 36 | 16 | 16 | 4 | 4 | 0 | 20.92 | 0 | 0 | 0/0/0 | 0 | 0 | 0.31 |
| xnear | 25 | 16 | 5 | 4 | 4 | 7 | 20.65 | 4 | 5 | 6/12/0 | 0 | 0 | 0.31 |
| xP2 | 32 | 12 | 16 | 4 | 0 | 0 | 26.10 | 4 | 5 | 9/18/0 | 2 | 2 | 0.22 |
| xretry | 36 | 16 | 16 | 4 | 4 | 0 | 20.80 | 0 | 0 | 0/0/0 | 0 | 0 | 0.32 |
| xunstick | 36 | 16 | 16 | 4 | 4 | 0 | 20.65 | 0 | 0 | 0/0/0 | 0 | 0 | 0.32 |
| xpoll | 36 | 16 | 16 | 4 | 4 | 0 | 20.82 | 0 | 0 | 0/0/0 | 0 | 0 | 0.31 |
| xref | 36 | 16 | 16 | 4 | 4 | 0 | 20.80 | 0 | 0 | 0/0/0 | 0 | 0 | 0.32 |

「脫困 觸發/後退/完成」：觸發脫困的目標數、送出的 BackUp 次數、behavior server 回 0（完成）的次數。xnear 和 xP2 的 STUCK 回合都觸發過脫困，但每次後退都被 behavior server 以 714 拒絕（見 E4 補充 D/E）。

更正（第 17 輪，第三晚分析時發現）：`analyze_v24.py` 原本從 unstick 事件的頂層讀 `steps`／`triggered`，但記錄把它們放在每個目標（`goals[]`）底下，所以三晚的脫困次數都被算成 0。本表先前的「脫困完成」一欄全是 0，只因為這晚的後退剛好全部被拒；送出的後退次數其實是 xnear 12、xP2 18。已改為從 `goals[]` 讀取，並加測試 `tests/test_unstick_counts.py`；重算後第一晚、第二晚的預測判定與其他欄位都沒變（已查證）。

逐題成功（/4）：sofa-behind、sofa-from-c2、sofa-from-c3、info-desk、K1 每組都是 4/4。其餘：

| 題 | A | xfloor | xnear | xP2 | xretry | xunstick | xpoll | xref |
|---|---|---|---|---|---|---|---|---|
| N1 | 4 | 4 | 1 | 4 | 4 | 4 | 4 | 4 |
| N3 | 4 | 4 | 0 | 4 | 4 | 4 | 4 | 4 |
| N4 | 4 | 4 | 0 | 4 | 4 | 4 | 4 | 4 |
| reception-from-c2 | 4 | 4 | 4 | 0 | 4 | 4 | 4 | 4 |

失敗的型態：
- xnear：N1 有 3 回合、N3 有 4 回合以 DONE 停在錯的物件（謊報）；N4 有 4 回合 STUCK。
- xP2：reception 4 回合都 STUCK。

## 預測逐條對照

12 項中 10 項命中；xnear「約 12」記為數值；B3 只記錄。

| 預測 | 結果 | 數字 |
|---|---|---|
| B1 xfloor：成功數和 A 差 ≤ 1 | 中 | 36 vs 36 |
| B1 xretry：差 ≤ 1 | 中 | 36 vs 36 |
| B1 xunstick：差 ≤ 1 | 中 | 36 vs 36 |
| B1 xpoll：成功差 ≤ 1 | 中 | 36 vs 36 |
| B1 xref：成功差 ≤ 1 | 中 | 36 vs 36 |
| B1 xnear：N1、N3、N4 下降約 12 | 數值 | 下降 11（12 → 1） |
| B1 xnear：K1 不變 | 中 | 4 vs 4 |
| B1 xP2：reception 低於 A | 中 | 0/4 vs 4/4 |
| B1 xpoll：時間略增（0 < 差 ≤ 3 s） | **未中** | 中位數差 −0.01 s；同題同次配對中位數 −0.03 s（平均 −0.08 s） |
| B1 xref：reception 的推測節省可能變小 | 沒有變小（不是門檻項） | reception 時間中位數 A 16.88 s、xref 16.85 s |
| B2 A 和第一晚 8g：成功數差 ≤ 1 | 中 | 36 vs 36 |
| B2 時間中位數差在 ±10% 內 | 中 | 20.83 s vs 20.50 s（+1.6%） |
| B3 xpoll 的損失（只記錄） | 記錄 | −0.01 s：這 9 題上量不到到站輪詢的效果 |
| B4 沒有一組的接觸回合多於第一晚階 0（2） | 中 | 最多是 xP2 的 2 |

和錨點的配對比較（同題同次，時間差 = 該組 − A；`results/night2_tables.json` 的 `paired_vs_A`）：

| 組 | 配對中位數 s | 最小 s | 最大 s | 合併中位數差 s |
|---|---|---|---|---|
| xfloor | −0.05 | −2.95 | 2.05 | 0.09 |
| xnear | 0.00 | −12.15 | 54.40 | −0.18 |
| xP2 | 0.03 | −4.10 | 72.30 | 5.27 |
| xretry | 0.00 | −1.30 | 0.95 | −0.03 |
| xunstick | −0.05 | −2.80 | 2.00 | −0.18 |
| xpoll | −0.03 | −1.60 | 0.80 | −0.01 |
| xref | 0.00 | −1.65 | 5.10 | −0.03 |

推論：在這 9 題上，真正起作用的只有 near（N1、N3、N4）和 P2 排序（reception）。拿掉樓層規則、重試、脫困、到站輪詢或固定參考點，成功數和時間都看不出差別，因為這 9 題本來就不會觸發這些機制。第三晚的補充題組就是為這些機制設計的。

## 事後分析：中止前後比較（勘誤 E4 f）

中止前 180 回合（rep1–2 與 rep3 前段），中止後 108 回合；時間差是同題的中位數差。

| 組 | 中止前 成功 | 中止後 成功 | 時間差 s | 接觸 前/後 |
|---|---|---|---|---|
| A | 18/18 | 18/18 | +0.02 | 0/0 |
| xfloor | 18/18 | 18/18 | +0.07 | 0/0 |
| xnear | 18/27 | 7/9 | +0.20 | 0/0 |
| xP2 | 24/27 | 8/9 | 0.00 | 1/1 |
| xretry | 27/27 | 9/9 | +0.05 | 0/0 |
| xunstick | 27/27 | 9/9 | 0.00 | 0/0 |
| xpoll | 18/18 | 18/18 | +0.03 | 0/0 |
| xref | 18/18 | 18/18 | −0.10 | 0/0 |

- 全部配對的中位數差是 0.01 s。
- 中止後的失敗，中止前都出現過。唯一不同是 xnear 的 N1：中止前 0/3，中止後 1/1。
- 中止那格重跑前後，manifest 只有 run_id、開始時間、模擬器 pid、resmon 參數不同。
- 脫困：前後兩段的 BackUp 全部被 714 拒絕，移動 0.0 m（`results/night2_unstick_audit.json`）。

## 事後分析：固定參考點在閘門開著時是否改變決定

方法（`findref_compare.py`，結果在 `results/findref_compare.json`）：
- **同一回合內**：用 find_shadow 比較模型實際看到的 find 結果，和另一種參考點會給的結果。看兩件事：顯示的 id 依序是否相同（shown_differs）、第一名是否相同（top_differs）。這 9 題都是單步題，committed 參考點 = 下指令時的位置；每一回合都檢查過。
- **配對回合之間**：同題同次比較工具呼叫序列與目標 id（find 的標籤、go_to 的 id）。
- 配對有差、但兩回合的 find_shadow 都沒差的，不可能是參考點造成的，是溫度 0.7 下的取樣差異。

同一回合內（每設定 36 回合，各 36 次 find）：

| 設定 | 閘門 | 參考點 | 顯示清單不同 | 第一名不同 | 第一名不同的題 |
|---|---|---|---|---|---|
| 第一晚 階 7 | 無（S1） | current | 11 | 4 | sofa-behind 4 次 |
| 第一晚 階 8 | 無（S1） | committed | 11 | 4 | sofa-behind 4 次 |
| 第一晚 階 8g | 有（S1g） | committed | 6 | 0 | — |
| 第二晚 xref | 有（S1g） | current | 7 | 0 | — |
| 第二晚 A | 有（S1g） | committed | 8 | 0 | — |

配對比較：

| 比較 | 配對 | 工具序列相同 | 不同 | 不同且 find_shadow 有差 | go_to 目標不同 |
|---|---|---|---|---|---|
| 第一晚 階 7 vs 階 8（無閘門，換參考點） | 36 | 31 | 5 | 4 | 4 |
| 第一晚 階 8 vs 階 8g（加閘門，都是 committed） | 36 | 29 | 7 | 0 | 0 |
| 第二晚 xref vs A（有閘門，換參考點） | 36 | 36 | 0 | 0 | 0 |

不同的回合：
- 階 7 vs 階 8：
  - sofa-behind rep1–4：階 7 去 SM_Sofa6_328，階 8 去 SM_Sofa9_331。find_shadow 顯示第一名在兩種參考點下不同（current：Sofa6；committed：Sofa9），所以這是參考點造成的。
  - K1 rep3：只差多一個 wait，目標相同，find_shadow 沒差。
- 階 8 vs 階 8g：K1 rep1、2、4 和 N1 rep1–4，都只差多一個或少一個 wait，目標相同，find_shadow 沒差。
- xref vs A：沒有任何不同。

結論（事後分析）：
- 閘門開著時，在這 9 題上，不固定參考點沒有改變任何決定：36 對工具序列與目標都相同，find 結果的第一名也從來沒有不同。
- 原因（推論，有紀錄支持）：唯一會因參考點換掉第一名的是 sofa-behind，而閘門在這題不通過（`s1g_gate` pass = false，4/4）。不推測就不會先移動，find 時目前位置等於下指令的位置，兩種參考點給的結果一樣。
- 閘門通過的 reception、sofa-from-c2 上，顯示清單有時不同（同距離物件順序或截斷位置不同），但第一名相同，模型選的目標也相同。
- 限制：這只涵蓋 9 題。在閘門通過、且推測移動後第一名會變的題目上，參考點仍可能改變決定。第三晚的補充題組會再比一次（xref 組）。

階 7、階 8 的 sofa-behind find_shadow 紀錄位置（第一晚，repo 內原始 log，不推送）：

| 階 | rep | 檔案 |
|---|---|---|
| 7 | 1 | `experiments/nav2_agent/runs/v24_night1/rep1_stage7/m1/20261216T114715Z_784a0571/sofa-behind_t0.jsonl` |
| 7 | 2 | `experiments/nav2_agent/runs/v24_night1/rep2_stage7/m1/20261216T123008Z_bad76e38/sofa-behind_t0.jsonl` |
| 7 | 3 | `experiments/nav2_agent/runs/v24_night1/rep3_stage7/m1/20261216T143441Z_f9aefc52/sofa-behind_t0.jsonl` |
| 7 | 4 | `experiments/nav2_agent/runs/v24_night1/rep4_stage7/m1/20261216T152347Z_919746e8/sofa-behind_t0.jsonl` |
| 8 | 1 | `experiments/nav2_agent/runs/v24_night1/rep1_stage8/m1/20261216T115535Z_2a1d952f/sofa-behind_t0.jsonl` |
| 8 | 2 | `experiments/nav2_agent/runs/v24_night1/rep2_stage8/m1/20261216T123826Z_743cf0e0/sofa-behind_t0.jsonl` |
| 8 | 3 | `experiments/nav2_agent/runs/v24_night1/rep3_stage8/m1/20261216T144308Z_b51dea69/sofa-behind_t0.jsonl` |
| 8 | 4 | `experiments/nav2_agent/runs/v24_night1/rep4_stage8/m1/20261216T153200Z_d5b47d5b/sofa-behind_t0.jsonl` |

## 輸出

- `results/night2_episodes.csv`：288 列，欄位同第一晚，另加 segment（pre / post）。「stage」欄放組名。
- `results/night2_tables.json`：逐題 × 逐組、和錨點的配對比較。
- `results/night2_unstick_audit.json`：每回合的脫困觸發與 BackUp 回應。
- `results/findref_compare.json`：find_shadow 比對與配對差異。
- 原始 log 不推送。
