# 重現說明（REPRODUCE）

本檔說明如何重現 `experiments/v2.5/SUMMARY_P4.md` 與各輪 RESULTS 的數字，分三個層次。越往下需要的東西越多，能重現的範圍也越大。

| 層次 | 需要 | 能重現什麼 | 驗證狀態 |
|---|---|---|---|
| 1. 由公開資料重算 | Python 3.10+ | 由已 commit 的每回合資料重算結果表；最終測試集的 si 1.1.0 重新計分 | 2026-12-20 在全新 clone 實際跑過，結果見 1.3 |
| 2. 離線測試 | 模型服務（GPU）＋場景物件清單 | 最終測試集（967 題）、口語句子（19 句 × 中英） | **尚未在第二台機器上驗證** |
| 3. 完整模擬 | Isaac Sim、ROS 2 Jazzy、Nav2、模型服務 | 所有模擬回合 | **尚未在第二台機器上驗證** |

所有實驗都在同一台機器上完成（NVIDIA DGX Spark，aarch64，Ubuntu，單 GPU）。模擬環境在 2026-12-18 凍結（標籤 `sim-freeze-2026-12-18`，見 `experiments/FREEZE.md`）。

## 1. 由公開資料重算（只需 Python）

### 1.1 需要的東西

- 硬體：任何能跑 Python 的電腦。
- 軟體：Python 3.10 以上，只用標準函式庫；git。
- 資料：repo 裡已 commit 的每回合 CSV（`experiments/v2.5/results/r19|r20|r21/*_episodes.csv`）與離線輸出（`experiments/v2.5/results/final/*.jsonl`）。原始回合 log 不公開（見第 4 節）。

### 1.2 步驟

```bash
git clone https://github.com/rennn0223/NavAgent && cd NavAgent
git checkout main            # 目前的版本：含分析腳本、對話介面與這份說明
python3 experiments/reproduce/recompute_from_csv.py
python3 -m unittest discover -s tests -v      # 全部測試，含 tests/test_reproduce.py
```

要對照論文實驗當時的版本，改用 `git checkout sim-freeze-2026-12-18`：這個標籤是模擬凍結時的狀態，包含所有模擬結果與其題組、預測、評分規則；`main` 在它之後多了離線分析、離線的口語句子測試、文件、測試與對話介面，模擬的結果與實驗用程式沒有改動。`recompute_from_csv.py` 是在標籤之後才加入的，所以重算請用 `main`。

`recompute_from_csv.py` 讀回 CSV，呼叫當時產生結果表的**同一組函式**（`analyze_r19.tables`、`analyze_r20.bank12/si4b/checkb`、`analyze_r21.bank12b`、`r22_posthoc.clean_all`、`rescore_si110.rescore`），再和已 commit 的結果檔逐鍵比對。它不寫入 repo。

### 1.3 結果表、腳本與比對結果

預期輸出：每個表都是 `match`，只有 3 個鍵標成 `needs raw logs`。這 3 個鍵需要每次模型呼叫的延遲，CSV 沒存，只能從原始 log 算。

