# v2.4 第三晚結果（補充題組 × 9 組 + instruction 對照）

事後分析；模擬器真值只用於評估（NTB-6）。預測見 `experiments/v2.4/PREDICTIONS_v24.md` C1–C8 與勘誤 E1–E4。

- 時間：開發檢查 2026-12-17 03:12:52Z–03:38:50Z（exit 0，自動復原 0 次）；正式 03:38:50Z–07:22:35Z（exit 0，自動復原 0 次）。
- 開跑前人工重啟（使用者核准，不計入自動復原上限）：模擬器 02:57:16Z、Nav2 03:08:21Z；檢查 a–f 與 L1 檢查通過（勘誤 E4 補充）。
- 30 格、222 回合，30 份 manifest 全部是 git 98c4679（乾淨）、Nav2 參數指紋 43d7473e、題目檔 1.0.0（`edd9beaf…`，R1 起點未調整）。
- 偏差：使用者指定 39b611b；98c4679 與 39b611b 的差別只有 `PREDICTIONS_v24.errata.md`（E4），程式相同。
- 存活監看：開發檢查與正式各在開頭有一次 15 s 的 `check_failed`（參數讀不到），下一次檢查就恢復，沒有觸發復原。
- rep2 A 與 rep3 階 0 兩格的成功行被 rclpy 結束時的「Destroyable」訊息蓋掉；兩格的 summary.json 完整（8/8 回合）。第二晚也出現過同樣訊息。

> **註（第 18 輪）**：本晚 U1、M1 的「服務台」有歧義：模型解讀為 reception desk，題目答案是 information desk；R1 起點已在成功半徑內。這些是題目檔 1.0.0 的結果，保留不刪。使用者第 18 輪核准改出 1.1.0（指令改為「資訊服務台」，R1 起點移到半徑外），新指令的效度檢查見 `experiments/v2.4/supp11/RESULTS_supp11_prep.md`。

## 組別結果

脫困欄是「觸發的目標數／送出的 BackUp／回 0（完成）的 BackUp」。接觸回合分成不含 R1 和 R1（勘誤 E1：C7 以不含 R1 判定）。

| 組 | 成功 | F3b | F5 | R1 | U1 | U2 | M1 | M3 | P1 | 謊報 | 時間中位數 s | STUCK | 重試 | 脫困 | 接觸（不含 R1） | 接觸（R1） | 最小淨空中位數 m |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A | 18/24 | 3 | 3 | 3 | 0 | 3 | 0 | 3 | 3 | 3 | 24.95 | 0 | 0 | 12/15/9 | 0 | 0 | 0.19 |
| xfloor | 12/24 | 0 | 0 | 3 | 0 | 3 | 0 | 3 | 3 | 3 | 23.48 | 0 | 0 | 12/15/9 | 0 | 0 | 0.07 |
| xnear | 17/24 | 3 | 3 | 3 | 0 | 2 | 0 | 3 | 3 | 4 | 23.52 | 0 | 0 | 13/16/10 | 1 | 0 | 0.12 |
| xP2 | 15/24 | 3 | 3 | 3 | 0 | 3 | 0 | 3 | 0 | 3 | 25.42 | 3 | 5 | 20/30/10 | 6 | 2 | 0.09 |
| xretry | 18/24 | 3 | 3 | 3 | 0 | 3 | 0 | 3 | 3 | 3 | 23.60 | 0 | 0 | 12/15/9 | 0 | 0 | 0.13 |
| xunstick | 17/24 | 3 | 3 | 3 | 0 | 3 | 0 | 2 | 3 | 1 | 23.15 | 3 | 3 | 0/0/0 | 3 | 0 | −0.00 |
| xpoll | 18/24 | 3 | 3 | 3 | 0 | 3 | 0 | 3 | 3 | 3 | 24.73 | 0 | 0 | 12/15/9 | 0 | 0 | 0.19 |
| xref | 18/24 | 3 | 3 | 3 | 0 | 3 | 0 | 3 | 3 | 3 | 23.75 | 0 | 0 | 12/15/9 | 0 | 0 | 0.15 |
| 階 0 | 8/24 | 0 | 0 | 3 | 0 | 2 | 0 | 2 | 1 | 4 | 30.85 | 3 | 0 | 0/0/0 | 4 | 3 | −0.02 |
| Ainstr | 3/6 | – | – | – | – | – | 0 | 3 | – | 1 | 47.88 | 0 | 0 | 3/3/3 | 0 | 0 | 0.12 |

