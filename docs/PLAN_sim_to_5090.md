# 規劃：模擬器搬到 5090（環境版本 v2.0）

2026-12-13 草稿。**延後到使用者回國後**（2026-12-13 決定：之後的實驗先全部在 DGX 單機做）。§2 的四個決定先不做，也不執行任何步驟。
分工（模擬器、Nav2、runner 在 5090，Spark 只跑 LLM，跨機只有 HTTP）已經使用者同意。

**目的**：LLM 獨佔 DGX Spark（GB10），模擬器改在 RTX 5090 上跑，消除 GPU 爭用。B-3a 量到：LLM 生成時，模擬速度從 0.72× 掉到 0.18×；同一個 Qwen4 在任務中比單獨量時慢 1.5–1.8 倍。
**範圍**：一次環境版本變更，把三件事併在一起，只重跑一次基準線：

1. 模擬器搬到 5090；
2. Isaac Sim 5.1.0 → 6.2.0（使用者升級）；
3. 修正電梯廳地圖。

> 使用者的原要求有六項，對照在本檔最後的 §9。

## 1. 架構：只有 LLM 跨機（建議）

| 機器 | 執行 |
|---|---|
| **5090** | Isaac Sim 6.2.0（headless）、Nav2（Jazzy）、runner（`run_m1.py`、`run_m3.py`）、感知 worker、resmon |
| **DGX Spark** | 只有 vLLM（`qwen4-vllm`，以及 B-3b 的 4B／27B 測試容器）、resmon |

**理由**

- 模擬器和 runner 之間的檔案協定（`gt_pose.json`、`reset.json`、`objects.json`、`frames/`）留在同一台機器，不必改程式。
- DDS（光達、TF、clock、cmd_vel）也留在同一台，避免跨機 DDS 的探索、頻寬、QoS 和 `use_sim_time` 問題。
- 跨機只剩 LLM 的 HTTP 請求。端點已經是單一設定（`NAVAGENT_LLM_ENDPOINT`），每次請求由哪個模型回答也已經記在 Log。
- 所有時間指標都在 5090 上量，用同一個時鐘，不需要跨機對時。只有 Spark 上的 resmon 要和回合時間對齊，需要兩台都開 NTP 或 chrony（見 §5）。

**另一種做法**（不建議）：模擬器在 5090，Nav2 和 runner 留在 Spark。這要跨機 DDS，加上用網路檔案系統共享 io-dir。光達和 TF 的延遲會混進導航行為，也多一個變因。

## 2. 需要使用者決定或提供的事

1. **vLLM 對內網開放**（你之前說「到時候再問我」）。現在就是那個時候：
   - 做法：`qwen4-vllm` 改為綁定內網介面，或保留 127.0.0.1 再用防火牆只放行 5090 的位址。
   - vLLM 沒有驗證機制，所以必須限制來源位址。
   - 這會改服務設定，會照「停容器前先存設定並 commit、改完跑一題 L1 確認」的規則做。
2. **5090 的網路位置**：
   - 和 Spark 是否在同一個區域網路，還是要經過 ZeroTier？
   - 這決定每次 LLM 呼叫多出多少網路延遲（§4 會量）。
3. **5090 的存取**：
   - 我能不能用 SSH 操作 5090？
   - 作業系統和 ROS 2 Jazzy 是否已安裝？
   - 如果不能，安裝和建置步驟由你執行，我提供指令。
4. **Spark 上的 Isaac Sim 5.1.0 保留**：當作回退和對照用。建議保留，搬完不刪。
5. **重跑哪些基準線**：見 §6，建議清單請你確認。

## 3. 搬遷步驟（核可後才做）

**3.1 5090 準備**（Isaac Sim 6.2.0 由使用者升級）

- 安裝 ROS 2 Jazzy（不寫進 `.bashrc`，比照 Spark），建置 `IsaacSim-ros_workspaces/jazzy_ws`，checkout NavAgent 的 `v2.1-nav-fixes` 分支。
- 記錄版本：驅動、CUDA、Isaac Sim build、Jazzy 套件版本、Nav2 版本。

