# v2.2 正式結果（2026-12-14）

## 執行紀錄

- **預測**：`experiments/v2.1_stage4/PREDICTIONS_v2.2.md`，SHA-256 `0b222b87…4390`（af97c20，只改了執行順序；原版 912abee7… 在 c2b6a22）。
- **掃描**：`run_v22.sh`，從 commit 6c303aa 執行。
  - 2026-12-13 17:05Z–18:33Z，18 個 run × 5 回合 = 90 回合，順序依重複次數輪換。
  - 第一次啟動時，因 `set -u` 和 ROS setup 檔衝突，在第一回合前就停了；修正後重新啟動。
  - 沒有觸發停機，每個 run 的基礎設施檢查都通過。
- **沒有被跳過的回合**（沒有 summary 的回合：0）。合併後每格都是 3 回合。
- **環境**：
  - 模型：Qwen4-35B-A3B-FP8，vLLM image `sha256:94aeafe6…`（重啟 0 次），沒有啟停模型服務。
  - Isaac Sim 6.2.0-rc.14（PID 176446）。
- **分析資料**：`results/analyze_v22.json`、`results/arrival_lag.json`。成功數、謊報、阻擋等待、重置統計由 `analyze_s0_s1.py` 與 `classify.py` 計算，結果列在本文。

## 主要假設（決策層級：第一次 go_to ≠ 下指令位姿的預期選擇）

| 組 | 偏離（主要 4 題，兩個 L 合計 24 回合） | 預測 | 判定 |
|---|---|---|---|
| S1-old | **6**（sofa-behind L = 4 s 3/3、sofa-from-c2 L = 8 s 3/3） | ≥ 4 | 命中 |
| S1-v2.2 | **0** | = 0（操作檢核） | 命中 |
| S0 | 0 | ≤ 1 | 命中 |

含並列的敏感度版本：偏離與改道分類的數字完全相同。

## 各格（主要 4 題，每格 12 回合；逐題見下方）

| L | 組 | 阻擋等待中位數（正式） | 預測 | 偏離 | 改道 (a) / (b) | 成功 | 謊報 |
|---|---|---|---|---|---|---|---|
| 4 | S0 | 0.297 | 0.28 ± 0.06 ✔ | 0 ✔ | – | 12/12 ✔ | 0 ✔ |
| 4 | S1-old | 0.031 | 0.03 ± 0.06 ✔ | 3 ✔ | 3 / 0 ✔ | **9/12 ✘**（預測 ≥ 10） | 0 ✔ |
| 4 | S1-v2.2 | 0.023 | 0.03 ± 0.06 ✔ | 0 ✔ | 0 / 0 ✔ | 12/12 ✔ | 0 ✔ |
| 8 | S0 | 0.398 | 0.39 ± 0.06 ✔ | 0 ✔ | – | 12/12 ✔ | 0 ✔ |
| 8 | S1-old | 0.089 | 0.14 ± 0.06 ✔ | 3 ✔ | 3 / 0 ✔ | 12/12 ✔ | 0 ✔ |
| 8 | S1-v2.2 | 0.135 | 0.14 ± 0.06 ✔ | 0 ✔ | 0 / 0 ✔ | 12/12 ✔ | 0 ✔ |

**唯一未命中**：L = 4 s 的 S1-old 成功 9/12。

- 失敗的 3 次都是 sofa-behind：改道到 Sofa6 之後 STUCK（NAVIGATION）。這和 L1 L = 4 s 卡住的那次是同一個機制。
- 同一題 S1-v2.2 3/3 成功，沒有改道。

**逐題 × L**（成功、阻擋中位數；每題 3 回合）：

| 題目 | L | S0 | S1-old | S1-v2.2 |
|---|---|---|---|---|
| sofa-behind | 4 | 3/3, 0.312 | 0/3（STUCK ×3，改道 ×3）, 0.125 | 3/3, 0.011 |
| sofa-behind | 8 | 3/3, 0.408 | 3/3, 0.029 | 3/3, 0.005 |
| reception-from-c2 | 4 | 3/3, 0.294 | 3/3, 0.014 | 3/3, 0.059 |
| reception-from-c2 | 8 | 3/3, 0.400 | 3/3, 0.139 | 3/3, 0.143 |
| sofa-from-c2 | 4 | 3/3, 0.310 | 3/3, 0.005 | 3/3, 0.003 |
| sofa-from-c2 | 8 | 3/3, 0.326 | 3/3（改道 ×3）, 0.009 | 3/3, 0.137 |
| sofa-from-c3 | 4 | 3/3, 0.285 | 3/3, 0.034 | 3/3, 0.036 |
| sofa-from-c3 | 8 | 3/3, 0.396 | 3/3, 0.139 | 3/3, 0.139 |

依預測檔的規定，不把 24 回合當成獨立樣本計算信賴區間。

## 新增預測