| 結果（`SUMMARY_P4.md` 的列） | 原始分析指令（需要原始 log） | 已 commit 的結果檔 | 由公開資料重算 |
|---|---|---|---|
| si9（第 19 輪） | `analyze_r19.py si9 RUN_ROOT OUT` | `results/r19/r19_si9_tables.json` | 6/6 鍵相符 |
| real（第 19 輪） | `analyze_r19.py real RUN_ROOT OUT` | `results/r19/r19_real_tables.json` | 6/7 相符；`per_call_latency_median_s` 需要原始 log |
| ref、supp11（第 19 輪，總表外） | `analyze_r19.py ref|supp11 …` | `results/r19/r19_ref_tables.json`、`r19_supp11_tables.json` | 4/4、3/3 |
| SI4B（第 20 輪） | `analyze_r20.py si4b RUN_ROOT OUT` | `results/r20/r20_si4b_tables.json` | 13/15 相符；`L4.G5`、`Lreal.G5`（每次呼叫延遲）需要原始 log |
| bank12（第 20 輪） | `analyze_r20.py bank12 RUN_ROOT OUT` | `results/r20/r20_bank12_tables.json` | 9/9 |
| checkb（第 20 輪，總表外） | `analyze_r20.py checkb RUN_ROOT OUT` | `results/r20/r20_checkb_tables.json` | 9/9 |
| bank12b（第 21 輪） | `analyze_r21.py RUN_ROOT OUT` | `results/r21/r21_bank12b_tables.json` | 16/16 |
| 事後分析：配對（第 22 輪） | `posthoc/r22_posthoc.py clean OUT` | `results/r22/clean_pairs.json` | 3/3 |
| 事後分析：si 1.1.0 重新計分（第 21 輪） | `posthoc/rescore_si110.py SCORE OUT 35B=… 4B=…` | `results/final/posthoc_si110_rescore.json` | 1/1 |
| 事後分析：接觸（第 22 輪） | `posthoc/r22_posthoc.py contacts RUN_ROOT OUT` | `results/r22/contacts_bank12*.json` | 無法重算（需要原始 log） |
| 最終測試集 35B／4B／規則（第 20 輪） | `si_offline.py score --tasks … --objects … --runs …` | `results/final/score_final_*.json` | 無法重算（需要 `objects.json`，見第 2 層） |
| 口語句子（第 23 輪） | `colloquial/colloquial.py score --objects … --runs …` | `colloquial/results/score.json` | 無法重算（同上） |

（路徑相對於 `experiments/v2.5/`；分析腳本在 `night/`、`posthoc/`。）

**比對結果**：見第 1.4 節，是在全新 clone 的目錄實際跑出來的輸出。

**這一層證明什麼、不證明什麼**：證明已 commit 的結果表，確實由已 commit 的每回合資料與腳本算出來。不證明每回合資料本身與原始 log 一致；原始 log 不公開，這部分只能在第 3 層，或向作者取得原始資料後驗證。

### 1.4 全新 clone 的實測輸出

2026-12-20，在暫存目錄 `git clone https://github.com/rennn0223/NavAgent`、`git checkout ui-chat`（30f4ec0）後執行。Python 3.14.6 與系統的 Python 3.12.3 各跑一次，兩次輸出逐字相同，結束碼都是 0。同一個 clone 的全部單元測試也通過（614 項）。

```text
$ python3 experiments/reproduce/recompute_from_csv.py
r19_si9            match 6
r19_real           match 6, needs raw logs 1
    per_call_latency_median_s: needs raw logs
r19_ref            match 4
r19_supp11         match 3
r20_bank12         match 9
r20_si4b           match 13, needs raw logs 2
    L4.G5: needs raw logs
    Lreal.G5: needs raw logs
r20_checkb         match 9
r21_bank12b        match 16
r22_clean_pairs    match 3
final_si110_rescore match 1
all recomputable keys match
```

### 1.5 已知會造成差異的因素

- Python 版本：中位數用 `statistics.median`，捨入用 `round`（銀行家捨入）。3.10 到 3.14 之間行為相同，本機用 3.12 與 3.14 跑過。
- CSV 欄位型別：讀回時依欄位名稱轉型（`recompute_from_csv.py` 的 STR/INT/FLOAT/BOOL）。如果以後的分析腳本新增欄位，要同步更新，否則會報 `unknown column`。

## 2. 離線測試（題庫最終測試集與口語句子）

### 2.1 需要的東西

- 硬體：能跑 35B（FP8）模型的 GPU。實驗用的是 DGX Spark（GB10，128 GB 統一記憶體），vLLM 設 `--gpu-memory-utilization 0.45`。
- 軟體：Docker 與 NVIDIA Container Toolkit；vLLM 容器 image `vllm/vllm-openai`，以 image id `sha256:94aeafe6…` 固定（nightly，vLLM `0.35.0rc1.dev807+gb94097132`）。
- 模型：`Qwen/Qwen4-35B-A3B-FP8`，Hugging Face revision `96ea0a8503cae69ab63ba4710bce595e50d2998e`。4B（`Qwen/Qwen3.5-4B`，revision `851bf6e8…`，啟動設定 `experiments/v2.5/fourb/LAUNCH_r20.md`）只用在第 20 輪。
- 場景物件清單 `objects.json`：評分時 find 要用。它是模擬器啟動時輸出的檔，**不在 repo 裡，也不公開**；用 repo 內的腳本從場景素材產生，步驟與核對用的 SHA-256 見第 4.1 節。

