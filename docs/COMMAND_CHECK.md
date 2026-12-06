# 預覽指令在 Jazzy 的語法查核

日期：2026-12-03。只讀原始碼，未在實機執行（POC 不執行 ROS 2 指令）。

來源：
- `ros2/ros2cli` 分支 `jazzy`，commit `0b0bef7982613a1ef14f2aa260829df88bd9cdb6`：`ros2topic/ros2topic/verb/echo.py`、`ros2topic/ros2topic/api/__init__.py`
- `ros2/geometry2` 分支 `jazzy`，commit `f702874b1c8535d6a038230ab2cda0ba5d521ebd`：`tf2_ros/src/tf2_echo.cpp`

## `ros2 topic echo /navigate_to_pose/_action/status --once`

- **讀隱藏主題不需要額外旗標。** 沒給訊息型別時，`echo` 以 `get_msg_class(..., include_hidden_topics=True)` 查型別，所以 `_action/status` 這類隱藏主題可以直接 echo。`--include-hidden-topics` 只影響 `ros2 topic list` 與 Tab 補全。
- **`--once` 存在**：印出第一則訊息後結束。
- **QoS 自動配合發布端**：若所有發布者都是 `TRANSIENT_LOCAL`，echo 也用 `TRANSIENT_LOCAL` 訂閱，因此能立刻收到最後一則狀態。
- **要注意的情況**（未來真的要執行時才相關）：
  - Nav2 沒在跑、主題不存在時，型別查不到，指令報錯「Could not determine the type for the passed topic」。可在指令中明寫型別 `action_msgs/msg/GoalStatusArray` 避免。
  - 若從未有人發布過狀態，`--once` 會一直等，需要 `--timeout`。

## `ros2 run tf2_ros tf2_echo map base_link`

- **參數順序正確**：用法為 `tf2_echo source_frame target_frame`，內部呼叫 `lookupTransform(map, base_link)`，輸出的是 `base_link` 在 `map` 中的位姿，符合 D2。
- **會持續輸出**：Jazzy 版只有 `-r`（頻率，預設 1 Hz）、`-t`（固定查詢時間）、`-p`（精度），**沒有**限制輸出次數的選項，會一直印到 Ctrl-C。之後若要真的執行，需要外部逾時或改用程式化的 TF 查詢。

## 結論

兩個預覽字串在 Jazzy 語法上都成立，POC 不需修改（指令映射屬實驗條件，未變動）。上面「要注意的情況」只在未來實際執行時需要處理。