**3.2 模擬腳本相容性**

- 用 6.2.0 跑 `scripts/navagent_sim.py --list-graphs`，檢查三件事：
  - ROS 2 bridge 擴充名稱（`isaacsim.ros2.bridge`）；
  - carter1 的 OmniGraph 路徑；
  - 光達與 TF 的 topic 名稱。
- 如果 API 有改，只改到能跑為止，不改行為。改動列進 CONDITIONS。

**3.3 場景一致性檢查**（搬之前在 Spark、搬之後在 5090，各跑一次，結果並列）

- `objects.json` 的物件 id、類別、位置、框，逐項比對。容差 1 cm，超過就列出來。
- 固定幾個起點，各錄一份光達掃描（`scan_record.py`）。用 `scan_overlay.py` 和地圖比對，看兩版的掃描是否一致。
- 檢查車子動力學：同一組 cmd_vel，比較 5 s 內的位移與轉角。
- 量模擬速度：閒置時、Nav2 開車時。

**3.4 電梯廳地圖修正**：**已改為在 DGX 單機上先做**（使用者 2026-12-13 決定），成為環境 v1.3，不併入 v2.0。下面保留原規劃，供參考。

- 依據：B-3a 第 5 節的掃描疊圖（`experiments/v2.1_stage2/scan_overlay_lobby.png`）。
- **補牆**：x ≈ −15.3、y −5 ～ −1 的牆，場景有、地圖沒有。
- **縮小佔據區**：x −16 ～ −15、y −9.3 ～ −6 那塊，地圖比實際大約 0.3–0.5 m。
- **方法**：
  - 從場景的 USD 幾何取這兩處的真實邊界（`scripts/usd_landmarks.py` 的做法）。
  - 原本的 stock 地圖不動，複製一份進 repo，成為 `navagent/config/maps/office_v2.0.{pgm,yaml}`，只改這兩處。
  - keepout 遮罩比照 v1.1 的規則重新產生（`make_keepout.py`）。
  - 規則和 v1.1 keepout 相同：地圖標錯 → 修正，記為環境新版本。
- **驗證**：在 5090 的 6.2.0 場景重錄電梯廳掃描，比較修正前後的疊圖殘差：
  - 「與地圖相符」的光束比例（目前 65.5%）應該上升；
  - info-desk 路段 AMCL 的朝向誤差（目前最多 16–17°）應該下降。
  - 這兩項我先寫預測再量。
- 只改這兩處，地圖其他地方不動。

**3.5 跨機 LLM 連線**（需要 §2 第 1 項核可）

- 在 5090 設定 `NAVAGENT_LLM_ENDPOINT` 指向 Spark。
- 量網路來回時間：空請求 100 次，取中位數與 p95。
- 用 B-3a 的重播（`bench_llm.py`，47 個 prompt）從 5090 送到 Spark，和 B-3a 在本機量的 TTFT、完成時間並列，差值就是網路延遲。
- 健康檢查加一項「LLM 端點可連線，且回答的模型和設定相符」。失敗就停止整個 run，比照 Nav2 健康檢查。這是 runner 檢查，不是實驗條件，會附回歸測試。

**3.6 環境版本 v2.0 寫進 CONDITIONS.md**

- 機器配置；
- Isaac Sim 6.2.0 build；
- 地圖與 keepout 的檔名和雜湊；
- 相容性改動；
- 一致性檢查的結果；
- 網路延遲。

每輪 manifest 都要記錄環境版本與主機名稱。主機名稱只寫在本機 Log，不推上 repo。

## 4. 預測（量測前寫下，核可後另外 commit）

依 `docs/MODEL_PREDICTION.md` 第 3、4 段，在沒有 GPU 爭用的情況下：

- Qwen4 每次呼叫 ≈ 1.1–1.3 s，加上網路延遲；v1.2 任務中是 1.6–2.1 s。
- oracle 的停車占比約 0.28，等 LLM 占比約 0.15；v1.2 是 0.34 / 0.22。

