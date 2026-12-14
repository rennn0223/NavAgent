# Proposal: v2.3 (2026-12-14; updated with the round 3 decisions on the same day)

Written at the user's request (2026-12-14, round 2, item 4).

**Round 3 decisions (user, 2026-12-14)**:
- log-ext merged.
- Stuck handling: option a, strengthened first (§d).
- m1n for every task, NEAR_M kept at 2.5 m.
- N2 kept and reported separately (MEMORY).
- C2 caps in simulated seconds: approved.
- Answer-id scoring: approved.
- Formal design: 3 groups × 4 L × 10 tasks × 3 repeats = 360 episodes (§f).

**Implementation**: branch `v2.3-prep`, every item opt-in; default runs are unchanged (`tests/test_v23.py`).

**Not decided yet**:
- the near output format (F1/F2/F3; waiting on the near-choice experiment, `experiments/near_choice/`);
- the Gate 1 m1n rerun (after the format is fixed);
- the predictions.

## Round 4 decisions (user, 2026-12-14)

1. near format **F2** (with near, no distance_m). Implemented in `agent.py` (m1n only); `RESULT_FORMAT["m1n"]` changed.
2. Unstick stays option a + fallback, and SC is not rerun. Episode logs record every goal's unstick record: triggered, completed, n_backups, speed and cost at the request.
3. N/K start yaw confirmed (c1 180°, c2 0°, c3 180°).
4. Version 0.2.0 is shared by m1n and m3. The manifest records `toolset_name` and `prompt_sha256` separately.
5. §f design approved. **The formal run is on hold** until item A (`experiments/v2.3/SENSING_A_20261214.md`) is decided.
6. Minimum clearance and **bounding-box overlap episodes** («外框重疊») are formal v2.3 safety measures. The prediction is as proposed in §g.
7. Contact sensor: code prepared (`navagent_sim.py --contacts`, `run_m1.py --contacts`, `experiments/nav2_agent/contacts.py`), not enabled. The single simulator restart, combined with the outcome of A, awaits approval.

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

**排序和顯示距離的衝突**（事前計算，`experiments/tasks/nk_v23_near.py`）：NEAR_M = 2.5（m3 現值）時，N1 列表第一個是 Sofa6（答案），但 `distance_m` 最小的是 Sofa5（離茶几 1.8 m，不在答案集合）。NEAR_M = 1.5 時兩種讀法一致。→ **使用者決定（2026-12-14 第三輪）：NEAR_M 維持 2.5 m。** 輸出格式（F1／F2／F3）待 near 選擇實驗結果後決定。

**版本號**：

- 工具組名稱 `m1n`（m1、m3 不動）；新的 system prompt SHA 與結果格式 SHA 寫進 CONDITIONS.md 與 manifest，同 v2.1 的作法。
- m1n 的版本 0.2.0（`agent.TOOLSET_VERSION`）。注意：m3 也標 0.2.0；版本號是「工具組內」的版本，manifest 同時記錄 toolset，所以 (m1n, 0.2.0) 和 (m3, 0.2.0) 不會混淆。m1 仍是 0.1.0，prompt 與格式 SHA 不變（測試檢查）。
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
- 題目檔 `experiments/tasks/tasks_nk.json` v0.2.0（已建立，SHA-256 `41d82352…`；正式執行前若再改，版本號與 SHA 一起更新）。
- 起點朝向：草稿沒有寫，暫用 tasks_m1 的慣例（c1 180°、c2 0°、c3 180°）。**待使用者確認**。

**每題（v2.1 記憶，`nk_v21.json`、`nk_v23_near.json`）**：