### 2.2 啟動設定

- 啟動腳本：`experiments/serving/qwen4-vllm.sh`（bd7909b）。內容是 `docker run`，參數依序如下：
  - `--max-model-len 32768`、`--kv-cache-dtype nvfp4`、`--attention-config.indexer_kv_dtype fp8`；
  - `--gpu-memory-utilization 0.45`、`--kv-cache-memory 12884901888`；
  - `--reasoning-parser qwen4`、`--max-num-seqs 4`、`--enable-prefix-caching`；
  - `--enable-auto-tool-choice --tool-call-parser qwen4`，`HF_HUB_OFFLINE=1`。
- 用戶端（`navagent/llm.py`）：temperature 0.7、top_p 0.8、top_k 20、min_p 0、presence_penalty 1.5、max_tokens 512；thinking 關（`chat_template_kwargs.enable_thinking=false`）；JSON 模式。只讀 `content`，不讀推理內容。

### 2.3 步驟

```bash
bash experiments/serving/qwen4-vllm.sh      # 會啟動服務：在自己的機器上執行，掛載路徑請改成自己的 HF 快取
OBJ=<模擬器輸出的 objects.json>
E=http://127.0.0.1:8001/v1; M=Qwen/Qwen4-35B-A3B-FP8

# 最終測試集（967 題）
python3 experiments/v2.5/si_offline.py send --tasks experiments/tasks/tasks_bank_v25_test.json --objects $OBJ \
    --endpoint $E --model $M --out OUT_35B.jsonl --final-test
python3 experiments/v2.5/si_offline.py keyword --tasks experiments/tasks/tasks_bank_v25_test.json --out KW.jsonl
python3 experiments/v2.5/si_offline.py score --tasks experiments/tasks/tasks_bank_v25_test.json --objects $OBJ \
    --runs 35B=OUT_35B.jsonl keyword=KW.jsonl --out SCORE.json

# 口語句子（19 句 × 3 起點 × 3 次；中英各一）
cd experiments/v2.5/colloquial
python3 colloquial.py send --system si --lang zh --objects $OBJ --endpoint $E --model $M --out zh_si.jsonl
python3 colloquial.py send --system mt --lang zh --objects $OBJ --endpoint $E --model $M --out zh_mt.jsonl
python3 colloquial.py keyword --lang zh --objects $OBJ --out zh_kw.jsonl
#   英文：--lang en，同上
python3 colloquial.py score --objects $OBJ --runs zh:si=zh_si.jsonl zh:mt=zh_mt.jsonl zh:kw=zh_kw.jsonl \
    en:si=en_si.jsonl en:mt=en_mt.jsonl en:kw=en_kw.jsonl --out score.json
```

注意：`si_offline.py --final-test` 與 `colloquial.py send` 有「只跑一次」的保護：同一個輸出檔已有完整結果時會拒絕再送。重現時請把輸出寫到新的檔名。`colloquial.py` 也會檢查句子、答案與預測檔的 SHA-256。

### 2.4 預期輸出

| 結果 | 原始數字 | 出處 |
|---|---|---|
| 最終測試集 35B | 963/967 正確（99.59%），每次呼叫牆鐘中位數 1.80 s | `RESULTS_final_test.md` §2 |
| 最終測試集關鍵字規則 | 958/967（不呼叫模型，應完全相同） | 同上 |
| 口語句子中文，送出正確目標 | 單次意圖 131、多輪第一輪 128、規則 99（各 /171） | `colloquial/RESULTS_colloquial.md` |
| 口語句子英文（翻譯版） | 124、115、63 | 同上 |

關鍵字規則與評分是確定性的，應該逐題相同。模型輸出不會逐題相同（見 2.5），請比較總數，並和原始結果的重複一致率（口語句子每格 /57）一起看。

### 2.5 已知會造成差異的因素

- 取樣：temperature 0.7，沒有固定 seed，所以每次輸出不同。原始結果本身也是單次執行。
- vLLM 版本與 image：用的是 nightly image，以 id 固定；換版本可能改變 JSON 模式、chat template 與 reasoning parser 的行為。
- GPU 與 KV cache 格式：`nvfp4` KV cache 與 FP8 權重依賴硬體支援；換 GPU 可能無法使用相同設定，或數值略有不同。
- 延遲：牆鐘延遲取決於硬體與同時負載。原始結果是在模擬器同時運轉時量的（第 20 輪起）。
- `objects.json` 的物件摘要要和第 4.1 節的 `0cbab509…` 相同；場景素材版本不同，物件 id 或位置會變，評分就會不同。