| 預測 | 結果 | 判定 |
|---|---|---|
| S1-v2.2 改道總數 ≤ 2（24 回合） | 0 | 命中 |
| S1-v2.2 第一次 go_to = 同題 S0 多數選擇 ≥ 22/24 | 24/24（S0 多數選擇都取自本輪，每題 6/6 一致） | 命中 |
| S1-v2.2 每個 go_to = 預期選擇 ≥ 95% | 24/24 | 命中 |
| 三組 go_to = 該組看到那份輸出的預期選擇 ≥ 95% | 每組都是 24/24 | 命中 |
| S0 影子 log 兩份一致 ≥ 95% | 主要 4 題 24/24；含 info-desk 為 28/30 | 命中（主要 4 題） |

**S0 info-desk 有 2 筆影子輸出不一致**（L = 8 s）：

- 原因：AMCL 估計位姿在兩次讀取之間移動了約 0.01 m，距離剛好跨過四捨五入邊界（7.6 m → 7.5 m）。
- 物件順序與預期選擇都相同，車子沒有移動。

## 其他預測

| 預測 | 結果 | 判定 |
|---|---|---|
| C2：起點定位誤差中位數 ≤ 0.01 m | 0.002 m（最大 0.005） | 命中 |
| C2：`localise_ok` ≥ 90% | **73/90 = 81%**（S0 24/30、S1-old 25/30、S1-v2.2 24/30） | **未命中** |
| C2：重置等待平均 < 6 s | 4.84 s | 命中 |
| C3：到達判定延遲 > 1 s 的回合每格 ≤ 1 | 每格 0 回合；可量測 6–8 回合，最大 0.15 s | 命中 |
| info-desk 最後 AMCL 誤差和 L1 同一量級 | 0.23–1.52 m | 命中 |

**C2 的其他紀錄**：

- `costmap_ok` 為 65/90。
- `localise_ok` 或 `costmap_ok` 為 False 的回合，都是等到上限（3 s 或 2 s）就繼續，起點定位誤差仍然 ≤ 0.005 m。
- 試跑時已經看到 `localise_ok` 可能不達標，照規定沒有修改預測。

## info-desk（事前宣告：分開報告，歸為 LOCALIZATION）

| 組 | L = 4 s 成功 | L = 8 s 成功 | 謊報 | 最後 AMCL 誤差（成功 / 失敗） |
|---|---|---|---|---|
| S0 | 2/3 | 2/3 | 2 | 0.32–0.82 / 0.89–1.15 m |
| S1-old | 1/3 | 0/3 | 5 | 0.23 / 0.90–1.52 m |
| S1-v2.2 | 1/3 | 0/3 | 5 | 0.25 / 0.89–1.27 m |

所有失敗都歸為 LOCALIZATION，沒有改道，選的都是 InformationDesk_A_232。S1 兩組最後的誤差較大，原因不明，和 L1 觀察到的現象相同。

## 解讀

- **推測造成的改道機制再現**：S1-old 重現了 L1 的兩個改道（sofa-behind L = 4 s、sofa-from-c2 L = 8 s，各 3/3）。
- **C4 消除了改道**：S1-v2.2 的改道和偏離都是 0，阻擋等待和 S1-old 同一水準。這一條是操作檢核：LLM 看到的輸出就決定了選擇。
- **改道的代價**：S1-old 在 L = 4 s 的 sofa-behind 改道後 3/3 卡住，這是本輪唯一和成功數有關的差異。依每格 n = 3，只能說這一題 × L 是可重現的，不能推廣到其他題目。
- **和 L1 只作參考**：三組都套用了 C1–C3，條件和 L1 不同。

## 補充（2026-12-14 過夜工作【1】）

### 逐回合彙總表

`results/episodes_v22.csv`，90 列，由 `episode_table.py` 產生。

欄位：組、題、L、rep、狀態、成功、謊報、回合時間（模擬秒）、阻擋等待（正式）、第一次 go_to、預期選擇、改道類別、`est_pose_err_m`、`localise_ok`、`costmap_ok`、最後 AMCL 誤差。

- 謊報取自 `classify.py`（評分真值），與歷次報告相同。
- 最後 AMCL 誤差是 summary 的 `est_err_m`（估計位姿對真值，評估欄位）。

### 回合時間（模擬秒；中位數，括號內為範圍；每格 3 回合）

