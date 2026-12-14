# 提案：v2.3（2026-12-14，只提案，未實作）

依使用者 2026-12-14 第二輪指示第 4 項。本文件只列提案與選項；所有「決定」欄位都留給使用者。預測先不寫。

## a. 新工具組 m1n：m1 加 find 的 near 參數

**範圍**：m1 原有 6 個工具不變，只在 find 加 `near`。不加 verify、explore；記憶仍是 oracle v2.1（C1）。

**system prompt 差異**（相對 m1 `17c9d75d…`；只改 find 那一行，其他逐字不變）：

```
- find {"label": "<one of known_labels>"}: the nearest known objects of that class, with ids and distances.
+ find {"label": "<one of known_labels>", "near": "<optional object id or class>"}: the nearest known objects of that class, with ids and distances; with "near", only objects within <NEAR_M> m of that object or of any object of that class, closest to it first (for requests like "the plant next to the sofa").
```

規則 2「Choose the nearest matching object unless the user says otherwise」不改。要不要補一句「有 near 時選列表第一個」→ **待決定**（見下方「排序和顯示距離的衝突」）。

**結果格式差異**（相對 m1 格式 `9988b606…`）：

- 不帶 near：完全相同 `{"objects": [{"id", "label", "distance_m"}]}`。
- 帶 near：每個物件多一個欄位 `distance_from_<near>_m`；找不到時回 `{"objects": [], "note": "no known <label> within <NEAR_M> m of <near>"}`；`near` 不是 id 也不是類別時回 `{"error": "UNKNOWN_ID_OR_LABEL"}`。
- 和 m3 的差別：不含 `sightings`、`verified`。實作就是 `Agent._find` 現有的 near 分支對 m1n 打開（`agent.py:534`），不寫新邏輯。

**排序依據**（`agent.py:549-551`）：

- 候選 = 該類別所有物件中，到參照物（near 指定的物件，或該類別的所有物件）的距離 ≤ NEAR_M 者。
- 距離 = **中心到外框**：min(候選中心到參照外框, 參照中心到候選外框)。
- 依這個距離由小到大排，同距離依 id；取前 5 個。

**和 C4 固定參考點的關係**：

| 欄位 | 隨車子位置變？ | 說明 |
|---|---|---|
| 候選集合（≤ NEAR_M 者） | 不變 | 只看物件之間的距離 |
| 排序、前 5 名 | 不變 | 依到參照物的距離 |
| `distance_from_<near>_m` | 不變 | 同上 |
| `distance_m` | **變** | 依參考點：S0、S1-old 用當下位姿；S1-v2.2 用下指令時的位姿（C4） |
| 不帶 near 的 find | 變 | 同 v2.2 |

所以帶 near 時，S1-old 和 S1-v2.2 的列表**順序相同**，只有 `distance_m` 不同。v2.2 的改道機制 (a)（排序隨位置變）在 near 查詢下不存在；但 find-order 實驗顯示 LLM 會選**顯示距離最小**的物件，所以 `distance_m` 仍可能讓 S1-old 改選，影響變小但不是零。

**排序和顯示距離的衝突**（事前計算，`experiments/tasks/nk_v23_near.py`）：NEAR_M = 2.5（m3 現值）時，N1 列表第一個是 Sofa6（答案），但 `distance_m` 最小的是 Sofa5（離茶几 1.8 m，不在答案集合）。NEAR_M = 1.5 時兩種讀法一致。→ **待決定**：NEAR_M 用 2.5（沿用 m3）或 1.5（和答案門檻相同；缺點是工具門檻和評分門檻綁在一起）。

**版本號**：

- 工具組名稱 `m1n`（m1、m3 不動）；新的 system prompt SHA 與結果格式 SHA 寫進 CONDITIONS.md 與 manifest，同 v2.1 的作法。
- `AGENT_VERSION` 0.1.0 → 0.2.0（新增工具組）。
- 環境版本不變（除非 d 選 Nav2 設定方案）。

**Gate 1 要重跑的範圍**：

- system prompt 改了，所以 Gate 1 的 75 個第一輪 prompt **全部**要在 m1n 下重跑（prompt 檔 v1，新 SHA）。
- 另加：帶關係詞的開發集指令（M3 開發集裡有「旁邊／next to」的題目）要檢查 near 參數的格式正確率（near 是 id 或類別），這是新的契約面。
- N/K 正式題組照例排除在 Gate 1 之外。

