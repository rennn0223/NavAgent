# 模擬凍結（2026-12-18，第 22 輪）

- **凍結日期**：2026-12-18（UTC）。
- **標籤**：`sim-freeze-2026-12-18`，打在 `v2.3-prep` 上加入本檔的那個 commit。
- **之後的規則**：從這個標籤起，模擬環境、題組、預測與評分規則都不再改。之後只做兩件事：離線分析（標明事後分析）與口語句子的離線測試（另行凍結）。
- **重開模擬器**：要重開必須使用者核准，用下面的啟動設定，並重跑 `experiments/v2.3/env_v1.8/RESTART_CHECK.md` 的檢查 a–g。

## 1. 環境與啟動設定

| 項目 | 版本 | 指紋或 SHA-256 |
|---|---|---|
| 環境版本 | v1.8（CONDITIONS.md「v1.8」） | — |
| Nav2 執行中參數 | 22 個節點 | 指紋 `43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936`（第 21 輪最後一格的 manifest，和 `env_v1.8/RESTART_CHECK.md` 相同） |
| Nav2 參數檔 | `navagent/config/nav2_carter1.yaml` | `93b2bd3ee4f12d003411ca29ef84e5125d1a9402323ba110c5d9f7268f0c6dfb` |
| Nav2 啟動檔 | `navagent/config/carter1_nav.launch.xml` | `d5113d1befa8f4e7552581f90e702d616f54de9ebd3f15eaf30faf4f365d58e9` |
| 車體啟動檔 | `navagent/config/carter1_robot_v1.4.launch.xml` | `58851fa98b09f5cfabc6c6b102b0b73ccbcc30906f5317b004f714a7b69fd95e` |
| 靜態地圖 | `navagent/config/maps/office_v1.3.yaml` | `22ff682eabb6fe33478528be54dde502da28f1802544b84e2d767b37789c2655`（png `415a2870…`） |
| keepout | `navagent/config/maps/keepout_v1.1.yaml` | `a13e3efa03a6984ac0a9063340d8ccf6154d7dd744298e1dfbe003fb24d1c44f`（png `88c1e3d2…`） |
| 場景 | `USD/NavAgent.usd` | `97b6b73a126d4e7bc4f1e125d811212d2a8312b8bdaba36de80351c6b9b605a6` |
| 場景物件清單（模擬器輸出） | `objects.json` | `9b7ec2ec9769f4c19fe853cfc118cdbe121f6ae30415201fc4c17c957788eb58` |
| 接觸紀錄 | `navagent_sim.py --contacts`，census | `89e00116…`（census）、`f6df3733…`（模組） |
| Isaac Sim | 6.2.0-rc.14（安裝目錄名稱是 isaacsim-5.1.0） | kit 110.4.0 |
| ROS 2 | Jazzy | — |
| 模擬器程式 | `scripts/navagent_sim.py` | `b83abd911ac9a3ac4700cd54aae51be055d10809b128738f607304483215202b` |
| 啟動腳本 | `scripts/navagent_stack.sh` | `c78fdf664abc9755e270d535b188130f1ab6a4c6435f639e25bbf7a170b9b52e` |

停機前實際在跑的程序（2026-12-18 讀 `/proc`；工作目錄 `~/NavAgent`）：
- tmux `sim`：`~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir <工作暫存目錄>/io --camera 480x640 --contacts`，輸出 tee 到 `<io>/sim.log`。
- tmux `nav`：`source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash && ros2 launch navagent/config/carter1_nav.launch.xml`，輸出 tee 到 `<io>/nav.log`。
- 沒有設 `ROS_DOMAIN_ID`、`RMW_IMPLEMENTATION`（用預設值）；`ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET`。
- 這兩條指令就是 `scripts/navagent_stack.sh <io> --camera 480x640 --contacts` 所做的事（乾淨環境 `env -i`）。

## 2. 模型