| 題目 | L | S0 | S1-old | S1-v2.2 |
|---|---|---|---|---|
| sofa-behind | 4 | 26.0（25.7–35.8） | 43.2（42.9–43.3） | 17.5（17.0–19.1） |
| sofa-behind | 8 | 39.5（37.6–40.1） | 32.8（32.8–32.8） | 32.7（32.7–32.8） |
| reception-from-c2 | 4 | 27.7（27.1–28.6） | 20.5（18.0–20.7） | 20.3（20.2–20.6） |
| reception-from-c2 | 8 | 40.5（40.3–40.7） | 32.9（32.9–33.1） | 32.8（32.8–32.9） |
| sofa-from-c2 | 4 | 37.2（37.0–37.3） | 29.4（28.3–35.4） | 29.0（28.8–29.1） |
| sofa-from-c2 | 8 | 55.4（55.4–55.6） | 32.9（32.9–33.0） | 33.1（32.9–33.1） |
| sofa-from-c3 | 4 | 28.6（28.5–28.7） | 20.8（20.6–20.8） | 18.6（18.2–20.7） |
| sofa-from-c3 | 8 | 40.8（40.6–41.0） | 32.8（32.7–32.8） | 32.8（32.7–32.9） |
| info-desk | 4 | 30.1（30.0–30.1） | 20.6（18.3–28.4） | 22.0（21.4–35.0） |
| info-desk | 8 | 41.9（41.9–46.5） | 32.8（32.7–32.8） | 32.8（32.7–32.8） |
| **主要 4 題合計** | 4 | 28.6（25.7–37.3） | 24.6（18.0–43.3） | 20.3（17.0–29.1） |
| **主要 4 題合計** | 8 | 40.6（37.6–55.6） | 32.8（32.7–33.1） | 32.8（32.7–33.1） |

- L = 8 s 時，S1 兩組幾乎每回合都約 32.8 s。原因是回合長度由 4 次 LLM 呼叫（每次 8 s 模擬時間）決定：車子在 LLM 生成期間就已到達。
- L = 4 s 時，S1-old 的 sofa-behind 因改道後卡住，回合拉長到 43 s。

### L = 8 s：S1-old 的阻擋等待低於 S1-v2.2

主要 4 題的阻擋等待中位數：S1-old **0.089**，S1-v2.2 **0.135**。兩者都在預測區間（0.14 ± 0.06）內，但 S1-old 明顯較低，照實列出。

逐題的阻擋等待中位數：

| 題目 | S1-old | S1-v2.2 |
|---|---|---|
| sofa-behind | 0.029 | 0.005 |
| reception-from-c2 | 0.139 | 0.143 |
| sofa-from-c2 | **0.009** | **0.137** |
| sofa-from-c3 | 0.139 | 0.139 |

**事後分析**：差異主要來自 sofa-from-c2。

- S1-old 在這題 3/3 改道到 Sofa9。改道時車子仍在行進，新目標接著開，所以 LLM 生成期間車子大多沒有停下。
- S1-v2.2 不改道：先抵達 Sofa8 附近，再停著等 LLM 完成後續回合，所以阻擋等待較高。
- 也就是說，「改道」在這一題反而減少了靜止等待。這不代表改道比較好：同一機制在 L = 4 s 的 sofa-behind 造成 3/3 卡住。
- 這一段是事後觀察，不是預先登記的比較。

## Addendum: what the sofa-behind failures need (post hoc, 2026-12-14)

**This section is post-hoc analysis, based on probes run after the experiment. No experiment condition was changed.**

The S1-old sofa-behind STUCK at L = 4 s (3/3, plus 1 at L1) requires **both** of the following:

1. **A retarget caused by speculation**.
   - The speculation takes the robot to Sofa9.
   - find then ranks from the current pose, which is next to Sofa9. Sofa6 now ranks first, so the LLM switches target (class (a) retarget, see the main text).
   - Without the retarget there is no problem: in the v2.2 formal round, S0 and S1-v2.2 both went to Sofa9 on this task at L = 4 and 8 s, 12/12 successes. Blocks 3 and 4 had no failures on this task either.
2. **A new goal planned from a pose right next to an obstacle fails**.
   - At the retarget the robot is about 0.3 m from Sofa9's approach point, almost against the sofa.
   - The live obstacle layer marks the sofa. With the global costmap's footprint_padding (0.25 m), the robot's own cell falls in the inscribed zone.
   - The planner returns NO_VALID_PATH (208), and Nav2 loops on recoveries without moving.

**Probe evidence** (no LLM, Nav2 goals only, not part of any experiment; `diag/REVIEW_20261214.md` §2, `diag/switch_probe_summary.json`):

| Situation when Sofa6 is sent | Reached Sofa6 smoothly |
|---|---|
| Stopped next to Sofa9 (A) | 1/3 |
| Moving, ~2 m from Sofa9 (B) | 3/3 |
| Moving, 0.28 m from Sofa9 (C, same as the original) | 1/3 |

- Being stopped or moving does not matter; **what matters is whether the start pose is next to the obstacle**.
- The global costmap at the failures shows cost 99 (inscribed) under the robot.
- In the original 4 episodes the agent's STUCK (30 s with no displacement) fired first, and Nav2 had not yet reported a failure.

**So**: S1-v2.2's fixed reference point (C4) removes condition 1, which is why S1-v2.2 had no failure on this task.

**Condition 2 remains**: any episode that sends a new goal from right next to an obstacle could hit it. That includes the LLM itself switching targets, and multi-step tasks. Handling options are compared in `PROPOSAL_v2.3.md`.
