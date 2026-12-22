# 提案：論文完成後的重構（Agent 拆模組、run_m1.py 主函式拆分）

狀態：**只是提案，沒有動手**（maintenance 分支第 8 項，2026-12-22）。

- 本提案不改任何程式；`navagent/agent.py` 與 `experiments/nav2_agent/` 本輪都不動。
- 建議在論文完成、所有實驗結束之後，另開分支進行。
- 重構期間不跑新的正式回合。

## 0. 為什麼要等論文完成

`agent.py` 的 prompt、工具與回傳格式都是實驗條件（CLAUDE.md「實驗條件與預測」）：

- manifest 記錄 `system_sha256`、`result_format_sha256` 與 `TOOLSET_VERSION`；
- 已凍結的回合（標籤 `sim-freeze-2026-12-18`）都以這份程式為準。

論文寫作期間如果需要補跑或重算，程式必須和凍結時一致。重構完成前，凍結標籤與現有 runner 都保持可用。

## 1. 現況

- `navagent/agent.py`：914 行。`Agent` 一個類別承擔了 9 件事：
  - prompt 與回傳格式常數；
  - 回覆解析；
  - 多輪迴圈；
  - 工具執行；
  - find 參考點（current／instruction／committed）；
  - 推測先行（S0／S1／S1g）；
  - 到達與 STUCK 監看；
  - 接近點重試；
  - 單次意圖模式與退回。

  建構子有 15 個參數，其中多數是「預設關閉、行為不變」的旗標（arrival_poll、approach_retry、relation_check、mode……）。
- `experiments/nav2_agent/run_m1.py` 的 `main`：約 240 行，第 406–647 行。依序做了這些事：
  - 參數解析與互斥檢查；
  - 讀題組；
  - 依樓層規則建記憶與真值；
  - preflight；
  - 工作樹與 Isaac Sim 版本檢查；
  - 建 Nav2 後端、驗證器與重置方式；
  - 建 LLM 與延遲包裝；
  - resume；
  - 組 manifest。manifest 有 7 段「預設不出現」的條件區塊，目的是讓預設執行的 manifest 不變；
  - 回合迴圈與中斷處理。

## 2. Agent 拆成的模組（建議）

`from navagent.agent import Agent` 與建構子簽名保持不變，做為外觀（facade）。實驗腳本、chat 前端與測試都不用改匯入。

| 模組 | 內容（取自現在的 `agent.py`） | 依賴 |
|---|---|---|
| `navagent/prompts.py` | `SYSTEM`、`SYSTEM_M1N`、`SYSTEM_M3`、`SYSTEM_SI`、`RESULT_FORMAT`、`TOOLSET_VERSION`、`result_format_sha256`、`RELATION_CHECK_RESULT` | 無 |
| `navagent/parsing.py` | `ContractError`、`parse_reply`、`parse_intent` | `rules`（不改） |
| `navagent/find_ref.py` | `FindReference`：`current`／`instruction`／`committed` 三種參考點，取代 `_ref_pose`、`_commit_pose`、`_find_ref`、`_commit_ref`；外加 `find_shadow` 需要的三種版本 | 無 |
| `navagent/tools.py` | `ToolExecutor`：`execute`、`_find`、verify／explore／done；回傳格式只在這裡產生，對照 `docs/TOOL_OUTPUT_AUDIT.md` | memory、validator、nav、`FindReference`、`Speculator` |
| `navagent/speculation.py` | `Speculator`：`_speculate`、`_spec_tick`、`_end_spec`、`_adopt`，以及 R10 的「S0 此刻會看到的狀態」 | `rules.gate`、validator、nav |
| `navagent/drive_monitor.py` | `DriveMonitor`：`_tick`、`_arrival_check`、`_arrival_poll`、`nav_state_after_wait`、`_retry`、`_stuck_outcome`，以及到達紀錄 `arrivals` | `stuck`（不改） |
| `navagent/single_intent.py` | `SingleIntentRunner`：`_single_intent`、`_si_exec`、`_si_fallback` | `ToolExecutor`、多輪迴圈 |
| `navagent/agent.py` | `Agent`：建構子、`run`、多輪 `_loop`、`_chat`、`_decision` 時間戳記、`manifest`；把上面的元件組起來 | 以上全部 |