| 題 | 指令 | 起點 | 答案集合 | S1 推測目標 | 類 | S0 在 m1n 下預期（NEAR_M 2.5：第一個／顯示最近） | （NEAR_M 1.5） |
|---|---|---|---|---|---|---|---|
| N1 | 去茶几旁邊的沙發 | c2 | Sofa6, Sofa7 | Sofa8 | N | Sofa6 ✓／Sofa5 ✗ | Sofa6 ✓ |
| N2 | Take me to the plant next to the coffee table. | c3 | Plant10 | Plant14 | N | Plant2_32 ✗／Plant02_16 ✗ | Plant2_32 ✗ |
| N3 | Take me to the sofa by the coffee table. | c3 | Sofa6, Sofa7 | Sofa11 | N | Sofa6 ✓／Sofa6 ✓ | Sofa6 ✓ |
| N4 | 去圍欄旁邊的盆栽 | c1 | Plant7_463, Plant8 | A_238 | N | Plant8 ✓／Plant8 ✓ | Plant8 ✓ |
| K1 | 去圍欄旁邊的盆栽 | c2 | Plant7_463, Plant8 | Plant7_463 | K | Plant8 ✓／Plant7_463 ✓ | 同左 |

（N4 的 S1 推測目標 Personenleitsystem_A_238 是圍欄本身（類別 barrier）：S1 開往 X 或 Y 中最近的物件，見 DRAFT.md。）

**N2 的問題**（使用者決定 2026-12-14 第三輪：保留，事前宣告分開報告，歸 MEMORY：oracle 記憶含看不到的物件。`tasks_nk.json` 的 `report_separately`）：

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

## d2. Round 3: option a with fallback, implemented and probed

**Probe**: `experiments/v2.3/diag/unstick_probe.py`, summary in `unstick_summary.py/.json`. No LLM, Nav2 goals only, not part of any experiment. No Nav2 parameter was changed.
- Goes through the real backend (`RosNav.navigate`, with `nav.unstick` on or off).
- The current behaviour and option a alternate trial by trial; the order flips each repetition.
- 10 trials per scenario per arm, 60 in total. Raw data is in the scratchpad and not pushed.

**Arrived** = Nav2 SUCCEEDED, or the estimated pose within 0.4 m of the goal. **Time** = simulated seconds after the new goal was sent (for a, including the reverse); watch window 40 s.

| Scenario | Arm | Arrived | Median time | Median recovery | Nav2 failure codes | BackUp |
|---|---|---|---|---|---|---|
| SA: stopped at Sofa9 → Sofa6 | current | 5/10 | 6.0 s | 16.5 | 208 ×5 | — |
| | a | **9/10** | 8.1 s | 3.5 | 208 ×1 | triggered 10, completed 10 |
| SC: moving, 0.3 m from Sofa9 → Sofa6 | current | 4/10 | 23.1 s | 7 | 208 ×3 | — |
| | a | **8/10** | 9.5 s | 3 | 208 ×1, other ×1 | triggered 9; completed 8; 1 aborted (0.3 m and the 0.15 m fallback both 714) |
| BA: stopped at barrier A_238 → Plant8 | current | 10/10 | 9.4 s | 1 | — | — |
| | a | 10/10 | 12.8 s | 1 | — | triggered 9, completed 9 |

**Why BackUp was aborted** (the 4 cases last round and the 1 this round):
- The behavior server reported **COLLISION_AHEAD (714)** ("Collision Ahead - Exiting DriveOnHeading" in the Nav2 log).
- This round's case: the local costmap already had **a lethal cell inside the robot's current footprint** (padding 0.03 m), from the sofa beside it. The collision check fails on the first pose, so the robot moved 0.0 m. The 0.15 m fallback fails the same way: **a shorter distance cannot help in this case**.
- In the 27 completed BackUps, the current footprint held no lethal cell.
- Last round's 4 aborts:
  - 2 came within 0.08 s, consistent with the mechanism above;
  - 2 came after 1.7–2.4 s. Last round's probe did not cancel the old Nav2 goal first, so the controller was still commanding the robot during the BackUp. The implementation now cancels it first, and no such abort happened this round.

**Remaining failures with a** (3 out of 30):
1. SA: BackUp completed and planning still returned 208 (1). Reversing 0.3 m was not enough to get out of the high-cost area.
2. SC: the trigger did not fire (the footprint held no lethal cell; base_link cost 93) and planning returned 208 (1). In the current arm, the same situation (footprint lethal = 0, cost 94–95) also failed 2 times.
3. SC: both BackUps aborted (1).

**Effect on single-goal episodes**:
- At the three starts, the padded footprint holds 0 lethal cells, so it never triggers.
- BA (a normal two-step departure): arrival unchanged (10/10), but each departure takes about 3.4 s longer.
- Arrival position, done distance and success radius are unchanged (a only acts before a goal is sent).