| 項目 | 內容 |
|---|---|
| 模型 | `Qwen/Qwen4-35B-A3B-FP8`，HF revision `96ea0a8503cae69ab63ba4710bce595e50d2998e` |
| 服務 | vLLM 容器 `qwen4-vllm`（127.0.0.1:8001），image `sha256:94aeafe6f68025715a69df5f052e121a1ff11880cb3921d65ed9f13504f4d32e`（`vllm/vllm-openai@sha256:61491ab1…`），vLLM `0.35.0rc1.dev807+gb94097132` |
| 啟動設定 | `experiments/serving/qwen4-vllm.sh`（bd7909b） |
| 狀態 | 第 23 輪後停止（2026-12-18 03:10Z，使用者要求），容器保留 |
| 取樣 | temperature 0.7、top_p 0.8、top_k 20、presence_penalty 1.5、max_tokens 512、thinking 關、JSON 輸出 |
| 4B | `Qwen/Qwen3.5-4B`，只在第 20 輪用過，已退役，容器已刪除 |

Agent：0.3.0；多輪 toolset m1n（prompt `3546c93d…`）；單次意圖 si 1.1.0（prompt `73fb2788…`）；find_ref committed；記憶 v2.1（oracle，729 物件）。

## 3. 題組檔與預測檔的 SHA-256

完整清單在 `experiments/FREEZE.sha256`（41 個檔，`sha256sum -c experiments/FREEZE.sha256` 可驗證）。

- 已查證：清單裡有另存 `.sha256` 登錄的檔，現在的值都和登錄的相符。`PREDICTIONS_E1_E2.md` 符合兩筆登錄中的第二筆，也就是第 7 輪的修正版。
- 沒有另存登錄的檔：DRAFT、勘誤檔、早期（v2.1–v2.2）預測、`tasks_m1/m3`、`tasks_nk`、vision_nav。這些以 git 歷史為準。

| 題組檔 | 版本 | SHA-256 |
|---|---|---|
| `tasks/tasks_bank12b_v25.json` | 1.0.0 | `a0d44421…` |
| `tasks/tasks_bank12_v25.json` | 1.0.0 | `562dde21…` |
| `tasks/tasks_bank_v25_test.json`（最終測試集 967） | 1.0.0 | `2d487956…` |
| `tasks/tasks_bank_v25_tune.json` | — | `714c8ab5…` |
| `tasks/tasks_ref_v25.json` | 1.0.0 | `706f2b3b…` |
| `tasks/tasks_rel_v24.json` | 1.0.2 | `a56b7212…` |
| `tasks/tasks_supp_v24.json` | 1.1.0 | `fab3e77e…` |
| `tasks/tasks_nk.json` | 0.3.0 | `8bb8b3c5…` |
| `nav2_agent/tasks_m1.json`、`tasks_m3.json` | — | `34a88a17…`、`2cae7c06…` |

| 預測檔（主要） | SHA-256 |
|---|---|
| `v2.3/PREDICTIONS_v23.md` | `b88017e2…` |
| `v2.4/PREDICTIONS_v24.md` | `f289d861…` |
| `v2.4/supp11/PREDICTIONS_v24_supp11.md` | `2a488d40…` |
| `v2.4/checkb/PREDICTIONS_checkb_4b.md` | `6b7f2e77…` |
| `v2.4/takeover/PREDICTIONS_pilot4b.md` | `24794c25…` |
| `v2.5/ref/PREDICTIONS_ref_v25.md` | `38521a21…` |
| `v2.5/PREDICTIONS_v25_si9.md`、`_real.md` | `833e187c…`、`47697e42…` |
| `v2.5/PREDICTIONS_v25_si4b.md` | `67609eac…` |
| `v2.5/PREDICTIONS_v25_final_test.md` | `166eb007…` |
| `v2.5/PREDICTIONS_v25_bank12.md`、`_bank12b.md` | `b8235067…`、`46ebb751…` |

## 4. 各輪回合數

只計正式回合（有 summary 的 `*_t0.jsonl`）。開發檢查另列；中斷、啟動失敗的不計。