這是 C 軸預測鏈第一次在任務層有沒受爭用污染的驗證。

## 5. 量測與記錄

- **resmon**：兩台各跑一份，記錄 GPU、記憶體和程序。兩台的時鐘用 chrony 對齊，記錄偏差。
- **雙時間**：照現行規則，模擬時間與牆鐘時間都算，並附平均模擬速度。預期模擬速度會比 0.57 高很多，這本身就是搬遷是否成功的指標之一。
- **暖機**：每次重啟 vLLM 後，先送 5 個請求並丟棄結果（CONDITIONS.md）。

## 6. 重跑的基準線（建議，請確認）

| 項目 | 內容 | 理由 |
|---|---|---|
| M1 oracle | L1 × 3 次（18 回合），Qwen4 | 對照 v1.2 的 `20261212T180114Z_3d70ad97` |
| 相機記憶重建 | 6.2.0 重新巡一次（`tour_m2.py`），離線偵測重建記憶 | 渲染器版本變了，舊記憶不能沿用 |
| M2 相機 | L1 × 3 次，Qwen4 | 對照 v1.2 的 `20261212T181443Z_f75bff51` |
| 人工延遲（選做） | 先導的 0/2/4/8 s 重跑一次 | 確認停車占比的公式在新環境仍成立 |
| B-3b | 4B、27B、Qwen4 跑 L1，預測先 commit | 原定計畫 |

v1.2 的結果保留，不和 v2.0 合併計算。v2.0 和 v1.2 的差異來自三件事同時改變：機器、Isaac Sim 版本、地圖。報告會明說這一點，不歸因到單一因素。

## 7. 風險

- **Isaac Sim 6.2.0 的物理、光達模型或渲染改變**：可能影響導航成功率，和地圖修正的效果混在一起。§3.3 的一致性檢查用來先抓出明顯差異；如果差太多，先回報再決定。
- **網路延遲或斷線**：健康檢查會擋下來。網路延遲會照實算進 LLM 延遲，這也是 C 軸配置的一部分（遠端推論）。
- **5090 只有 32 GB VRAM**：Isaac Sim 加感知 worker 應該夠。如果感知的 VLM 偵測要在本機跑，可能不夠，那就讓偵測也走 Spark 的端點。
- **回退**：Spark 上的 5.1.0 環境和 v1.2 設定都保留，可以隨時回到 v1.2 重跑。

## 8. 不做

- 不改 AMCL 參數（包括光達最大距離）。
- 不改 Nav2 參數。
- 不改任務集和成功半徑。
- 不實作任何移動策略（等使用者看完 `docs/PROPOSAL_latency_axis.md`）。
- 不改 vLLM 的 prefix caching 設定。

## 9. 原要求六項對照（使用者 2026-12-13 提供）

### 9.1 哪些程序放哪台，各自的啟動方式怎麼改

| 程序 | 機器 | 現在的啟動方式（Spark） | 改成 |
|---|---|---|---|
| Isaac Sim（`navagent_sim.py`） | 5090 | `scripts/navagent_stack.sh` 的 `sim` tmux，`~/isaacsim-5.1.0/python.sh` | 同一個腳本；Isaac Sim 路徑改成參數或環境變數 `ISAACSIM_DIR`（預設不變），指向 6.2.0 |
| Nav2（`carter1_nav.launch.xml`） | 5090 | 同一腳本的 `nav` tmux | 不變；5090 上要有 `jazzy_ws` |
| 感知 worker（`navagent_perception.py`） | 5090 | 同一腳本的 `perc` tmux | 不變；VLM 偵測走 `NAVAGENT_LLM_ENDPOINT` 連到 Spark |
| runner（`run_m1.py`、`run_m3.py`、`tour_m2.py`） | 5090 | 手動執行 | 不變；先設 `NAVAGENT_LLM_ENDPOINT=http://<spark 內網位址>:8001/v1`（位址不寫進 repo） |
| resmon | 兩台都跑 | runner 自動啟動（本機） | 5090 照舊；Spark 另外手動啟動一份，寫到 Spark 的本機檔案，事後合併 |
| vLLM（`qwen4-vllm`） | Spark | `experiments/serving/qwen4-vllm.sh` | 只改監聽位址或防火牆（§2 第 1 項，需核可） |
| 健康檢查 | 5090（runner 內） | 只檢查 Nav2 | 加一項：LLM 端點可連線，且回答的模型和設定相符 |

