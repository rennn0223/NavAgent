# 規則基準線：從指令產生候選目標（2026-12-13，先寫規則、再計算）

用途：S1（直接猜）與 S2（推測式移動）的候選集合（使用者對 `docs/PROPOSAL_latency_axis.md` 的回覆，第 3 點）。目前只用於離線分析（`candidates.py`）；S1／S2 尚未實作，要等使用者看過分析結果才決定。

這套規則在看任何候選數或路徑結果之前寫定（7cffb41）。程式原本在 `experiments/v2.1_stage4/rule_baseline.py`，2026-12-13 S1 實作時原樣搬到 `navagent/rules.py`（比對邏輯與別名表未改），供 S1／S1g 與 Stage 6 規則基準線共用。之後如有修改，要記錄理由並標成事後修改。

## 輸入與輸出

- **輸入**：使用者指令（原文），以及記憶中物件的類別集合（`SemanticMemory.labels()`）。
- **輸出**：候選類別集合，以及記憶中屬於這些類別的全部物件，依直線距離由近到遠排列（和 `SemanticMemory.find` 相同）。

## 比對規則

1. 每個可詢問的類別（`navagent/labels.py` 的 CLASSES，扣掉 STRUCTURE），有一組固定的別名：英文類別名稱本身，加上常用的中文與英文說法（見下表）。別名表不依任務調整。
2. 指令先轉小寫，中文全形括號、標點視為空白。
3. **英文別名**要以完整單字比對（前後不能是英文字母）。**中文別名**用子字串比對。
4. **最長比對優先**：如果一個比中的別名完全落在另一個比中的別名範圍內，丟掉較短的那個。例如「information desk」裡的「desk」不算。
5. 比中多個類別時，候選取這些類別的聯集。
6. 一個類別也沒比中時，候選為空，策略退回 S0（停下來等 LLM）。
7. 不使用 LLM、不使用模擬真值（NTB-6）；只讀指令和記憶。

## 別名表（固定）

| 類別 | 別名 |
|---|---|
| sofa | sofa, couch, 沙發 |
| information desk | information desk, info desk, help desk, 服務台, 服務臺, 詢問處, 服務中心 |
| reception desk | reception desk, reception, front desk, 接待櫃台, 接待櫃檯, 接待處, 櫃台, 櫃檯 |
| cabinet | cabinet, file cabinet, 櫃子, 檔案櫃, 文件櫃 |
| water cooler | water cooler, water dispenser, 飲水機 |
| desk | desk, 辦公桌, 書桌 |
| table | table, 桌子, 茶几, 會議桌 |
| chair | chair, 椅子 |
| plant | plant, plants, 植物, 盆栽 |
| shelf | shelf, rack, shelves, 架子, 書架, 置物架 |
| door | door, 門 |
| box | box, boxes, 箱子, 紙箱 |
| barrier | barrier, 圍欄, 欄杆 |

已知的模糊處（照規則處理，不另外修補）：

- 「櫃台」同時是接待櫃台的別名，也是「接待櫃台」的子字串。依規則 4，「接待櫃台」只算一次。
- 「服務台」不含「櫃台」，所以不會比中接待櫃台。
- 「門」是單字元，任何含「門」的詞都會比中 door，例如「門口」。L1 題目裡沒有這種情況；L2 以上要注意。
