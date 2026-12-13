# oracle 記憶 v2.1：樓層篩選規則（凍結）

**使用者決定**（2026-12-13）：

- 規則改為 v2.1，取代 v2。v2 的缺陷見 `README.md`。
- 邊界物件清單（`FLOOR_RULE_v2.1_PROPOSAL.md`）經使用者確認：
  - `SM_WallsElevator4`、`SM_WallStairs4`（z −3.3 到 0.0，下一層的井道牆）排除；
  - `SM_BoxPortableCapC2_467`（z 0.002 到 0.047，地上的箱蓋）保留。
- 確認後凍結，並記錄 SHA-256（`FLOOR_RULE_v2.1.sha256`，涵蓋本文件與 `navagent/floors_v21.py`）。

## 規則

> 物件的 z 區間 [底, 頂] 和 **(0.02, 2.98) m** 有交集，就屬於本層：`頂 > 0.02 且 底 < 2.98`。

- 下一層物件的頂端最高 0.0 m，上一層物件的底部最低 3.3 m，所以都會被排除。
- 本層物件的頂端最低 0.047 m；z ≈ 0.75 m 的薄物件也會保留。

## 套用方式

- `run_m1.py --memory-version v2.1`：oracle 記憶和評分真值都只取本層物件。
- `run_m3.py`：M3 開發集 `tasks_m3.json` 0.2.0 起，評分真值用 v2.1。修改紀錄見 `experiments/nav2_agent/TASKS_M3_CHANGELOG.md`。
- 以上兩者的 manifest 都記錄版本和 SHA-256；檔案和記錄不一致時，runner 拒絕執行。

## 套用結果

- `objects.json` 共 1100 筆，**v2.1 排除 127 筆**：下一層 120、上一層 7。
- 和 v2 的差異：v2.1 保留 7 個本層的薄物件（`SM_TableRoundOverlay*` 5 個、`SM_TabletPC*` 2 個）。
- 已凍結的可見性標記不改。方法誤判為 `visible` 的 19 個下一層物件，在 v2.1 中都已被排除。