`navagent_stack.sh` 只需要把 Isaac Sim 路徑參數化，其他不變。

### 9.2 ROS 2 跨機通訊設定（只在之後真的要跨 DDS 時用）

建議的分工不跨 DDS。如果之後要（例如實體車的感知在另一台），設定如下：

- 兩台用相同的 `ROS_DOMAIN_ID`，不要用 0，避免和同網段的其他 ROS 系統互相干擾。`ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET`。
- 如果要經過 ZeroTier（沒有多播），兩種做法：
  - Fast DDS discovery server：一台跑 `fastdds discovery`，兩台都設 `ROS_DISCOVERY_SERVER`；
  - 或 CycloneDDS 設定 unicast peers（`CYCLONEDDS_URI` 列出對方位址）。
  - 兩台必須用同一種 RMW（`RMW_IMPLEMENTATION`）。Isaac Sim 內建的 bridge 用自己附帶的 Jazzy 函式庫，要確認它支援所選的 RMW。
- QoS：光達和影像用 best effort，`/clock`、TF、action 用 reliable。跨機時，`/clock` 的延遲會直接影響 `use_sim_time` 的節點，要量 `/clock` 的到達延遲。
- 防火牆開放 DDS 埠（Fast DDS 預設 UDP 7400 起）。
- 跨 DDS 會改變導航迴路的時序，屬於實驗條件改變，需要核可並記成新環境版本。

### 9.3 影像頻寬估算，以及不夠時的選項

**估算**（未壓縮）：

| 資料 | 計算 | 頻寬 |
|---|---|---|
| RGB 480×640，2 Hz（現行 `--frame-period 0.5` 模擬秒；模擬 0.6× 時約 1.2 Hz 實際） | 921.6 kB × 2 | 1.8 MB/s（約 15 Mbit/s） |
| Depth float32 480×640，2 Hz | 1.23 MB × 2 | 2.5 MB/s（約 20 Mbit/s） |
| 光達（現行 2D scan，約 360 點，10–20 Hz） | 約 3 kB × 20 | < 0.1 MB/s |
| 送給 VLM 的影像（JPEG/base64，每次決策或偵測一張） | 約 50–150 kB／次 | 依呼叫頻率，< 1 MB/s |

- **建議分工下**：只有送給 VLM 的影像跨機（HTTP，在 base64 JSON 裡），1 Gbit 區網綽綽有餘。經過 ZeroTier 跨國就要量，這會直接加到每次偵測的延遲。
- **跨 DDS 的情況**：RGB 加 depth 約 35 Mbit/s，區網可以，跨國的 ZeroTier 可能不夠。

**不夠時的選項，以及會不會改到實驗條件**

| 選項 | 改到實驗條件？ | 說明 |
|---|---|---|
| 無損壓縮（PNG、zstd depth） | 否 | 內容不變，只多了 CPU 時間；延遲要量 |
| 送給 VLM 的影像改用有損 JPEG（品質變動） | **是**（感知條件） | 偵測結果可能改變；現行做法若已是 JPEG，只有改品質才算 |
| 降解析度 | **是**（感知條件） | 偵測距離和小物件的召回率會變 |
| 降頻率（`--frame-period` 加大） | **是**（感知條件） | 記憶更新變慢，會影響 M3 的結果；M1 oracle 不受影響 |
| 只傳 RGB、depth 在 5090 端先轉成 3D 點 | 否，前提是轉換結果相同 | 需要改程式和驗證 |

### 9.4 兩台的時鐘同步，以及延遲追蹤用哪個時鐘