原則：

- **常數一字不改**。prompt 字串、回傳鍵名與欄位順序、四捨五入位數、log 事件名稱與欄位順序都不改。只搬位置，不重寫。
- **狀態歸屬明確**。現在 `_target`、`_goal`、`_last_result`、`_goal_n` 等狀態散在一個物件裡，被工具、推測、監看三方讀寫。拆分時集中成一個 `EpisodeState`，由 `Agent` 擁有並傳給各元件，避免各元件各留一份而不同步。
- **R10 不變**。推測的存在仍然只透過 pose 影響 LLM 看到的內容。`Speculator` 對 `ToolExecutor` 只提供兩個方法：「目前有沒有待採用的推測、它的可見狀態」，以及「採用」。
- `ChatAgent`（chat 前端）只覆寫 `execute` 的 ask_user，重構後改為覆寫 `ToolExecutor` 的同一個方法。

## 3. run_m1.py 主函式的拆法（建議）

| 函式 | 內容 | 回傳 |
|---|---|---|
| `parse_args(argv)` | argparse 與互斥檢查（延遲選項三選一、`--target-latency-dist` 需要 `--target-latency-model`） | `Namespace` |
| `load_tasks(args)` | 讀題組、`--only` 篩選、`success_radius_m`、score_version 一致性檢查 | `tasks, spec, radius, score_version` |
| `build_memory(args, dump, score_version)` | 樓層規則 v1／v2.1、`DROPPED_TASKS`、`--memory`、split 篩選 | `memory, truth, filter_info` |
| `check_environment(root)` | 工作樹必須乾淨、Isaac Sim 版本 | `git_state, isaac`；不符時 `SystemExit`，訊息不變 |
| `build_backends(args)` | `RosNav`、validator（`make_validator`）、重置方式、`ChatClient` 與延遲包裝 | `nav, validator, llm, latency_info` |
| `build_manifest(args, ...)` | 現在的 manifest 組裝；7 段條件區塊各寫成一個小函式，回傳 `{}` 或要加入的鍵 | `dict` |
| `run(args, ...)` | resume、回合迴圈（`run_episodes` 不變）、中斷處理與結束碼 | `int` |
| `main(argv)` | 依序呼叫上面這些，約 30 行；`--preflight` 在 `build_memory` 之後直接 return，與現在相同 | `int` |

注意：

- manifest 的**鍵順序**要和現在相同。`json.dumps` 依插入順序輸出；如果有人對 manifest 檔做雜湊比對，順序變了雜湊就會變。各條件區塊依現在的順序合併。
- `run_m3.py` 與 `run_seq_baseline.py` 直接 `from run_m1 import ...`：`Sampler`、`SimIO`、`git_head`、`motion_metrics`、`sha`、`make_validator`、`health_gate` 等。拆分後這些名稱仍然要能從 `run_m1` 匯入，搬走的就在 `run_m1` 留下轉匯入。
- `run_m3.py`、`run_seq_baseline.py` 有一部分重複的組裝程式。第一步只拆 `run_m1.py`；共用部分等 `run_m1.py` 穩定後再抽出。

## 4. 如何確保重構前後實驗行為相同

做法是「先寫特性測試、再搬程式」。每一步都用同一組測試把關，測試在重構期間不得修改。

### 步驟 0：重構前先加特性測試（在舊程式上 commit）

1. **完整軌跡快照**：用 fake LLM（固定腳本）和 fake 或 mock 導航，跑一個條件矩陣。每格記下：
   - 送給 LLM 的每一則訊息（逐字）；
   - 每個工具回傳；
   - 每個 log 事件，去掉牆鐘欄位 `t_*`、`sim_t`、`memory_age_s`，做法同 `tests/test_find_ref_committed.py` 的 `norm`；
   - 最終 outcome 與 `arrivals`。

   矩陣是 toolset（m1／m1n／m3）× strategy（S0／S1／S1g）× find_ref（3 種）× mode（multi／single-intent 的合法組合）× arrival_poll × approach_retry（0／2）× relation_check，以及失敗、STUCK、退回的腳本。結果存成 `tests/snapshots/agent_traces/*.json`。