### 2.6 模型輸出無法逐字重現

所有模型呼叫的取樣設定：

- temperature 0.7、top_p 0.8、top_k 20（`navagent/llm.py` 的 `DEFAULT_SAMPLING`）；
- 請求內容沒有 `seed`，也沒有固定 vLLM 的亂數種子。

所以同一個 prompt 重送一次，回覆可能不同。第 2、3 層重跑時，每一題、每一回合的模型輸出都**無法逐字重現**，逐題的對錯也可能不同。

另外兩點：

- 即使把 temperature 設成 0，vLLM 的批次與 GPU 數值運算也不保證逐位元相同（推論，沒有實測）。
- `run_m1.py --target-latency-dist` 的人為延遲抽樣有自己的 seed，記在 manifest 裡。那個 seed 只管延遲，不管模型輸出。

不受影響的結論：

- **第 1 層全部**：結果表由已 commit 的每回合資料算出，不重新呼叫模型（第 1.3 節）。
- **關鍵字規則**：最終測試集 958/967、口語句子規則 99 與 63（/171）。不呼叫模型，應逐題相同；口語句子的規則組重複一致 57/57。
- **評分與判定方式**：成功半徑、答案集、預測命中的判定規則都是確定性的。已記錄的回合重新計分，結果相同。
- **不經模型的導航探測**：接近點探測、Q1–Q6 純導航探測、環境檢查 a–g。它們不受取樣影響，但受模擬器與物理的變異影響（第 3.5 節）。

受影響、只能比總數與比例的結論：

- 最終測試集 35B 的 963/967；
- 各模擬題組的成功數與「決定相同的比例」，例如 bank12b 的 28/30；
- 口語句子的模型組。

比較時請同時看原始結果的重複一致率。例如口語句子每格 /57：中文單次意圖 54/57、多輪 54/57；英文 55/57、53/57（`colloquial/RESULTS_colloquial.md`）。

最終測試集每題只跑一次，沒有重複一致率可以參照。

## 3. 完整模擬

### 3.1 需要的東西

- 硬體：能跑 Isaac Sim 的 NVIDIA GPU；模型服務另外需要 GPU 記憶體（原始實驗兩者共用一台 DGX Spark）。
- Isaac Sim **6.2.0-rc.14**（kit 110.4.0；本機安裝目錄名稱是 `isaacsim-5.1.0`，但版本是 6.2.0-rc.14）。
- ROS 2 **Jazzy**（apt 安裝），含 Nav2 **1.3.14**（`ros-jazzy-nav2-*` 1.3.14-1noble.20261109；2026-12-12 實驗開始前安裝，之後沒有升級，dpkg 紀錄可查）。`install.sh --with-ros` 與 `navagent-doctor --ros` 會比對這個版本。
- `IsaacSim-ros_workspaces`（NVIDIA，commit `f215318`）的 `jazzy_ws`，提供 `carter_navigation` 套件；Nav2 啟動檔會 source 它。
- 場景：`USD/NavAgent.usd`（SHA-256 `97b6b73a…`，在 repo 裡）。它以 payload 載入 NVIDIA 素材 `Isaac/6.2/Isaac/Environments/Office/office.usd`（Isaac Sim 範例「ROS2 > Navigation > Multiple Robots > Office Scene」），機器人是 Nova Carter（`carter1`）。這些素材從 NVIDIA 的素材伺服器下載，**不在 repo 裡**。
- 模型服務：同第 2 層。

### 3.2 設定檔與指紋

| 項目 | 檔案 | SHA-256 或指紋 |
|---|---|---|
| Nav2 參數檔 | `navagent/config/nav2_carter1.yaml` | `93b2bd3e…` |
| Nav2 執行中參數（22 個節點） | 由 `run_m1.py` 在每輪 manifest 匯出 | 指紋 `43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936` |
| Nav2 啟動檔 | `navagent/config/carter1_nav.launch.xml` | `d5113d1b…` |
| 車體啟動檔 | `navagent/config/carter1_robot_v1.4.launch.xml` | `58851fa9…` |
| 靜態地圖、keepout | `navagent/config/maps/office_v1.3.yaml`、`keepout_v1.1.yaml` | `22ff682e…`、`a13e3efa…` |
| 模擬器程式、啟動腳本 | `scripts/navagent_sim.py`、`scripts/navagent_stack.sh` | `b83abd91…`、`c78fdf66…` |