**Options for you** (not implemented):
- (i) Use it as is: a + the 0.15 m fallback. The fallback never helped in this round's data, but it does no harm either.
- (ii) Add a second trigger condition: also fire when the base_link cost is ≥ 93. This was derived from these probe data, so it is tuning on the probes and would need fresh validation.
- (iii) Change the fallback to something that does not depend on the behavior server's collision check, e.g. a short backend-driven reverse at low speed through `cmd_vel_nav`, still passing through the collision monitor. That bypasses the behavior server's safety check and needs separate evaluation; not recommended without your approval.

**Recommendation**: (i), and declare in the predictions that failures with a should be attributed through the `unstick` log.

### d2.1 Second probe run (2026-12-14, item 6; true pose with yaw logged at 10 Hz)

Same script and scenarios, 10 trials each, interleaved. The only change: true x, y, yaw are logged. Summary in `diag/unstick_summary_run2.json`.

| Scenario | current, run 1 → run 2 | a, run 1 → run 2 | Pooled (20 each) | Fisher one-sided p |
|---|---|---|---|---|
| SA | 5 → 3 | 9 → 10 | 8 vs 19 | 0.0002 |
| SC | 4 → 2 | 8 → **3** | 6 vs 11 | 0.10 |
| BA | 10 → 10 | 10 → 10 | 20 vs 20 | — |

- **SA**: the benefit of option a replicates.
- **SC** (robot still moving at the switch): it does not. Run 1's 8/10 for a was not reproduced; run 1 vs run 2 for a gives p = 0.035.
- In SC run 2, all 10 BackUps completed (0.3 m), yet 7 trials still ended in 208 / 104.
- In SC the true footprint already overlaps the Sofa9 / Sofa5 bounding box at or after the switch (see §g), so a 0.3 m reverse is not enough to leave the zone.
- **Clearance during BackUp (true yaw)**: 25 BackUps; minimum 0.039 m, median 0.10–0.25 m by scenario; none ≤ 0. Reversing did not bring the body closer to objects than it already was.
- Sensor note: `/carter1/front_2d_lidar/scan` and `/carter1/back_2d_lidar/scan` publish nothing in this simulation. Only `/carter1/scan` (the 3D lidar, front 180°) reaches the costmaps. Behind the robot, BackUp's collision check therefore sees only the static map and earlier observations.

## e. Condition changes (against the v2.2 formal round; round 3 decisions applied)

| # | Change | Applies to | Basis | Status |
|---|---|---|---|---|
| D1 | Toolset m1 → **m1n** (find gets near; NEAR_M 2.5 m; agent version 0.2.0) | Every group, every task | §a; user 2026-12-14 round 3 | Implemented; **output format (F1/F2/F3) undecided** |
| D2 | **N/K tasks** v0.2.0 (box-to-box 1.5 m, visible objects only) + **answer-id scoring**; N2 reported separately (MEMORY) | N/K tasks only (original tasks keep the class rule) | §b | Implemented; start yaw to be confirmed |
| D3 | C2 reset: **caps in simulated seconds** (localise 4 s, costmap 2.5 s), sub-condition values and sim rate recorded (`--reset-mode converge-sim`) | All | §c | Implemented |
| D4 | **unstick**: before sending a new goal, if the padded footprint covers a lethal cell of the global costmap, back up 0.3 m; if that does not complete, back up 0.15 m once; then send the goal (`--unstick`) | All groups (only fires when sending a goal from next to an obstacle) | §d | Implemented; probe results in §d2 |
| D5 | Log extension (Nav2 feedback summary, costmap snapshots on STUCK, odometry vs truth) and the manifest Nav2 parameter fingerprint | All (logging only) | log-ext; item 1 of round 3 | Merged / implemented |
| D6 | **All four L in one round** (1, 2, 4, 8 s); groups S0, S1-v2.2, S1g-v2.2 (**S1-old dropped**) | — | §f | Design to be approved |
| D7 | **info-desk** back in the task set, declared in advance to be reported separately (LOCALIZATION) | — | §f | Design to be approved |