- **同步**：兩台都跑 chrony，同步到同一個上層來源；或讓 5090 直接同步到 Spark。記錄 `chronyc tracking` 的偏差，預期區網 < 1 ms，ZeroTier 跨國可能到數 ms。
- **延遲追蹤用哪個時鐘**：
  - **決策延遲**（送出、第一個 token、完成、放行）：一律用 runner 所在機器（5090）的時鐘量。全在一台機器上，不受同步誤差影響。目前的 `t_send`、`t_done` 就是這樣量的。
  - **模擬時間**：用模擬器的 `/clock`，也在 5090，跨機不影響。目標延遲模式也是用它。
  - **伺服器端時間**（vLLM 的排隊、預填、解碼，看 vLLM 的 `/metrics` 或 log）：用 Spark 的時鐘，只拿來看「時間長短」，不和 5090 的時間戳相減。
  - **resmon**：兩台各自的時間戳；合併時用 chrony 量到的偏差修正，並在報告裡寫出偏差。
- 跨機時，「網路往返」從 5090 端量，等於「5090 量到的總延遲 − Spark 端 vLLM 自己記錄的處理時間」。

### 9.5 5090 需要安裝什麼（需要 sudo 的標 ★）

| 項目 | sudo | 備註 |
|---|---|---|
| NVIDIA 驅動（支援 RTX 5090 與 Isaac Sim 6.2.0 的版本） | ★ | 使用者升級 Isaac Sim 時一併確認 |
| Isaac Sim 6.2.0 | — | 使用者安裝；放在家目錄就不需要 sudo |
| ROS 2 Jazzy（apt：`ros-jazzy-desktop` 或 `ros-base`，加上 `navigation2`、`nav2-bringup`、`slam-toolbox` 不需要） | ★ | 加 apt 來源與 key 也要 sudo。不寫進 `.bashrc` |
| `python3-colcon-common-extensions`、`rosdep` | ★ | 建置 `IsaacSim-ros_workspaces/jazzy_ws` 用；`rosdep init` 要 sudo |
| `IsaacSim-ros_workspaces` 的 clone 與 `colcon build` | — | 家目錄 |
| chrony | ★ | 時鐘同步（§9.4） |
| tmux、git、curl | ★（若未裝） | |
| NavAgent repo | — | `git clone`，checkout `v2.1-nav-fixes` |
| Python 套件 | — | 核心只用標準函式庫；分析腳本的 numpy 用 Isaac Sim 內建的 python，或 venv |
| 防火牆設定（如果要跨 DDS，或 5090 也要被連線） | ★ | 建議分工下 5090 只往外連，不需要開埠 |
| （Spark 端）防火牆只放行 5090 到 8001 埠 | ★ | §2 第 1 項，需核可 |

### 9.6 搬遷前後的結果能不能比較

- **不能直接合併。** 搬遷同時改了機器、Isaac Sim 版本（5.1.0 → 6.2.0）和 GPU 爭用，所以 v2.0 是新的環境版本，結果和 v1.x 分開報告。
- **可以比較、也應該比較的部分**：
  1. **目標延遲模式下的停車占比與成功率**：v1.x 單機用模擬時鐘控制延遲，v2.0 跨機時 LLM 不受爭用。用同樣的目標 L 各跑一次，比較停車占比。差異小，代表單機的模擬時鐘控制是有效的近似；差異大，就要回頭標記單機結果的限制。這是跨機驗證的主要目的。
  2. **場景一致性**（§3.3）：物件、光達、動力學。只有通過這一步，任務層的差異才可能歸因到延遲，而不是環境。
  3. **預測鏈**：`docs/MODEL_PREDICTION.md` 的第 3 段（呼叫耗時）在 v2.0 不受爭用，才是乾淨的驗證；v1.x 只能用目標延遲模式繞過。
- **處理方式**：
  - 每個 manifest 都記環境版本，報告的表格按版本分欄，不混算信賴區間。
  - v1.x 的時間類結論都附註「單機、模擬速度不固定、模擬時鐘延遲控制」。
  - v2.0 重跑同一組（相同任務、seed、目標 L）作為對照。
