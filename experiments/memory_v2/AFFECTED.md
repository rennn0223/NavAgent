# oracle 記憶 v2 的影響（2026-12-13，只列不改）

- 規則：`FLOOR_RULE.md`；程式：`navagent/floors.py`；SHA-256 在 `FLOOR_RULE.sha256`。規則在記錄 SHA-256 之後才套用。
- 逐題資料在 `affected_tasks.json`（`affected_tasks.py`）；回頭檢查在 `retro_lower_floor.json`（`retro_lower_floor.py`）。

## v2 排除了哪些物件

`objects.json` 共 1100 筆，**v2 排除 134 筆**：

| 原因 | 筆數 |
|---|---|
| 下一層（頂端 ≤ 0 m） | 120 |
| 上一層（底部 ≥ 3.3 m） | 7 |
| **本層的薄物件**（規則缺陷，見下） | 7 |

- **依類別**：箱子 44、牆 41、門 25、桌 10、櫃架 3、圍欄 3、椅 3、柱 2、櫥櫃 2、飲水機 1。
- 其中 91 個是記憶物件（牆、柱等 STRUCTURE 類別本來就不在記憶裡）。
- **可見性標記**：已凍結，不改。
  - 被方法誤判為 `visible` 的 19 個下一層物件，v2 已全部排除。
  - `not_rendered` 62 個中，61 個被 v2 排除；剩下的是本層的細圍欄 A10。

**規則缺陷（套用時才發現，規則沒改，由使用者決定）**

- 「和本層帶重疊 > 0.02 m」沒有考慮本身比 2 cm 薄的物件。
- 本層有 7 個被誤排除，都在 z ≈ 0.75 m 的桌面上：
  - `SM_TableRoundOverlay_44`、`SM_TableRoundOverlay2`～`5`：圓桌桌面覆板，厚 2 mm，類別 table；
  - `SM_TabletPC_536`、`SM_TabletPC2`：平板電腦，厚 6 mm，類別 table。
- **建議修正**：改成「物件的 z 區間和 (0.02, 2.98) m 有交集」。下一層頂端最高 0.0、上一層底部最低 3.3，所以仍然分得開，而薄物件會留下。
  - 這是規則的修改，需要使用者同意；同意後記錄新的 SHA-256，成為 v2.1。
  - 目前沒有任何實驗用過 v2，所以修改不受結果影響。

## 受影響的題目

### 正式題組（L1，`tasks_m1.json`）

| 題目 | v1 答案 | v2 答案 | find 前幾名（v1 → v2） | S1 推測（v1 → v2） |
|---|---|---|---|---|
| **water-cooler-far**「我想去飲水機」 | WaterCooler6_304（下一層）、WaterCooler5_381 | **WaterCooler5_381** | 6_304, 5_381 → **5_381** | 6_304 → 5_381 |

其他 5 題的答案、find 和 S1 推測都不變。

### M3 開發集（`tasks_m3.json`，不是正式題組，一併列出）

| 題目 | 變化 |
|---|---|
| l3-thirsty「我口渴了」 | 答案從兩台飲水機變成只有 5_381；find 第一名從 6_304 變成 5_381 |
| l5-shelf「幫我找一個書架」 | 答案少了下一層的 Rack1m_20、RackA2、RackA_27（18 → 15 個）；find 前三名原本都在下一層，v2 變成 Rack9、Rack8、Rack7；S1 推測從 Rack1m_20 變成 Rack9 |
| l3-tired「想找個地方坐一下」 | 答案少了下一層的 3 張辦公椅 ChairOffice_A31–33；find（chair）前三名原本都是這 3 張，v2 變成 Chair22、Chair21、Chair2 |
| l2-sofa-by-barrier | 答案少了 Sofa5_327、Sofa6_328：它們只是靠近**下一層**的圍欄（1.5 m 內），本層沒有圍欄在旁邊。答案從 5 個變 3 個（Sofa4、Sofa8、Sofa9） |

### 新草稿（`experiments/tasks/DRAFT.md`）

答案都沒變（草稿的答案本來就只取看得到的物件），但 find 和 S1 推測會變：

| 題目 | find（關係參照物的類別）v1 → v2 | S1 推測 v1 → v2 | 影響 |
|---|---|---|---|
| **N2** plant next to the coffee table（c3） | table：TableWorkSecurity7/8/9（下一層）、TableRound… → TableRound_corner4、corner_27… | **TableWorkSecurity7（下一層）→ Plant14** | 推測目標從「看不到的桌子」變成植物 Plant14。Plant14 不是答案（答案是 Plant10），所以仍屬「最近的不是答案」，但推測目標的性質變了 |
| **N3** sofa by the coffee table（c3） | 同 N2 | **TableWorkSecurity7 → Sofa11_333** | 推測目標變成另一組沙發，仍不是答案（Sofa6/7） |
| N1 去茶几旁邊的沙發（c2） | table：第一名 TableWorkSecurity7（下一層）→ TableC6 | Sofa8_330 不變 | LLM 若先 find table，第一名會從下一層的桌子變成真正的茶几 TableC6 |
| N4 去圍欄旁邊的盆栽（c1） | barrier：第 2、4、5 名原本在下一層，被本層圍欄取代 | 第 1 名 A_238 不變（第 2 名變了） | 推測不變 |
| K1 | 不變 | Plant7_463 不變 | — |

**由使用者決定**：每題要刪題、改答案還是保留。

- water-cooler-far 在 v2 下剩一個答案 WaterCooler5_381。它在本層，但巡檢沒拍到（not_covered），所以相機記憶找不到。
- N2、N3 在 v2 下仍是「最近的不是答案」，但推測目標不同。草稿表格的「S1 的推測目標」欄要不要改成 v2 的值，也由使用者決定。

## 回頭檢查（只讀 log）

範圍：

- stage 1–3 報告引用的 run 和 L1 推測實驗的 run，只看 **oracle 記憶**的回合。
- 相機記憶的物件 id 不是模擬器物件，不在檢查範圍內。

數字在本輪全部跑完後更新，見下方「最終數字」。

**L1 推測實驗跑完前的暫定數字**（206 回合）：

| 項目 | 結果 |
|---|---|
| LLM 最後選中下一層物件 | **32 回合**，全部是 water-cooler-far 選 WaterCooler6_304，也就是**每一個** water-cooler-far 回合 |
| S1 推測目標在下一層 | **6 回合**（推測回合共 36 個），全部是 water-cooler-far |
| find 結果裡出現下一層物件的回合（受影響回合） | 32 回合，全部是 water-cooler-far |
| LLM 選 find 第一名：全部回合，每次 go_to | 202 / 202 = **100%** |
| 同上，每回合第一次 go_to | 200 / 200 = **100%** |
| 排除受影響回合，每次 go_to | 170 / 170 = **100%** |
| 排除受影響回合，第一次 go_to | 168 / 168 = **100%** |

- 分模型（第一次 go_to，全部回合）：Qwen4 170/170、27B 18/18、4B 12/12。
- 「LLM 選 find 第一名」排除受影響回合後仍是 100%。所以錨定現象（先前記錄的 49/49）不是飲水機題造成的。