C1 (v2.1 memory), C3 (arrival polling) and C4 (find reference point = position at the instruction; S1 groups) carry over from v2.2.

**Which v2.2 results can still be compared directly:**
- D1 changes the system prompt of every group, so **no v2.2 success count or blocking figure can be compared directly** with v2.3; comparisons are within the v2.3 round only. v2.2 numbers (including L = 1, 2 from block 3 and S1g from block 4) are kept as background.
- D3 changes only the start state, and D5 only adds logs; neither affects comparability.
- D4 does not fire in single-goal episodes from a free start (lethal cells in the padded footprint = 0 at all three starts, checked live 2026-12-14). It does change retargets near objects and any new goal sent after arriving next to an object (N/K tasks, retries).
- **Within the round**, the L = 1, 2 vs L = 4, 8 comparison becomes a same-round comparison for the first time, which addresses the round-labelling note on the thesis figure.

## f. Formal-round design (draft; predictions written after the format is decided)

**Groups and flags** (shared by every run: `--memory-version v2.1 --reset-mode converge-sim --arrival-poll --toolset m1n --unstick --trials 1 --target-latency L`):

| Group | Flags |
|---|---|
| S0 | `--strategy S0` |
| S1-v2.2 | `--strategy S1 --find-ref instruction` |
| S1g-v2.2 | `--strategy S1g --find-ref instruction` |

**Tasks**: 10 per cell. Two runner calls per cell (the two task files have different scoring rules and versions):
- `tasks_m1.json --only sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk` (5 tasks, class rule; info-desk reported separately as LOCALIZATION);
- `experiments/tasks/tasks_nk.json` (5 tasks, answer-id rule; N2 reported separately as MEMORY).

**Size**: 3 groups × 4 L × 3 repeats = 36 cells × 10 tasks = **360 episodes**, 72 runner calls.

**Order (Latin square)**:
- **L order** by repeat (rows of a 4 × 4 Williams square; repeats 1–3 use the first three rows, so every L is in a different position each repeat and immediate predecessors are balanced as far as possible):
  - rep1: L = 1, 2, 8, 4
  - rep2: L = 2, 4, 1, 8
  - rep3: L = 4, 8, 2, 1
- **Group order** within each (rep, L): rotated by k = (rep − 1 + position of L in that repeat) mod 3, starting from group k in the list (S0, S1-v2.2, S1g-v2.2). Every group thus takes each position about equally often across the 12 (rep, L) combinations.
- **Within a cell**: the m1 file first, then N/K, tasks in file order.

**Output directories** (one per (group, L, rep), two subdirectories per task file):

```
experiments/nav2_agent/runs/v23/rep{r}_L{L}_{group}/m1/<run_id>/   # 5 tasks
experiments/nav2_agent/runs/v23/rep{r}_L{L}_{group}/nk/<run_id>/   # 5 tasks
```

e.g. `runs/v23/rep2_L4_S1g-v2.2/nk/`. Each run_id directory holds the manifest (including `nav2_params_running` and `unstick`), the running-parameter export, per-episode jsonl and resources.jsonl. Raw logs are not committed to git.

**Run order (36 cells):**

| Order | rep | L | Group order |
|---|---|---|---|
| 1–3 | 1 | 1 | S0, S1-v2.2, S1g-v2.2 |
| 4–6 | 1 | 2 | S1-v2.2, S1g-v2.2, S0 |
| 7–9 | 1 | 8 | S1g-v2.2, S0, S1-v2.2 |
| 10–12 | 1 | 4 | S0, S1-v2.2, S1g-v2.2 |
| 13–15 | 2 | 2 | S1-v2.2, S1g-v2.2, S0 |
| 16–18 | 2 | 4 | S1g-v2.2, S0, S1-v2.2 |
| 19–21 | 2 | 1 | S0, S1-v2.2, S1g-v2.2 |
| 22–24 | 2 | 8 | S1-v2.2, S1g-v2.2, S0 |
| 25–27 | 3 | 4 | S1g-v2.2, S0, S1-v2.2 |
| 28–30 | 3 | 8 | S0, S1-v2.2, S1g-v2.2 |
| 31–33 | 3 | 2 | S1-v2.2, S1g-v2.2, S0 |
| 34–36 | 3 | 1 | S1g-v2.2, S0, S1-v2.2 |