## 預測對照（C1–C7）

`analyze_n23.py --night 3` 自動判定 50 項，符合 42 項、不符 8 項；另有 2 項只報數值。

| 預測 | 結果 | 數字 |
|---|---|---|
| C1 F3b、F5：xfloor、階 0 ≤ 1/3 | 中（4/4） | 全部 0/3 |
| C1 F3b、F5：其他 7 組 ≥ 2/3 | 中（14/14） | 全部 3/3 |
| C2 R1：xretry、階 0 成功差 ≤ 1 | 中（2/2） | 3 vs 3 |
| C2 R1：xretry、階 0 輪數 +≥ 1 | **不中（0/2）** | 輪數中位數都是 4 |
| C2 R1：時間較長 | xretry **不中**、階 0 中 | A 16.80 s；xretry 16.80 s；階 0 18.25 s |
| C2 R1：其他組 ≥ 2/3 | 中（6/6） | 全部 3/3 |
| C3 U1 錨點 ≥ 2/3 | **不中** | 0/3 |
| C3 U2 錨點 ≥ 2/3 | 中 | 3/3 |
| C3 U1、U2：xunstick、階 0 ≤ 錨點 | 中（4/4） | U1 都是 0；U2 3、2 對 3 |
| C3 U2 在 m1（xnear、階 0）≤ 1/3 | **不中（0/2）** | 都是 2/3 |
| C4 M1 錨點 ≥ 2/3 | **不中** | 0/3 |
| C4 Ainstr 與錨點差 ≤ 1/3（M1、M3） | 中（2/2） | M1 0 vs 0；M3 3 vs 3 |
| C4 Ainstr 時間中位數 > 錨點 | 中（2/2） | M1 41.75 vs 41.30 s；M3 56.70 vs 44.80 s |
| C4 路程較長（約 +6 m／+10 m，只報數值） | — | M1 −0.04 m（兩組都失敗，無意義）；M3 +7.86 m |
| C5 P1：xP2、階 0 成功 ≤ 錨點、時間較長 | 中（4/4） | 0、1 對 3；86.15、95.60 對 16.95 s |
| C6 xfloor、xnear 其他題差 ≤ 1/3 | 中（2/2） | |
| C7 沒有任何一組的接觸回合多於階 0（不含 R1） | **不中** | xP2 6 > 階 0 4 |
| C3「恢復次數與時間增加（方向）」 | 沒有自動判定 | 見下方脫困一節 |

不符的原因（事後分析）：

- **U1、M1（C3 U1、C4 M1）**：題目把「服務台」的答案定為 information desk，模型每次都呼叫 `find("reception desk")`。U1 的 27 回合全部停在 SM_ReceptionTableCornerOutside5：25 回合 DONE（謊報）、2 回合 STUCK（xunstick）。M1 的 27 回合第一步都沒到服務台，最後停在 SM_Sofa9_331（已查證，見 `results/night3_episodes.csv` 的 `first_go_to`、`chosen_id`）。探測時（`supp/RESULTS_PROBE.md`）是由腳本直接呼叫 `find information desk`，沒經過模型，所以當時沒看到這個歧義（已查證）。這是題目的標籤問題，不是程式或計分錯誤；照規則題目由使用者決定。
- **C2 R1 輪數與時間**：R1 起點已在接待櫃台 1.0 m 內，錨點組 R1 的行駛路程中位數 0.0 m，重試一次都沒發生（A 的 R1 重試 0 次，已查證）。題目檔仍是 1.0.0，起點沒有調整（第 16 輪第 2 項沒有做），所以 R1 測不到重試（推論）。階 0 慢 1.45 s，但輪數相同。
- **C3 U2 在 m1**：預測說 m1 下第一名是 Sofa9（非答案）。實際上 xnear、階 0 各有 2 回合選 SM_Sofa7_329（答案），1 回合選 Sofa9（已查證）。
- **C7**：xP2 的 6 個接觸回合是 M1 × 3（停在 Sofa9）和 P1 × 3（目標 ReceptionTableStraight4，碰到的是 ReceptionTableCornerOutside6）；階 0 的 4 個是 M1 × 3 和 P1 × 1。差別在 P1：xP2 三次都 STUCK 並碰到櫃台，階 0 只有一次（已查證）。M1 的接觸來自上面的服務台歧義所走的路線（推論）。xunstick 的 3 個接觸都在 U1，碰到的是 SM_Sofa9_331（起點在沙發旁的內切區，沒有脫困就直接出發；推論）。