完整清單見 `experiments/FREEZE.md` 第 1 節，題組與預測檔見 `experiments/FREEZE.sha256`（`sha256sum -c experiments/FREEZE.sha256`）。

### 3.3 步驟

```bash
# 1. 模擬器與 Nav2（兩個 tmux 視窗；navagent_stack.sh 用 env -i 的乾淨環境啟動兩者）
scripts/navagent_stack.sh <io 目錄> --camera 480x640 --contacts
#    等同於：
#    ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir <io> --camera 480x640 --contacts
#    source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash \
#        && ros2 launch navagent/config/carter1_nav.launch.xml

# 2. 開跑前的檢查 a–g（experiments/v2.3/env_v1.8/RESTART_CHECK.md）
# 3. 回合（系統 python，source Jazzy）；各輪的完整參數寫在該輪的 PREDICTIONS 與 night/chain_*.sh
source /opt/ros/jazzy/setup.bash
/usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir <io> --tasks <題組> --memory-version v2.1 \
    --toolset m1n --find-ref committed --mode single-intent --strategy S1g ...
```

開跑前的檢查 a–g（`experiments/v2.3/env_v1.8/RESTART_CHECK.md`）：
- a. 掃描涵蓋 360°、訂閱者正確、執行中參數指紋等於 `43d7473e…`（22 個節點）；
- b. 碰撞體清單；
- c. 撞牆測試；
- d. 後方標記；
- e/f. costmap 區塊和參考值比對；
- g. info-desk 與 sofa-from-c2 各開兩次 Nav2。

`run_m1.py` 也會自己檢查：工作樹必須乾淨；地圖必須和 Nav2 發布的一致；keepout 濾鏡必須生效；掃描必須涵蓋 360°；每回合前做 Nav2 健康檢查；推測規則檔與記憶樓層規則的 SHA-256 必須相符。任何一項不符就拒絕執行。

### 3.4 預期輸出

每輪的回合數與結果見 `experiments/FREEZE.md` 第 4 節與 `experiments/v2.5/SUMMARY_P4.md`。重現時，請用第 1 層的分析腳本處理新的原始 log，再和已 commit 的結果表比較。

### 3.5 已知會造成差異的因素

- 模擬器即時率：模型呼叫期間模擬器只跑到約 0.19 倍速（`RESULTS_r19.md` §4.1，事後分析），所以模擬時鐘上的時間取決於機器效能。
- 模型輸出的隨機性（同 2.5）。
- 物理與碰撞：素材或 Isaac Sim 版本不同，接觸與 STUCK 會改變。過門的長路線本來就會碰門框（`CONDITIONS.md`「導航層已知限制」）。
- AMCL 初始化與重置收斂（`converge-sim`）；Nav2 參數必須以指紋確認，不能只看參數檔。
- 原始實驗只有一台機器，沒有跨機器的變異資料。

## 4. 不在 repo 裡、需另外取得的東西

| 東西 | 為什麼不在 repo | 怎麼取得 |
|---|---|---|
| 原始回合 log（`runs/`、`experiments/*/runs/`） | 原始實驗 log 不推送到公開 repo（專案規則） | 向作者索取 |
| 場景物件清單 `objects.json` | 不公開（使用者決定，2026-12-20） | 用 repo 內的腳本從場景素材產生，見第 4.1 節 |
| NVIDIA 場景與機器人素材（Office、Nova Carter） | NVIDIA 素材，從其素材伺服器載入 | 安裝 Isaac Sim 6.2 後由素材伺服器下載 |
| Isaac Sim 6.2.0-rc.14 | NVIDIA 軟體 | NVIDIA 官方發布管道 |
| `IsaacSim-ros_workspaces`（`f215318`） | 外部 repo | NVIDIA 的 GitHub |
| 模型權重（35B、4B） | 檔案大，另有授權 | Hugging Face，指定 revision |
| vLLM 容器 image（`sha256:94aeafe6…`） | 外部 image | Docker Hub `vllm/vllm-openai`（nightly） |