**Time estimate** (based on the three v2.2 rounds as measured from file times):
- Wall time per episode, including the reset: about 45 s at L = 1, 2 and about 60 s at L = 4, 8.
- converge-sim resets add about 0.7 s; unstick adds about 4–8 s when it fires (mostly on N/K tasks and retargets).
- Episodes: 180 × 46 s + 180 × 62 s ≈ 19,400 s ≈ 5.4 h.
- Startup per runner call (Nav2 parameter export ~10 s, health check, resource monitor), about 45 s × 72 calls ≈ 0.9 h.
- **About 6.3 h in total; plan for 7 h.** N/K tasks may need more turns than the original tasks (relation queries), which is the main uncertainty.
- If one night is not enough, it can be split by repeat (rep1–2, rep3) over two nights, marked in the manifest and the report.

**Before the formal run** (not counted):
1. Settle the near format (F1/F2/F3) and rerun Gate 1 under m1n.
2. Development check (outputs to the scratchpad): one N/K task and one original task per group, confirming:
   - m1n near shows up in the log;
   - answer-id scoring fields (`scoring`, `chosen_in_answers`);
   - C2 sub-condition records (`localise_last`, `sim_rate`);
   - `unstick` events;
   - `nav2_params_running` in the manifest.
3. Commit the predictions (SHA) and write `run_v23.sh` plus a v2.3 `check_run` (flag check, dirty tree, served-model check).

**Predictions**: written after the near format is decided, and committed before the run.

## g. Safety measures: minimum clearance and contact episodes (proposal, round 3 item 6)

**事後分析**, using simulator truth for evaluation only. The agent never reads it (NTB-6).

- Tools: `experiments/v2.3/diag/clearance.py`, `clearance_v22.py`, `clearance_probe.py`.
- Results: `clearance_v22.json` and `clearance_probe.json`.

### Definition

- **Body**: the Nav2 footprint `[-0.607, 0.14] × [-0.25, 0.25]` in base_link, without padding, placed at the true pose.
- **Objects**: objects.json boxes that are on the robot's floor (floor rule v2.1) and start below 0.8 m. That is 708 objects.
  - The boxes are world-axis-aligned 2D bounds, so rotated objects are over-sized.
- **Clearance**: the exact distance between the rectangle and each box. When they overlap, it is minus the penetration depth.
- **"≤ 0" means the footprint overlaps an object's bounding box.** It is not proof of physical contact: the footprint and boxes are approximations at the scale of a few cm.

### Yaw in the v2.2 data

The v2.2 samples hold the true x, y only. Yaw comes from the direction of motion; at each stop it is swept from the heading before the stop to the heading after it. Limitations:

- The method assumes forward motion and the shorter turn.
- Reversing during BackUp is not seen.
- Its error is measured on the probe trials, which record the true yaw (see below).

### Results (post-hoc analysis)

**Method check on the probe** (60 trials with true yaw), comparing the estimated minimum clearance with the true-yaw value:
- Swept-yaw estimate: median −0.041 m, range −0.37 to +0.08; 29/60 differ by more than 0.05 m.
- Heading-only estimate: median +0.014 m, range −0.32 to +0.22; 19/60 differ by more than 0.05 m.
- **So the v2.2 numbers below are reliable only to about ±5 cm, and "≤ 0" / "< 0.05" counts on v2.2 are not trustworthy.** v2.2 cannot be scored for contact without true yaw.

**v2.2, 240 episodes** (swept estimate; info-desk excluded from the group rows; `clearance_v22.json`):

| Group | n | Median min clearance | ≤ 0 | < 0.05 |
|---|---|---|---|---|
| S0 | 48 | 0.200 | 1 | 2 |
| S1-old | 48 | 0.206 | 4 | 4 |
| S1-v2.2 | 72 | 0.225 | 0 | 4 |
| S1g-v2.2 | 24 | 0.198 | 0 | 2 |

- Nearly all low values are at Sofa9 in sofa-behind.
  - Three of S1-old's four ≤ 0 episodes are STUCK episodes. With heading-only yaw they are +0.09 to +0.13 m, so the swept estimate is likely too low there.