## b. N/K 題組（v0.2）

**定義**（使用者 2026-12-14 決定）：

- 答案集合 = Y 類中，**看得到**（`experiments/visibility/visibility.json` visible = true）且和任一個看得到的 X 類物件**外框到外框** ≤ 1.5 m 的物件。
- **和開發集定義不同**：開發集 `relation` 評分用中心到外框（`run_m3.step_targets`），也不過濾可見性。論文中要註明。
- 評分：**明確答案 id**——`done` 的 id 必須在答案集合裡，且停車位置在成功半徑 1.0 m 內。實作方式同上輪 1c 提案（`run_m1.py:240`、`classify.py:105`、`run_seq_baseline.py:348` + 測試；沒有 `answers` 欄位的題目走原路徑）。
- 題目檔 `experiments/tasks/tasks_nk.json` v0.2.0，答案 id 直接寫在檔內，SHA-256 在正式執行前 commit。

**每題（v2.1 記憶，`nk_v21.json`、`nk_v23_near.json`）**：

| 題 | 指令 | 起點 | 答案集合 | S1 推測目標 | 類 | S0 在 m1n 下預期（NEAR_M 2.5：第一個／顯示最近） | （NEAR_M 1.5） |
|---|---|---|---|---|---|---|---|
| N1 | 去茶几旁邊的沙發 | c2 | Sofa6, Sofa7 | Sofa8 | N | Sofa6 ✓／Sofa5 ✗ | Sofa6 ✓ |
| N2 | Take me to the plant next to the coffee table. | c3 | Plant10 | Plant14 | N | Plant2_32 ✗／Plant02_16 ✗ | Plant2_32 ✗ |
| N3 | Take me to the sofa by the coffee table. | c3 | Sofa6, Sofa7 | Sofa11 | N | Sofa6 ✓／Sofa6 ✓ | Sofa6 ✓ |
| N4 | 去圍欄旁邊的盆栽 | c1 | Plant7_463, Plant8 | A_238 | N | Plant8 ✓／Plant8 ✓ | Plant8 ✓ |
| K1 | 去圍欄旁邊的盆栽 | c2 | Plant7_463, Plant8 | Plant7_463 | K | Plant8 ✓／Plant7_463 ✓ | 同左 |

（N4 的 S1 推測目標 Personenleitsystem_A_238 是圍欄本身（類別 barrier）：S1 開往 X 或 Y 中最近的物件，見 DRAFT.md。）

**N2 的問題**（需要決定）：

- near 列表第一名 Plant2_32 在另一張茶几旁（離車 24.7 m），**看不到**，所以不在答案集合。oracle 記憶不過濾可見性，LLM 選它就會判失敗。
- Plant10 只有在 NEAR_M 2.5 時才列出（中心到外框 1.5 m，外框到外框 0.94 m）——near 用的距離定義和答案定義不同。
- 選項：(i) 保留 N2，把這當成 oracle 記憶的限制；(ii) near 改用外框到外框（程式改動，m3 也受影響）；(iii) N2 換題。

## c. C2 重置

- 上限改用**模擬秒**：定位 4 s、costmap 2.5 s（停止 1 s 不變）。目前是牆鐘 3 s／2 s，sim rate 中位數 0.68，costmap 只有 155/240 通過（`diag/reset_wait_stats.json`）。
- 每個子條件到上限時記錄數值：AMCL stamp 與送出時間差、位置誤差、角度誤差、標準差、TF 位姿到起點的距離、costmap stamp 與清除時間差。
- 預估平均重置等待 4.84 s → 約 5.5 s（牆鐘）。
- 實作時一併加 log：每次重置記錄 sim rate（重置期間的模擬秒／牆鐘秒）。
- 屬條件改動（C2 v1.1）；只影響回合開始前，不影響回合內行為。

## d. 卡住的處理

**Probes** (2026-12-14, no LLM, Nav2 goals only, not part of any experiment; `diag/switch_probe.py`, `diag/mitigation_summary.py/.json`; raw data in the scratchpad, not pushed). 5 trials per option per scenario.