| 輪（日期） | 內容 | 正式回合 | 開發檢查等 | 結果檔 |
|---|---|---|---|---|
| M1–M3、v2.1（12-12～13） | 早期開發與基線 | — | 208（全部） | `v2.1_stage*/REPORT.md` |
| v2.2（12-14） | S0/S1/S1g、L 1–8 | 240（90 + 90 + 60） | — | `v2.2/REPORT.md` |
| E1/E2（第 7 輪，v1.5） | 環境驗證 | 80（60 + 20） | — | `v2.3/env_v1.4` |
| E3（第 11 輪，v1.7） | | 45 | — | `v2.3/env_v1.7` |
| v2.3 正式（第 12 輪） | S0/S1/S1g 正式輪 | 324 | 6（中止） | `v2.3/RESULTS_V23.md` |
| 4B 試跑（第 15 輪） | | 54 | — | `v2.4/takeover` |
| v2.4 第 1–3 夜（第 16–17 輪） | 消融、補充集 | 870（360 + 288 + 222） | 72 | `v2.4/night` |
| 第 19 輪 | supp11、ref、si9、real | 378（18 + 36 + 216 + 108） | 16 | `v2.5/RESULTS_r19.md` |
| 第 20 輪 | bank12、checkb、si4b | 246（144 + 48 + 54） | 9 | `v2.5/RESULTS_r20.md` |
| 第 20 輪（離線） | 最終測試集 967 題 × 35B、4B、關鍵字規則 | 0（2 × 967 次模型呼叫） | — | `v2.5/RESULTS_final_test.md` |
| 第 21 輪 | bank12b | 144 | 4 | `v2.5/RESULTS_r21.md` |
| 第 22 輪 | 只有事後分析 | 0 | — | `v2.5/RESULTS_r22_posthoc.md` |
| 第 23 輪（離線） | 口語句子 19 句 × 中英 × 單次意圖／多輪第一輪／規則 | 0（684 次模型呼叫） | — | `v2.5/colloquial/RESULTS_colloquial.md` |
| **合計（v2.2 起）** | | **2381** | | |

證據總表：`experiments/v2.5/SUMMARY_P4.md`。已知限制：`experiments/CONDITIONS.md`「導航層已知限制」。

## 5. 狀態與還沒做的事

- **模擬器與 Nav2**：已停（2026-12-18 約 03:05Z，使用者核准）。停之前確認沒有實驗在跑，也沒有其他使用者或客戶端：ROS 節點只有自己的，sim IO 最後一次重置是 23:55Z，Codex app-server 沒有執行中的指令。做法是對 tmux `nav`、`sim` 送 Ctrl-C，等程序結束，再關掉這兩個 session。啟動設定見第 1 節。
- **鎖定檔與登入提示**：`~/navagent_experiment.lock`、`~/.navagent_experiment_notice`、`~/.bashrc` 的提示段都已清除（2026-12-18 查證）。`~/.codex/AGENTS.md` 保留。
- **35B 模型服務**：已停（2026-12-18 03:10Z，使用者要求）。停之前確認沒有執行中或等待中的請求，也沒有客戶端連線。用 `docker stop qwen4-vllm` 停止，容器保留沒有刪除；結束碼 137，表示 10 秒內沒有自己結束，由 docker 強制結束。重開時用 `experiments/serving/qwen4-vllm.sh`，或 `docker start qwen4-vllm`，需要使用者核准。

還沒做的事：
1. **口語句子離線測試**：第 23 輪已完成（2026-12-18 02:36–02:56Z，`experiments/v2.5/colloquial/RESULTS_colloquial.md`）。19 句 × 中英兩版 × 3 系統，684 次 35B 請求，沒有用模擬器。通用準備在 `experiments/v2.5/spoken/`。
   - 門的答案 id：依名稱規則取出的版本為主要結果（使用者 2026-12-18 決定），「只算 WC 門」並列。
2. **實車**：還沒開始。每一次移動或實驗前都要使用者明確同意（NTB-5）。