- One S1-v2.2 info-desk episode is at −0.028 m (information desk).
- Per-task medians: reception and sofa-from-c2 about 0.33–0.40 m; sofa-behind and sofa-from-c3 about 0.08–0.09 m. These are close to Nav2's local footprint padding of 0.03 m plus the inflation behaviour; the robot is in tight spaces by design of those tasks.
- No group difference is visible at this resolution.

**Probe, true yaw, after the switch:**

| Scenario | ≤ 0, current | ≤ 0, a | Objects |
|---|---|---|---|
| SA | 4/10 | 0/10 | Sofa9 |
| SC | 10/10 | 5/10 | Sofa9 / Sofa5 |
| BA | 2/10 | 0/10 | ReceptionTableCornerOutside5 |

- Penetrations of up to 0.13 m.
- **Caveat**: these are overlaps with axis-aligned bounding boxes. ReceptionTableCornerOutside is an L-shaped corner piece, whose box contains empty floor; a sofa's box includes armrests. The Nav2 footprint is also larger than the chassis at the rear. So these are upper bounds on contact, not observed contacts.

### Which objects the local costmap may not see

- **Sensor coverage**:
  - only the 3D lidar's laser scan reaches the costmap (`pointcloud_to_laserscan`, lidar at z = 0.526 m, slice −0.4 to +1.5 m relative to the lidar, i.e. about 0.13–2.0 m above the floor, front ±90°);
  - obstacle height filter 0–2 m;
  - the 2D lidars (z = 0.418 m) are silent.
- **Below the scan slice** (top < 0.13 m): 3 boxes (SM_Box32/33 at 0.117 m, SM_BoxPortableCapC2_467 at 0.047 m). They are invisible to the costmap and are in the static map only if mapped.
- **Behind the robot**: there is no live sensing, which matters for reversing (BackUp) and turning on the spot.
- **Glass**: 59 glass walls and 8 glass doors on this floor.
  - Whether the simulated RTX lidar returns on glass was not tested.
  - 48 of 59 glass walls are in the static map (≥ 20% of their box cells occupied; a heuristic), so the global and local costmaps (which both have a static layer) know them regardless.
- **Not in the static map, so seen only by the lidar** (same heuristic): most plants (12/14), both information desks, desks 7/8, tables 36/61, reception desk parts 13/23, barriers 7/13.
  - For tables and desks the lidar sees legs and the top edge, not an overhanging top below 0.13 m. None of these was below the slice.

### Contact events from the simulator (proposal only)

- Isaac Sim 5.1 has `isaacsim.sensors.experimental.physics` (Contact sensor). It requires `PhysxContactReportAPI` on the robot's rigid bodies.
- It could be added in `scripts/navagent_sim.py` at start-up: write contact events (other prim, impulse, sim time) to the io directory, and have the runner copy them into the episode log.
- This needs a simulator restart and a change to the simulator script. Not done; it needs the user's approval.
- Until then, clearance from truth is the measure.

### Proposed formal measures for v2.3

- **Per episode:** minimum footprint clearance (true pose, true yaw, logged at ≥ 10 Hz).
- **Per group:**
  - the number of episodes with clearance ≤ 0 ("bounding-box overlap episodes", 外框重疊; round 4 decision 6);
  - the number of episodes below 0.05 m;
  - the median minimum clearance.
- Report by group × task, with info-desk and N2 separate as already declared.
- **Prediction to pre-register:**
  - S1-v2.2 and S1g-v2.2 have no more contact episodes than S0, with an exact test, one-sided at α = 0.05 for "worse";
  - median minimum clearance does not differ by more than 0.05 m.
- **Requirement:** the runner logs true yaw in the samples (v2.2 has x, y only). This is a log-only change and does not alter behaviour. **Done on v2.3-prep** (`run_m1.py` Sampler `yaw`; test in `tests/test_clearance.py`).
- **Recommendation:** because bounding boxes over-size non-convex objects, the contact count should come from the simulator's contact sensor (above). Box clearance would then be a secondary measure. Without the contact sensor, "≤ 0" should be named "bounding-box overlap" in the thesis, not "contact".
