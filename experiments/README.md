# experiments/ 索引

一頁索引：每個研究主題對應到哪個資料夾、哪份預測檔與哪份結果檔。maintenance 分支第 5 項，2026-12-22。只整理既有檔案，不改任何題組、預測或結果。

先讀這三份：

- `CONDITIONS.md`：實驗條件與版本；
- `FREEZE.md`：模擬環境凍結，以及每輪的回合數；
- `v2.5/SUMMARY_P4.md`：P4 證據總表。

**命題 P1–P5 的對應還沒填完。**

- repo 中只有 P4 有明確出處：`v2.5/SUMMARY_P4.md` 的標題是「P4 證據總表（單次意圖 vs 多輪）」。
- P1–P3 與 P5 的文字不在 repo 中（`docs/`、`experiments/`、README 都找過），也沒有論文章節大綱。
- 所以下表的「論文章節」是依 SPEC §22–25（`docs/v1/SPEC.md` Part IV）與各輪結果檔整理出的**建議分組（推論）**。「命題」欄只填有出處的 P4，其餘留「待補」，等使用者給出命題文字後再填。
- 各輪預測檔裡也有編號 P1、P2……的預測項，例如 `v2.3/env_v1.7/PREDICTIONS_E3.md` 的 P1–P6。那是該輪的預測編號，不是論文命題。

標記：

- 「預測」指開跑前 commit 的正式預測檔。旁邊的 `.sha256` 是 commit 時記下的雜湊。
- 勘誤檔（`*.errata.md`）只補充，不改原檔。
- `DRAFT` 檔是草稿，不是正式預測。

## 1. 主題對照