2. **雜湊固定**：以下各值寫成測試常數：
   - 每個 toolset 的 `system_sha256` 與 `result_format_sha256`；
   - `SYSTEM_SI` 的 SHA-256；
   - `TOOLSET_VERSION`、`AGENT_VERSION`；
   - 規則文件的 `speculation_rules()` 雜湊。
3. **manifest 快照**：用 fake 的 `RosNav`、`SimIO`、`ChatClient` 跑 `run_m1.main`，直到寫出 manifest 就停。對每個會影響 manifest 的旗標組合（預設、`--strategy S1g`、`--find-ref committed`、`--mode single-intent`、`--unstick`、`--approach-retry 2`、`--contacts`、`--reset-mode converge-sim`、`--target-latency-dist …`）存下 manifest。比對時去掉 run_id、時間、git 狀態。
4. **既有測試全部保留**：包括本輪新增的 `tests/test_tool_output_audit.py`。它會抓到欄位或位置依賴的改變。
5. 這些測試必須在舊程式上通過，然後 commit。之後每一步重構都不得修改它們；如果必須修改，代表行為變了，要停下來。

### 步驟 1～n：一次搬一個元件

順序建議：prompts → parsing → find_ref → drive_monitor → speculation → tools → single_intent → run_m1 主函式。

每一步都要：

- 跑全套 unittest 與 ruff；
- 快照逐位元相同；
- 每步一個 commit。

### 最後：用真實資料重播（不跑模擬器）

1. **第 1 層重算**：`REPRODUCE.md` 第 1 層的比對必須仍然全部 `match`。
2. **離線重播**：用本機保存的原始 log（不公開）重播，不呼叫模型：
   - 把每次模型回覆的原文餵給新的 `parse_reply`／`parse_intent`，結果要和 log 記錄的 tool call 相同；
   - 把每次 find 當下記錄的 pose（`find_shadow` 的 `current_pose`、`instruction_pose`）餵給新的 `ToolExecutor._find`，排序與距離要和 log 相同。

   這兩項只依賴 log 中已有的欄位。
3. **最終測試集離線評分**：`si_offline.py score` 用既有的模型輸出重新計分，數字要和 `results/final/score_final_*.json` 相同。
4. **模擬（需使用者核准）**：只有在使用者同意時，才用凍結環境跑一次開發檢查（每組 1 回合），確認能正常執行。因為取樣不固定（`REPRODUCE.md` 第 2.6 節），這一步只檢查「能跑、manifest 的條件雜湊相同」，不比成功數。

### 判定與紀錄

- 以上全部相同，才算「行為不變」。這時 `AGENT_VERSION` 與 `TOOLSET_VERSION` 不升版，在 `experiments/CONDITIONS.md` 記一行「重構，條件不變」，並附上快照測試與重播結果。
- 任何一項不同，就不是重構，而是條件改變：
  - 依 CLAUDE.md 先經使用者同意；
  - 升版並寫進 CONDITIONS.md；
  - 已凍結的結果仍然以舊版本為準。

## 5. 不做的事

- 不改 prompt、工具、回傳格式、預設值、log 事件，也不順手修 bug。發現 bug 先記下來，重構完成後另案處理。
- 不改 `rules.py`、`llm.py`、`ros_backend.py`。它們介面清楚，不在這次範圍內。
- 不刪任何旗標，即使它在論文中沒有用到。舊的 manifest 與 runner 指令要能對得上。

## 6. 需要使用者決定的事

1. 什麼時候開始（建議：論文口試後）。
2. `run_m3.py`、`run_seq_baseline.py` 要不要一起整理。
3. 最後一步的模擬開發檢查要不要做。要做的話，需要另外核准啟動模擬器、Nav2 與模型服務。
