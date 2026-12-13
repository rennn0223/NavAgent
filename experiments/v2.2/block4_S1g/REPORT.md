# 區塊【4】S1g 套用固定參考點：結果（2026-12-14）

- **預測**：`PREDICTIONS.md`，commit d7530da，SHA-256 `f0f3b9652559544bf8bbbd265ba0fe3f016c2cdb338b3c0dd0a2c2b6c9ae5109`，開跑前 commit，之後未修改。
- **執行**：2026-12-13T19:48Z – 20:42Z（台灣 03:48–04:42）。12 個（組, L, rep）目錄、60 回合，全部完成，`check_run.py` 全部通過，沒有重試。
- **資料位置**：
  - 回合：`experiments/nav2_agent/runs/v22_S1g/`；
  - 分析：`results/compare.json`、`results/analyze.json`、`results/arrival_lag.json`、`results/episodes.csv`。
- **版本**：
  - git_head：11 個目錄是 e80df93，1 個是 659e649；工作樹都乾淨。兩個 commit 之間，`navagent/` 與 `experiments/nav2_agent/` 沒有變動。
  - `git_untracked` 只有分析檔（`compare.py`、block 3 的結果檔），都不在執行路徑上。
  - Isaac Sim 6.2.0-rc.14；vLLM `vllm/vllm-openai@sha256:61491ab1…59dc`。

## 預測逐項判定

1. **sofa-behind：S1g-v2.2 被 G2 擋下，等同 S0** → **命中**。
   - 6/6 回合沒有 `spec_goal`，`s1g_gate` 都是 failed = G2。
   - 第一次 go_to 6/6 都是 Sofa9_331，和 S0 的多數選擇相同。
2. **其他 4 題：S1g-v2.2 與 S1-v2.2 的第一次 go_to 相同**：24/24（預測 ≥ 22/24）→ **命中**。
   - 這 4 題 S1g 都通過閘門，也都推測了（24/24 有 `spec_goal`）。
3. **偏離**：兩組都是 0/24（主要 4 題）；info-desk 也是 0 → **命中**。
   - 兩組都沒有改道。
4. **S1g-v2.2 的阻擋等待**（每格 3 回合中位數，基準 ± 0.06）：10/10 格 → **命中**。

| 題目 | L | S1g-v2.2 | 基準（來源） | 判定 | 本輪 S1-v2.2（只記錄） |
|---|---|---|---|---|---|
| sofa-behind | 4 | 0.282 | 0.311（v2.2 S0） | 命中 | 0.030 |
| sofa-behind | 8 | 0.429 | 0.408（v2.2 S0） | 命中 | 0.005 |
| reception-from-c2 | 4 | 0.048 | 0.059 | 命中 | 0.049 |
| reception-from-c2 | 8 | 0.145 | 0.143 | 命中 | 0.143 |
| sofa-from-c2 | 4 | 0.005 | 0.003 | 命中 | 0.003 |
| sofa-from-c2 | 8 | 0.128 | 0.137 | 命中 | 0.135 |
| sofa-from-c3 | 4 | 0.041 | 0.036 | 命中 | 0.029 |
| sofa-from-c3 | 8 | 0.139 | 0.139 | 命中 | 0.101 |
| info-desk | 4 | 0.005 | 0.005 | 命中 | 0.004 |
| info-desk | 8 | 0.006 | 0.026 | 命中 | **0.142** |

## 只記錄的項目

- **成功**：主要 4 題，兩組都是 24/24，謊報 0。
- **info-desk**（LOCALIZATION）：
  - S1g-v2.2 0/6 成功，6 次謊報；
  - S1-v2.2 1/6 成功，5 次謊報。
- **到達延遲**：所有回合都沒有超過 1 s 的，最大 0.14 s。
- **本輪 S1-v2.2 在 info-desk L = 8 s 的阻擋等待是 0.142**，v2.2 正式回合是 0.026。只記錄，不解釋，n = 3。

**事後觀察**：

- S1g 在 sofa-behind 的代價是，阻擋等待回到 S0 的水準（0.28–0.43 對 S1-v2.2 的 0.005–0.03）。換到的是沒有改道風險，但在 S1-v2.2 下，這題本來就沒有改道。
- 「S1 猜對、但 S1g 沒推測」的回合：本輪 6 回合，都是 sofa-behind，用計數報告（使用者決定）。