| 論文章節（建議，推論） | 命題 | 資料夾 | 預測 | 結果 |
|---|---|---|---|---|
| 系統與導航層（環境 v1.1–v1.8） | 待補 | `v2.1_stage1/`、`v2.1_stage1b/`、`v1.3_map/`、`v2.3/env_v1.4`–`env_v1.8/`、`v2.3/diag/` | `v1.3_map/PREDICTIONS.md`；`v2.3/env_v1.4/PREDICTIONS_E1_E2.md`；`v2.3/env_v1.7/PREDICTIONS_E3.md` | `v2.1_stage1/REPORT.md`、`v2.1_stage1b/REPORT.md`、`v1.3_map/REPORT.md`；`v2.3/env_v1.5/RESULTS_E1_E2.md`、`v2.3/env_v1.7/RESULTS_E3.md`；診斷（事後分析）：`v2.3/diag/RESULTS_R8.md`、`RESULTS_R9.md`、`v2.3/env_v1.5_r10/RESULTS_R10.md`、`v2.3/diag/static_replay/RESULTS.md` |
| 模型延遲量測（B-3a、B-3b） | 待補 | `v2.1_stage2/`、`v2.1_stage3/`、`serving/` | `v2.1_stage2/PREDICTIONS.md`；`v2.1_stage3/PREDICTIONS.md` | `v2.1_stage2/REPORT.md`、`b3a_summary.md`；`v2.1_stage3/REPORT.md` |
| 推測先行 S0／S1／S1g 與目標延遲 L | 待補 | `v2.1_stage4/`、`v2.2/`、`v2.3/`（正式輪） | `v2.1_stage4/PREDICTIONS.md`、`PREDICTIONS_v2.2.md`；`v2.2/block3_L12/PREDICTIONS.md`、`block4_S1g/PREDICTIONS.md`；`v2.3/PREDICTIONS_v23.md`（勘誤 `PREDICTIONS_v23.errata.md`） | `v2.1_stage4/REPORT.md`、`results.md`；`v2.2/REPORT.md`、`block3_L12/REPORT.md`、`block4_S1g/REPORT.md`；`v2.3/RESULTS_V23.md` |
| find 的排序、參考點與 near | 待補 | `find_order/`、`near_choice/`、`gate1/`、`v2.4/findref_search/`、`v2.5/ref/` | `find_order/PREDICTIONS.md`；`near_choice/PREDICTIONS.md`；`v2.5/ref/PREDICTIONS_ref_v25.md` | `find_order/RESULTS.md`；`near_choice/RESULTS.md`；`gate1/README.md` 與 `gate1/results/`；`v2.4/findref_search/RESULTS_FINDREF_SEARCH.md`（只做設計）；ref 的結果在 `v2.5/RESULTS_r19.md` |
| 模組消融與補充題組 | 待補 | `v2.4/`（`night/`、`supp/`、`supp11/`、`qprobe/`） | `v2.4/PREDICTIONS_v24.md`（勘誤 `PREDICTIONS_v24.errata.md`）；`v2.4/supp11/PREDICTIONS_v24_supp11.md` | `v2.4/night/RESULTS_night1.md`、`RESULTS_night2.md`、`RESULTS_night3.md`（補充分析 `RESULTS_night1_supp.md`，事後分析）；`v2.4/supp/RESULTS_PROBE.md`、`supp11/RESULTS_supp11_prep.md`、`qprobe/RESULTS_QPROBE.md`；supp11 正式結果在 `v2.5/RESULTS_r19.md` |
| 小模型 4B 與檢查 (b) | 待補 | `v2.4/takeover/`、`v2.4/checkb/`、`v2.5/fourb/` | `v2.4/takeover/PREDICTIONS_pilot4b.md`；`v2.4/checkb/PREDICTIONS_checkb_4b.md`；`v2.5/PREDICTIONS_v25_si4b.md` | `v2.4/takeover/RESULTS_round14.md`、`RESULTS_pilot4b.md`；`v2.4/checkb/RESULTS_checkb.md`（第 16 輪離線）；checkb 與 SI4B 的模擬結果在 `v2.5/RESULTS_r20.md` |
| 單次意圖 vs 多輪 | **P4**（`v2.5/SUMMARY_P4.md`） | `v2.5/`（`bank/`、`bank12/`、`night/`、`posthoc/`、`results/`）、`tasks/` | `v2.5/PREDICTIONS_v25_si9.md`（勘誤 `PREDICTIONS_v25_si9.errata.md`）、`PREDICTIONS_v25_real.md`、`PREDICTIONS_v25_si4b.md`、`PREDICTIONS_v25_final_test.md`、`PREDICTIONS_v25_bank12.md`、`PREDICTIONS_v25_bank12b.md` | 總表 `v2.5/SUMMARY_P4.md`；`RESULTS_SI_TUNE.md`（調整集）、`RESULTS_r19.md`、`RESULTS_r20.md`、`RESULTS_final_test.md`、`RESULTS_r21.md`、`RESULTS_r22_posthoc.md`（事後分析） |
| 口語指令 | 待補（`SUMMARY_P4.md` 也收錄了這兩列） | `v2.5/colloquial/`、`v2.5/spoken/` | `v2.5/colloquial/PREDICTIONS_colloquial_zh.md`、`PREDICTIONS_colloquial_en.md` | `v2.5/colloquial/RESULTS_colloquial.md` |
| 對照組：逐步控制 vision-nav | 待補 | `vision_nav/` | — | `vision_nav/README.md`（分支 vision-nav） |
| 語意記憶與可見性 | 待補 | `memory_v2/`、`visibility/` | — | `memory_v2/README.md`、`AFFECTED.md`、`FLOOR_RULE*.md`；`visibility/VISIBILITY.md`、`NOT_RENDERED.md` |

## 2. 共用的東西

| 用途 | 位置 |
|---|---|
| runner 與評分 | `nav2_agent/`：`run_m1.py`、`run_m3.py`、`scoring.py`、`classify.py`；任務檔 `tasks_m1.json`、`tasks_m3.json` |
| 題組與題庫 | `tasks/`：bank、bank12、bank12b、N/K。每個檔案旁都有 `.sha256`，版本見 `CONDITIONS.md` |
| 模型服務 | `serving/qwen4-vllm.sh`（啟動設定）、`bench_vllm.sh`、`warmup.py` |
| 由公開資料重算 | `reproduce/`；做法見根目錄 `REPRODUCE.md` |
| 資源監看 | `tools/resmon.py` |
| 實驗條件與凍結 | `CONDITIONS.md`、`FREEZE.md`、`FREEZE.sha256`、`RESET_CONVERGE.md` |

## 3. 讀結果時要注意

- 標「事後分析」的結果沒有事前預測，也不判命中（CLAUDE.md「真值與分析」）。
- 各輪的回合數以 `FREEZE.md` 第 4 節為準。
- 原始 log 不公開。能由公開資料重算的範圍見 `REPRODUCE.md` 第 1 層。