### 4.1 產生場景物件清單 `objects.json` 並核對

這份清單不公開，改由使用者自己產生。產生的程式在 repo 裡：`scripts/navagent_sim.py` 的 `dump_objects`（blob `75b3dd52…`，最後修改 baecb06），標籤規則是 `navagent/labels.py` 的 `label_of`（557f867 之後沒有改過）。它走訪場景 `/World/office/` 底下的每個 prim，有標籤就記下 id、標籤、prim 路徑與世界座標的 XY 外框和 Z 範圍。

**這一步要開模擬器**（不需要 Nav2，也不需要模型）。本次只寫步驟，沒有執行；作者機器上的檔是 2026-12-17 模擬器啟動時輸出的。

需要的東西：第 3.1 節的 Isaac Sim 6.2.0-rc.14，以及能連到 NVIDIA 素材伺服器（場景 `USD/NavAgent.usd` 從那裡載入 `Assets/Isaac/6.2/Isaac/Environments/Office/office.usd` 與 Nova Carter）。

```bash
cd NavAgent
mkdir -p /tmp/navagent_io
~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir /tmp/navagent_io
#   等終端出現這一行（約 1–3 分鐘）：
#   [navagent_sim] objects: 1100
#   然後按 Ctrl-C 關掉模擬器；清單已寫在 /tmp/navagent_io/objects.json
python3 experiments/reproduce/objects_digest.py /tmp/navagent_io/objects.json
```

核對值（`experiments/reproduce/objects_digest.py` 內也寫了這三個值）：

| 項目 | 值 | 說明 |
|---|---|---|
| 物件數 | 1100 | |
| 物件摘要（`objects` 陣列） | `0cbab509646ad5460b80a608ec19f3ba3b88507370e3b9d7cf9b3470aaf5852a` | **在別台機器上要比對的是這一個** |
| 整個檔 | `9b7ec2ec9769f4c19fe853cfc118cdbe121f6ae30415201fc4c17c957788eb58` | 實驗紀錄裡寫的是這個；檔裡的 `scene` 欄位是場景檔的絕對路徑，放在別的目錄就一定不同 |

物件摘要相同時，腳本輸出 `same as the experiments` 並以 0 結束；不同時以 1 結束。

已知的差異來源：
- 素材伺服器上的 Office 場景若更新，物件 id、數量或外框都可能改變。
- Isaac Sim 版本不同時，外框計算（`UsdGeom.BBoxCache`）可能有細微差異，座標四捨五入到 0.001 m 後仍可能不同。
- 在作者機器上，12-13 到 12-18 之間多次重啟模擬器都得到同一個整檔摘要（`experiments/visibility/visibility.json`、`experiments/tasks/tasks_bank12b_v25.json` 記錄的都是 `9b7ec2ec…`）；換機器後是否相同**尚未驗證**。

## 5. 使用測試版軟體、未來可能無法取得同版

- **Isaac Sim 6.2.0-rc.14**：release candidate（測試版），正式版可能改變物理、感測器或素材。
- **Isaac 6.2 素材**：場景素材從 NVIDIA 的素材伺服器線上載入。路徑帶版本（`Assets/Isaac/6.2/...`），伺服器可能撤下或改動。
- **vLLM nightly**（`0.35.0rc1.dev807+gb94097132`）：開發版。nightly tag 會一直被覆蓋，只能用 image id 取得同版，前提是那個 image 還留在 registry 上。
- **`Qwen/Qwen4-35B-A3B-FP8`**：以 revision 固定。模型 repo 如果被改為私有或刪除，就無法取得。
- **`--reasoning-parser qwen4`、`--kv-cache-dtype nvfp4`** 等參數只有特定版本的 vLLM 才支援。

## 6. 驗證狀態（誠實聲明）

- 第 1 層：2026-12-20 在同一台機器的全新 clone 目錄實際跑過（第 1.4 節）。這不是第二台機器，但只用到 repo 內容與 Python。
- 第 2 層、第 3 層：**尚未在第二台機器上驗證**。所有數字都來自同一台 DGX Spark。本檔的步驟是依原始執行紀錄整理的，沒有照著本檔從頭重做過。