**Definitions:**
- **Arrived** = Nav2 SUCCEEDED, or the estimated (AMCL) pose within 0.4 m of the Sofa6 goal. Nav2 sometimes reports success with the estimate still 0.38 m from the goal (navfn's tolerance 0.5 moves the path end), so Nav2 success alone undercounts.
- **Time** = simulated seconds after the new goal was sent (for backup, including the stop and the reverse). Watch window 40 s.
- **Scenario A** was run twice:
  - A1: trigger = Nav2 reported success at Sofa9 and the robot was still;
  - A2: trigger = estimated pose within 0.15 m of the Sofa9 goal and still for 1 s (the agent's arrival does not need Nav2 success).
- **"Not triggered"** = within 60 s the robot never settled at Sofa9 (the trigger never fired).

| Option | Scenario | Triggered | Arrived | Median time (s) | Recovery count (per trial) |
|---|---|---|---|---|---|
| Current (base) | A1 | 5/5 | 4 | 19.1 | 20, 21, 11, 11, 17 |
| | A2 | 5/5 | 4 | 6.2 | 7, 8, 21, 5, 6 |
| | C | 5/5 | 2 | 22.2 | 21, 21, 6, 21, 1 |
| a. reverse 0.3 m first | A1 | 5/5 | 4 | 7.8 | 3, 0, 0, 21, 0 |
| | A2 | 4/5 | 3 | 7.7 | 4, 4, 1, 21 |
| | C | 5/5 | 4 | 8.9 | 3, 2, 21, 0, 4 |
| b. approach point 0.2 m farther out | A1 | **0/5** | — | — | — |
| | A2 | 2/5 | 2 | 13.2 | 7, 0 |
| | C | 5/5 | 3 | 6.1 | 4, 4, 25, 1, 23 |
| c. global footprint_padding 0.25 → 0.03 | A1 | **1/5** | 0 | — | 21 |
| | A2 | 2/5 | 1 | 24.4 | 20, 5 |
| | C | 5/5 | 3 | 8.2 | 21, 0, 0, 2, 21 |

The first round (3 trials each of A and C under the current setup, `REVIEW_20261214.md` §2), using the same arrival definition: A 1/3, C 2/3.

**Observations:**
- **a. reverse first:**
  - The BackUp action completed in 10/14 trials, and **all 10 arrived**. Recoveries were mostly 0–4, and the median time dropped from ~20 s to ~8 s.
  - The 4 failures were all **BackUp aborted** (status 6; one at 0.08 s, likely the behavior server's collision check). Only 1 of those 4 arrived.
  - So the reverse works when it completes; when it is blocked, the outcome is the same as today.
- **b. offset 0.2 m:**
  - Scenario C improved slightly (3/5).
  - But in scenario A, the **Sofa9 approach itself became unstable**: Nav2 success never came within 60 s 5/5 times, and by the A2 trigger only 2/5 settled (the robot kept turning in place near the goal).
- **c. padding 0.03:**
  - Same as b: the Sofa9 approach became unstable in A (1/5, 2/5).
  - C gave 3/5 with recovery counts in two extremes.
  - The padding trials were one block at the end of the run (offset was interleaved with base), so a time-of-run effect cannot be ruled out.
  - The live parameter was restored to 0.25 after the probes (checked).
- **Sample size:** 5 per cell; the differences are only a direction, not a statistical conclusion.

**Effect on single-goal episodes:**

| Option | Stopping position | done distance / success radius | Other |
|---|---|---|---|
| a. reverse | **Unchanged** — triggers only when a new goal is sent from a high-cost position (suggested rule: the robot's own cell in the global costmap is ≥ 99 inscribed); a single goal from a free start never triggers | Unchanged | Two-step tasks and retargets add ~3.4 s of simulated time; the backend does the reverse, not the LLM |
| b. offset | **Changed**: every stop is ~0.2 m farther | Successes in the 3 v2.2 rounds stopped at true distance median 0.66 m; 46/189 were > 0.8 m — adding 0.2 m would push them to the edge of or past the 1.0 m success radius. Also contradicts the user's 2026-12-12 decision (STANDOFF max 0.5 m) | Single-goal approach became unstable in A |
| c. padding | **Changed**: all global paths can pass closer to obstacles | Indirect | Changes the Nav2 configuration, so the environment version is bumped (v1.4); single-goal approach became unstable in A |

**Recommendation**: a (reverse), because it is the only option that leaves single-goal behavior unchanged.
- Implementation would be in the backend: when a new goal is sent, check the robot's own cell in the global costmap; if it is ≥ 99, BackUp 0.3 m first, and if BackUp is aborted, send the goal anyway.
- Every BackUp and its outcome is logged. Agent version bump.
- The BackUp-aborted case (4/14) is not solved. A second fallback could be considered (e.g. reversing at a different angle), but that has not been probed.

**Options for you**: (1) adopt a; (2) adopt nothing and report this as a known limitation (the C4 fixed reference already removes the trigger in sofa-behind); (3) probe more first (e.g. 10 more trials of a, or a + a fallback).

## e. 條件改動總表

和 v2.2 正式輪相比：

| # | 改動 | 套用對象 | 依據 | 狀態 |
|---|---|---|---|---|
| D1 | 工具組 m1 → m1n（find 加 near） | 全部組別（待決定，見下） | 本文件 a | 待決定 |
| D2 | N/K 題組 v0.2：外框到外框 1.5 m、只取看得到的、明確答案 id 評分 | 只有 N/K 題 | 本文件 b | 待決定 |
| D3 | C2 上限改模擬秒，記錄子條件 | 全部 | 本文件 c | 待決定 |
| D4 | 卡住處理（建議 a：從高 cost 位置送新目標前先後退 0.3 m） | 全部組別（只在高 cost 位置觸發） | 本文件 d | 待決定 |
| D5 | log 擴充：Nav2 feedback 摘要、STUCK 時 costmap 快照、里程計對真值 | 全部（只加記錄） | log-ext 分支 | 待核准併入 |
| D6 | 四個 L 同一輪 | — | 本文件 f | 待決定 |

C1（v2.1 記憶）、C3（到達輪詢）、C4（find 參考點）沿用 v2.2。

**哪些 v2.2 結果仍可直接比較**：

- D5 不改行為，不影響比較。
- D3 只改起點狀態；單獨存在時，原 4 題仍可和 v2.2 比較（附註）。
- D1 改了所有組別的 system prompt：**原 4 題的成功數、阻擋等待都不能直接和 v2.2 比較**，只能在 v2.3 輪內比較。若 D1 只套在 N/K 題（原 4 題仍用 m1），原 4 題可和 v2.2 比較，但同一輪內有兩種 prompt。→ **待決定**。
- D4 選 a：單一目標回合不受影響；但 sofa-behind 的 S1-old 改道與兩步驟題會受影響，這些格子不能直接和 v2.2 比。選 b 或 c：所有題目都不能直接比較。
- 跨輪比較（L = 1、2 對 L = 4、8）在 v2.3 輪內第一次成為同輪比較；v2.2 的分輪數字保留作參考。

## f. 實驗設計草案（預測先不寫）

- **組別**：S0、S1-old、S1-v2.2、S1g-v2.2（4 組）。
- **L**：1、2、4、8 s（同一輪）。
- **題目**：原 4 題（sofa-behind、reception-from-c2、sofa-from-c2、sofa-from-c3）+ N/K 5 題 = 9 題。info-desk 不列入（LOCALIZATION 已知限制）。
- **次數**：每格 3 次。
- **回合數**：4 組 × 4 L × 9 題 × 3 次 = **432 回合**。
- **時間估計**：v2.2 三輪實測（檔案時間）L = 1、2 約 45 s／回合，L = 4、8 約 60 s／回合 → 216 × 45 + 216 × 60 ≈ 22,700 s ≈ **6.3 小時**，加健康檢查與開發檢查約 7 小時。
- **縮小選項**：N/K 每格 2 次 → 4 × 4 × (4×3 + 5×2) = 352 回合，約 5.2 小時；或拆成兩晚（同條件、不同日期，要標明）。
- **順序**：L 與組別交錯（拉丁方），避免時段效應與 L 混在一起；細節待設計核准後再寫。
- **開發檢查**（不計入）：每組 1 回合，確認 m1n near 的 log、新評分欄位、C2 子條件記錄、D4 方案的行為。
- **預測**：設計核准後、執行前 commit（SHA）。
