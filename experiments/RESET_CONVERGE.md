# 回合重置：改成等條件成立（`--reset-mode converge`）

**使用者同意**（2026-12-13）：

- 只用於 L1 推測實驗（144 回合）和 S1g 冒煙測試**之後**的新實驗。
- 收斂判準寫在本文件；每回合實際等了多久都要記錄。
- 在那之前的所有 run（含本輪 144 回合與冒煙測試）都是預設的 `fixed`。

## 兩種模式

| 步驟 | fixed（預設，至今所有 run） | converge（條件，上限 = fixed 的時間） |
|---|---|---|
| 取消導航 | 等 1 s | **C1 靜止**：輪速里程計 \|v\| < 0.05 m/s 且 \|w\| < 0.05 rad/s，連續 0.3 s；上限 1 s |
| 瞬移回起點 | 相同 | 相同 |
| 初始位姿 | 送 3 次，每次等 1 s | **C2 定位收斂**，四個條件同時成立；未收斂時每 1 s 重送；上限 3 s |
| 清 costmap | 等 2 s | **C3 costmap 更新**：global costmap 發布的時間戳 ≥ 清除時的模擬時間 + 1.0 s，也就是清除後完整更新過一次（update_frequency 1 Hz）；上限 2 s |

C2 的四個條件：

1. 收到一筆 AMCL 位姿，時間戳不早於最後一次送初始位姿；
2. 位置誤差 ≤ 0.05 m，航向誤差 ≤ 3°；
3. 位置標準差 ≤ 0.10 m；
4. map → base_link 的 TF 也在同樣容許範圍內。

**到上限不算錯誤**：那一步就和 fixed 一樣結束，紀錄裡標 `*_ok: false`。之後照常跑健康檢查，健康檢查沒有改動。

## 紀錄

- **每回合**：`start` 事件多一個 `reset_wait` 欄位，內容如下：
  - `stop_s`、`stop_ok`
  - `localise_s`、`localise_ok`、`initial_pose_sends`
  - `costmap_s`、`costmap_ok`
  - `total_s`
- **manifest**：多一個 `reset_mode` 欄位，內容是模式和 `navagent/reset.py` 的 SHA-256。
- **fixed 模式**：不加這兩個欄位，所以預設 run 的 Log 和 manifest 格式都不變。

## 使用前的比對（建議）

新實驗正式使用前，先用 converge 跑一格（L1，S0，L = 1 s，18 回合），和本輪的 S0 L = 1 s 比較：

- 成功數；
- 謊報數；
- `est_pose_err_m`（目前中位數 0.002 m）；
- 阻擋行駛的等待；
- 每回合牆鐘時間。

## 程式

- `navagent/reset.py`：只用標準函式庫，測試在 `ConvergeResetTests`。
- `navagent/ros_backend.py`：`enable_amcl_pose()`、`amcl_pose()`、`sim_now()`、`global_costmap_stamp()`。只有 converge 模式會訂閱 `/carter1/amcl_pose`。
- `experiments/nav2_agent/run_m1.py`：`--reset-mode fixed|converge`。
