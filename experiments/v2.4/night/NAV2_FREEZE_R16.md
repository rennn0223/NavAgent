# Nav2 停擺取證（第 16 輪，2026-12-16；重啟前，只讀，限時 15 分鐘）

## 經過（已查證）

| 時間（UTC） | 事件 |
|---|---|
| 09:39:09 | 開發檢查階 7 nk（K1）runner 啟動 |
| 09:40:40.001 | Nav2 log 最後一筆：bt_navigator "Goal succeeded"（K1 到達）。這之後，容器內的節點沒有再寫任何 log（沒有生命週期管理器或 bond 的訊息，沒有「開始關閉」或「沒收到心跳」） |
| 09:40:40 之後 | 階 7 runner：寫完 summary → `nav.cancel()`（取消已完成的目標）→ `nav.close()`（executor.shutdown、destroy_node、rclpy.shutdown） |
| 09:40:40–09:40:53 | 開發檢查腳本只執行：`grep Traceback`、`check_v24.py`（讀檔，不碰 ROS）、`tail`、寫鎖定檔、`check_v24.py --args`（印字串） |
| 09:40:53 | 階 8 runner 啟動；120 s 內看不到 map、導航 action、TF（`wait_ready` 逾時）→ exit 134 |
| 09:43:11 | pointcloud_to_laserscan：「laserscan 已沒有訂閱者」。這是開機以來第一次；階 8 runner 這時剛退出，所以 AMCL、collision_monitor、兩個 costmap 的訂閱在這之前就已經消失 |
| 09:47:12 | 重跑階 8，同樣逾時 |
| 09:50 | 唯讀診斷：新程序看得到 19 個節點（模擬器的節點、costmap filter 的節點），看不到 map_server、AMCL、bt_navigator、controller；`/carter1/map`、`/tf`、導航 action 的發布者都是 0 |
| 09:54 | 容器 pid 717510：CPU 0%、sleeping、92 個執行緒 |

## runner 與腳本對 Nav2 做了什麼（已查證，讀程式）

- runner 對 Nav2 只做這些事：
  - `navigate_to_pose` 送目標與取消；
  - backup action（脫困）；
  - `clear_entirely_*_costmap` 服務（重置時）；
  - 讀參數（`nav2_params.export`：list/get_parameters）；
  - `health_probe`（lifecycle GetState，只讀）。
- 沒有呼叫任何生命週期管理服務（manage_nodes、ChangeState），也沒有對 Nav2 送任何訊號。
- 開發檢查腳本在階 7 結束到階 8 開始之間，沒有任何 ROS 呼叫。

## 執行緒狀態（已查證；`threads_0954.txt` 未推送，只摘要）

- `ptrace_scope` = 1：gdb 不能附加到非子程序（需要 sudo，依規則沒有做），所以**沒有堆疊**，只有 `/proc` 的 wchan。
- 81 個容器執行緒都在 `futex_wait_queue`（等鎖）。
- DDS 執行緒：
  - participant discovery 的接收執行緒 `dds.udp.7400` 在 `futex_wait_queue`，等的是鎖，不是封包；
  - 兩個 user-traffic 接收執行緒（7009、7429）在 `__skb_wait_for_more_packets`（正常的等封包）。
- 兩次取樣間隔約 1 分鐘，只有 1 個執行緒的 CPU 時間增加了 1 tick。

## 結論

- **已查證**：Nav2 容器在 09:40:40 到 09:40:53 之間停止工作。程序沒有死，所以 `pgrep` 偵測不到。停止的時間點，正好是階 7 runner 取消目標、關閉 ROS 節點（它的 DDS participant 離開）的時候。
- **推論**：容器內部死結（幾乎所有執行緒都在等鎖，包括 DDS discovery 的接收執行緒），而且可能和一個 participant 離開有關。這是第一次發生：之前數千個回合都有 runner 進出，沒出過事。沒有堆疊，所以無法確認是 Fast DDS、rclcpp 還是 Nav2 的哪一層。
- **處置**：使用者核准重啟 Nav2（模擬器沒有重啟），重啟後檢查表 a–g 正常；並加了存活監看（errata E3）。

## 重啟與檢查表（已查證；09:56 UTC，指令同第 14 輪，模擬器沒有重啟，模型服務沒碰）

| 檢查 | 結果 | v1.8 參考（第 14 輪） |
|---|---|---|
| a. 掃描、訂閱者、指紋 | 723 束、360.0°、後方回波 0；**指紋 `43d7473e…`，22 個節點**。check a 執行時（重啟後 20 s）只列出 amcl 一個訂閱者；10:00 再查，amcl、collision_monitor、兩個 costmap 都在（discovery 還沒完成；check a 的通過條件只要求 amcl） | 同；4 個訂閱者 |
| b. 碰撞體清單 | 沒變（模擬器沒重啟） | 同 |
| c. 撞牆 | 2 個事件；事件時 footprint 淨空 −0.012 m | 2；−0.007 / −0.012 |
| d. 後方標記（倒車／面向） | 掃描 47 / 42；voxel 欄 19 / 24；local lethal 179（111）/ 216（148） | 48 / 42；20 / 23；186（118）/ 223（155） |
| e/f. costmap 片段 | global lethal Jaccard 1.000 / 0.990 / 0.982 / 0.981；local 0.976 / 0.998 / 0.968 / 0.957（Sofa6、Sofa4、Wall_2m5、Plant12） | 全部 ≥ 0.95 |
| g. info-desk、sofa-from-c2 各 2 次 | 4/4 到達，恢復 0；17.4–18.6 s；終點離目標框（真值）0.66–0.72 m | 4/4，恢復 0；18–21 s |

`recovery_checks.py`：RECOVERY CHECKS OK。全部正常。
