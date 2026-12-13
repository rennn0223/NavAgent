# tasks_m3.json 修改紀錄

## 0.2.0（2026-12-13，使用者決定）

**修改**

- `defaults.memory_version = "v2.1"`：`run_m3.py` 的評分真值只取本層物件。
  - 規則：`experiments/memory_v2/FLOOR_RULE_v2.1.md`，SHA-256 在 `FLOOR_RULE_v2.1.sha256`。
  - manifest 記錄 `truth_floor_rule` 和 `truth_objects`。
- `note` 加上這一段說明。
- 題目、指令、起點、成功半徑都不變。答案仍在執行時從 `objects.json` 計算，只是候選物件改用 v2.1 篩選。

**答案的變化**

- 依 `experiments/memory_v2/affected_tasks.py`（v2.1）計算，資料在 `affected_tasks_v2.1.json`。
- M3 的先驗記憶是相機記憶，不受樓層規則影響；只有評分真值改變。

| 題目 | 答案數 v1 → v2.1 | 移除 | 新增 |
|---|---|---|---|
| l2-plant-by-reception | 不變 | – | – |
| l2-sofa-by-barrier（第 1 步） | 5 → 3 | `SM_Sofa5_327`, `SM_Sofa6_328` | – |
| l2-plant-by-sofa | 不變 | – | – |
| l3-tired（第 1 步） | 49 → 46 | `SM_ChairOffice_A31`, `SM_ChairOffice_A32`, `SM_ChairOffice_A33` | – |
| l3-visitor | 不變 | – | – |
| l3-thirsty（第 1 步） | 2 → 1 | `SM_WaterCooler6_304` | – |
| l4-reception-then-sofa | 不變 | – | – |
| l4-plant-then-reception | 不變 | – | – |
| l5-shelf（第 1 步） | 18 → 15 | `SM_Rack1m_20`, `SM_RackA2`, `SM_RackA_27` | – |
| l5-desk | 不變 | – | – |

**說明**

- **l2-sofa-by-barrier**：移除的兩張沙發本身在本層，但它們只靠近**下一層**的圍欄（1.5 m 內），本層旁邊沒有圍欄，所以不再算答案。
- **l3-thirsty**：剩下的飲水機 `SM_WaterCooler5_381` 在本層，但巡檢沒拍到（not_covered），所以先驗的相機記憶裡沒有它。
- **0.1.0 的 M3 結果**：用 v1 真值評分，照常保留，標註「v1 真值」。