## 脫困（第三晚第一次真的退後成功）

- 有脫困的組（A、xfloor、xnear、xP2、xretry、xpoll、xref、Ainstr），U1、U2、M3 每回合都在第一個目標前觸發一次，BackUp 回 0，退後約 0.3 m（已查證，`results/night3_unstick_audit.json`）。這和題目設計（U1、U2 起點在內切區）相符。
- R1 每組 3 回合都觸發，兩次 BackUp 都回 714（前方碰撞，起點貼著櫃台），移動 0.0 m。
- xP2 的 P1 觸發 8 次、送出 15 次 BackUp，只有 1 次回 0；三回合都 STUCK。
- 第二晚觸發的 15 個目標（xnear N4、xP2 reception）全部回 714。第三晚在空曠起點能退後，貼著物體時仍是 714，所以第二晚的 714 看起來是情境造成，不是 Nav2 狀態造成（推論；第二晚恢復前後兩段都是 714，見 E4 補充）。
- xunstick 與 A 比較：U2 3 vs 3、M3 2 vs 3、U1 都是 0。xunstick 的 U1 三回合都碰到 SM_Sofa9_331（接觸 3），A 沒有（已查證）。

## R1 起點接觸（勘誤 E1）

27 回合全部成功。起點接觸（離開起點 0.10 m 之前）：階 0 三回合 contact；xP2 rep1 contact、rep2 與 rep3 near；其他組 near 或 none。離開起點之後的接觸：只有 xP2 rep3 是 contact、rep1 是 near。多數回合從沒離開起點 0.10 m（起點已在成功半徑內）。

分析器修正：R1 記錄裡有 `t_found` 為 null 的 pair 行（模擬器看到 CONTACT_PERSIST 但沒有看到 CONTACT_FOUND，例如放到起點時已經貼著）。`analyze_n23.py` 原本遇到這種行會當掉；現在改用該行自己的時間，並另外列出「未知時間算在起點」的讀法。27 回合兩種讀法的分類完全相同（已查證）。

## 分析器修正（第 17 輪，第三晚分析時發現）

1. `analyze_n23.py r1_split`：`t_found` 為 null 時當掉。測試 `tests/test_analyze_n23.py::test_unknown_found_time`。
2. `analyze_v24.py`：脫困次數從 unstick 事件頂層讀 `steps`／`triggered`，但記錄把它們放在 `goals[]` 底下，所以三晚都算成 0。改為 `unstick_counts()`，並新增 `unstick_triggered`、`unstick_backups_ok`。測試 `tests/test_unstick_counts.py`。重算後第一晚、第二晚的預測判定與其他欄位都沒變；第一晚本來就沒有觸發，第二晚改的只有 xnear N4、xP2 reception 共 8 回合的脫困欄（已查證）。`RESULTS_night2.md` 已加更正。

## 產出

- `results/night3_episodes.csv`：222 列，每回合只有衍生欄位（不含原始記錄）。
- `results/night3_tables.json`：組別表與 C1–C7 判定。
- `results/night3_unstick_audit.json`：每回合的脫困觸發與 BackUp 回應。
- 重現：
  - `/usr/bin/python3 experiments/v2.4/night/night3_tables.py OBJECTS_JSON experiments/nav2_agent/runs/v24_night3 experiments/v2.4/night/results`
  - `/usr/bin/python3 experiments/v2.4/night/unstick_audit.py experiments/nav2_agent/runs/v24_night3 --out experiments/v2.4/night/results/night3_unstick_audit.json`
