[English](README.md) | 繁體中文

# NavAgent

讓 LLM 驅動的移動機器人在模型思考時先行移動，並只詢問模型一次，同時檢驗機器人前往的目標與不加速時相同。

## 這是什麼

NavAgent 把控制分成兩層：慢層由 LLM 選目標（去哪個物件、要不要問使用者），快層由 [Nav2](https://nav2.org/) 開車。兩層之間是 `navagent/` 的執行框架：每個目標送給 Nav2 前先經確定性驗證；可以在模型回答前先往可能的目標開；可以把模型的一次回答展開成整個任務的步驟（單次意圖模式）；並判斷機器人是否已到達。全部在 Isaac Sim 中執行（Office 場景、Carter 機器人）；物件位置取自模擬器的物件清單（oracle 記憶），不是相機感知。**目前只有模擬結果，實車實驗尚未進行。** 這是一份碩士論文（撰寫中）的系統。

## 主要結果

四組是「多輪或單次意圖」×「等待模型或推測先行（先開車）」。L 是每次模型呼叫加上的延遲，單位為模擬秒。模型未特別註明時為 Qwen4-35B-A3B-FP8（「35B」）。時間是模擬秒的中位數。

| 結果 | 數值 | 出處 |
|---|---|---|
| 回合時間 ≥ 輪數 × L | v2.3：324/324 回合；si9：216/216 回合 | [v2.3/RESULTS_V23.md](experiments/v2.3/RESULTS_V23.md)（「§2 structural」列；逐回合資料在 [results/v23.json](experiments/v2.3/results/v23.json)）、[v2.5/RESULTS_r19.md](experiments/v2.5/RESULTS_r19.md) 第 3 節 D8 |
| 四組比較，L = 4（si9，每組 27 回合） | 單次＋推測 13.2 s、單次＋等待 17.1 s、多輪＋推測 20.8 s、多輪＋等待 25.15 s | [v2.5/RESULTS_r19.md](experiments/v2.5/RESULTS_r19.md) 第 3 節 |
| 四組比較，L = 8 | 17.05 s、21.1 s、32.85 s、37.15 s（順序同上） | 同上，第 3 節 |
| 目標序列與「多輪＋等待」相同 | 其他三組各為 L = 4 時 27/27、L = 8 時 27/27 | 同上，第 3 節 D2 |
| 新題目（bank12b）：第一個目標相同 | 兩組都送出目標的 85 對中 85/85 | [v2.5/RESULTS_r21.md](experiments/v2.5/RESULTS_r21.md) 第 3.1 節 |
| 4B 模型（Qwen3.5-4B）單次意圖：成功數 | L = 4 時 27/27；不加延遲時 27/27 | [v2.5/RESULTS_r20.md](experiments/v2.5/RESULTS_r20.md) 第 4 節 |
| 口語句子：送出正確目標（/171） | 中文：35B 單次意圖 131、35B 多輪第一輪 128、關鍵字規則 99；英文翻譯版：124、115、63 | [v2.5/colloquial/RESULTS_colloquial.md](experiments/v2.5/colloquial/RESULTS_colloquial.md) 第 2 節 |

限制：單一場景、單一機器人、只有模擬。指令提到系統不認得的物件時，單次意圖模式不會反問，而是拒答或送出猜測的目標（[RESULTS_colloquial.md](experiments/v2.5/colloquial/RESULTS_colloquial.md) 第 6 節）。論文各列證據與各自的限制見 [v2.5/SUMMARY_P4.md](experiments/v2.5/SUMMARY_P4.md)。

## 試用：對話展示版（`navagent-chat`，不需要模擬器與 ROS）

一行指令能裝到的：`navagent-chat`（打字對話，內建 mock 後端：一間假想的 16 m × 10 m 房間、計時模擬行駛）與 `navagent-doctor`（環境檢查）。只用 Python 3.10+ 標準函式庫。

一行指令裝不了的：Isaac Sim、場景與機器人素材、ROS 2／Nav2、大模型與其權重。要接真的模擬器，請照 [REPRODUCE.md](REPRODUCE.md) 另外準備。不接模型也能試：`--model rules` 用實驗的關鍵字規則找目標（規則模式，不是語言模型）。要接語言模型時，需要一個相容 OpenAI 格式的端點（本機 vLLM、Ollama 或雲端服務都可以）；金鑰只從環境變數讀（預設變數名 `NAVAGENT_API_KEY`）。

四種寫法（都綁定版本標籤 `navagent-2.5.3`）：

```bash
# a. pipx 一行：pipx 自己管理虛擬環境；需要先有 pipx 與 git
pipx install "git+https://github.com/rennn0223/NavAgent@navagent-2.5.3"

# b. curl 下載後直接執行：install.sh 建立 ~/.local/share/navagent/venv，連結 ~/.local/bin 下的兩個命令
curl -fsSL https://raw.githubusercontent.com/rennn0223/NavAgent/navagent-2.5.3/install.sh | bash

# c. 先下載、檢視內容、再執行（建議初次使用者用這個）
curl -fsSLO https://raw.githubusercontent.com/rennn0223/NavAgent/navagent-2.5.3/install.sh
less install.sh
bash install.sh --dry-run      # 只列出要做的事與安裝位置
bash install.sh

# d. uv 一行：uv 自己管理環境，需要時自行下載一份 Python 3.12；需要先有 uv 與 git
uv tool install --python 3.12 "git+https://github.com/rennn0223/NavAgent@navagent-2.5.3"
```

選用（中文使用者）：模型有時會用簡體字回答。裝了選用套件 [OpenCC](https://github.com/BYVoid/OpenCC)（固定 1.4.2 版，Apache-2.0，查字典轉換、不連網）之後，你用中文輸入時，畫面上的模型反問會轉成台灣用語的繁體字；英文輸入照原樣顯示；對話紀錄保留模型原文。這是唯一的第三方套件，預設不安裝：`pipx install "navagent[zh] @ git+https://github.com/rennn0223/NavAgent@navagent-2.5.3"`；用 install.sh 安裝的，執行 `navagent-doctor` 會印出要執行的那一行（`<venv>/bin/python -m pip install OpenCC==1.4.2`）。沒裝也能正常使用，只是文字維持模型原樣。

差別：a 需要 pipx 與 git，移除用 `pipx uninstall navagent`。b、c 需要 `curl`，以及 Python 3.10 以上（含 venv 模組）或 uv 兩者之一，移除用 `bash install.sh --uninstall`。b 是把網路上的腳本直接交給 shell 執行，執行前看不到內容，只會在開始前印出計畫。c 先讓你讀過腳本。d 需要 uv 與 git，移除用 `uv tool uninstall navagent`（uv 下載的 Python 會留著，要移除請執行 `uv python uninstall 3.12`）。a 與 d 也會一併裝上 v1 的命令 `ros2-agent`。

**系統的 Python 太舊時**（例如 macOS 內建的 3.9），`install.sh` 不會只看 `python3` 就停下，而是依序採用第一個可用的：`--python PATH`（必須是 3.10 以上，否則直接結束）；PATH 上的 `python3`、`python3.13`、`python3.12`、`python3.11`、`python3.10`；PATH 上有 [uv](https://docs.astral.sh/uv/) 時，uv 已經有的 3.10 以上 Python（`uv python find`）；最後仍是透過 uv，由 uv 下載一份獨立的 Python 3.12。下載列為計畫的第 0 步，`--dry-run` 一定不會執行；真正安裝時，要在你確認之後、建立環境之前才下載。它放在 uv 自己的資料夾，不用 sudo，也不動系統的 Python；`install.sh --uninstall` 不會移除它，要移除請執行 `uv python uninstall 3.12`。計畫的第一行會寫出 Python 的來源。`--no-uv` 會關掉這兩個 uv 步驟。沒有可用的 Python 也沒有 uv 時，腳本以結束代碼 1 結束，說明找到的 `python3` 是哪一個，並給兩條路：裝好 uv 後重跑，或自行安裝 Python 3.10 以上再用 `--python` 指定。腳本不會替你安裝 uv 或 Python。

`install.sh` 不用 sudo、不改系統套件、不下載模型權重、不啟動任何服務、不收集使用資料。其他選項：`--prefix`、`--bin-dir`、`--yes`、`--python`、`--no-uv`、`--with-ros`（只檢查 ROS 2 Jazzy 與 Nav2，不安裝）、`--uninstall`。支援 Linux。命令所在的資料夾（`~/.local/bin`）不在 PATH 上時，腳本最後會依你的 shell（zsh 或 bash）印出兩行：一行讓目前這個終端機馬上能用，一行讓之後開的終端機也能用。腳本本身不會修改 shell 的設定檔。

macOS：**已驗證**（2026-12-20，使用者在自己的 MacBook 上實測）。驗證條件：macOS 26.6（組建 25G72）、Apple 晶片（arm64）、Homebrew 安裝的 uv、系統內建的 Python 3.9；用寫法 c 的 `install.sh`（2.5.2 與 2.5.3 兩版；先 dry-run 再安裝，由 uv 下載 Python 3.12），再跑 `navagent-doctor --model rules` 與規則模式對話（`--backend mock --model rules`），包含行駛中的 `/stop`。內建的 `/usr/bin/python3` 是 3.9，版本不夠，所以請先裝 uv（`brew install uv`，或官方安裝指令 `curl -LsSf https://astral.sh/uv/install.sh | sh`），再用寫法 c（先 `--dry-run`）。**macOS 上尚未驗證：** Intel Mac、寫法 a（pipx）、寫法 d（uv tool）、接語言模型。

裝好之後，先用規則模式試（不需要任何模型服務）：

```bash
navagent-doctor --model rules
navagent-chat --backend mock --model rules        # 規則模式：每次回應都標示「規則模式，不是語言模型」
```

規則模式只認得類別關鍵字（沙發、桌子、飲水機……），「我要喝水」這類句子會回「規則模式聽不懂這句話；接上語言模型後可以處理」，不會亂猜。要接語言模型：

```bash
navagent-doctor --endpoint <相容 OpenAI 的網址> --model <模型名稱>
navagent-chat --backend mock --endpoint <網址> --model <模型名稱>                     # 本機 vLLM（與實驗相同的請求格式）
navagent-chat --backend mock --endpoint <網址> --model <模型名稱> --api-style openai  # 其他相容 OpenAI 的服務
```

**模型在另一台機器上**（例如你已經能用 SSH 登入的 GPU 主機）：讓那台的模型服務只聽它自己的 `127.0.0.1`，你的電腦再透過 SSH 通道連過去。

```bash
# 終端機 1（你的電腦）：把本機 8001 埠轉到主機自己的 127.0.0.1:8001（-N：不在遠端執行指令）
ssh -N -L 8001:127.0.0.1:8001 <帳號>@<主機>
# 終端機 2（你的電腦）：端點現在就在本機
navagent-doctor --endpoint http://127.0.0.1:8001/v1 --model <模型名稱>
navagent-chat --backend mock --endpoint http://127.0.0.1:8001/v1 --model <模型名稱>
```

為什麼用通道、不直接開埠：vLLM 這類相容 OpenAI 的服務通常沒有自己的登入機制，連得到那個埠的人就能用模型。走通道時，埠不會暴露在網路上，不用改防火牆，傳輸有加密，只有能用 SSH 登入的人才進得來；關掉那個 `ssh` 指令，連線就斷了。你電腦上的 8001 埠若已被占用，換一個本機埠即可（`-L 18001:127.0.0.1:8001`，端點改成 `http://127.0.0.1:18001/v1`）。`<模型名稱>` 是服務在 `/v1/models` 列出的 `id`，`navagent-doctor` 也會顯示。

使用說明與操作畫面見 [navagent/README.md](navagent/README.md#chat-front-end-navagent-chat)。

## 重現與論文版本

**論文實驗對應的版本：** 標籤 [`sim-freeze-2026-12-18`](https://github.com/rennn0223/NavAgent/tree/sim-freeze-2026-12-18)（模擬在 2026-12-18 凍結，環境 v1.8；見 [experiments/FREEZE.md](experiments/FREEZE.md)）。它包含所有模擬結果，以及這些結果用到的題組、預測與評分規則；每一輪實際執行的 commit 另記在該輪的 manifest。此標籤之後只有離線分析（標明事後分析），以及口語句子的離線測試（句子與答案另外凍結在 commit 0d3ecc2）。

- [REPRODUCE.md](REPRODUCE.md)：由已 commit 的資料重算結果、重跑離線測試，或重建完整模擬。
- [experiments/README.md](experiments/README.md)：論文章節與命題對應到哪個資料夾、哪份預測檔與結果檔。
- [docs/TOOL_OUTPUT_AUDIT.md](docs/TOOL_OUTPUT_AUDIT.md)：哪些工具輸出隨機器人位置或時間變動，以及等待與推測先行時的差異。

## 方法的可信度

每一輪的預測都在第一個回合前 commit 並記錄 SHA-256；之後的修正另寫勘誤檔，不改原檔。沒命中的預測和命中的一起公開（例如 [RESULTS_r19.md](experiments/v2.5/RESULTS_r19.md) 中 L = 8 的 D6）。第 19–22 輪的逐回合資料已在 repo 中，結果表只用 Python 就能重算（[REPRODUCE.md](REPRODUCE.md) 第 1 節）；原始回合 log 不公開，最終測試集與口語句子的評分另需模擬器的物件清單。

## Repo 結構

| 路徑 | 內容 |
|---|---|
| `navagent/` | v2 系統：Agent 迴圈與工具、目標驗證、Nav2 轉接、對話前端 |
| `experiments/` | runner、題組、預測、結果（[索引](experiments/README.md)） |
| `scripts/`、`USD/` | Isaac Sim 腳本（模擬器、感知）與場景檔 |
| `tests/` | 單元測試（只用 fake，不呼叫模型、ROS 2 或模擬器） |
| `docs/` | v2 規則（[RULES_v2.md](docs/RULES_v2.md)）、稽核、提案；v1 文件在 `docs/v1/` |
| `install.sh` | 對話展示版的安裝腳本 |
| `ros2_agent/`、`data/` | v1 僅預覽 POC 與其評測集（凍結） |

## 舊版 v1（`ros2_agent/`）

本 repo 最初是僅預覽的 POC：自然語言 → 單次模型決策 → 確定性驗證 → ROS 2 指令預覽；所有指令都不執行。v1 已凍結，說明、用法與固定評測見 [docs/v1/README.md](docs/v1/README.md)；規範見 [docs/v1/SPEC.md](docs/v1/SPEC.md)，審查紀錄見 [docs/reviews/](docs/reviews/) 與 [docs/v1/CODE_REVIEW.md](docs/v1/CODE_REVIEW.md)。v2 之前的純視覺逐步導航實驗在 [experiments/vision_nav/](experiments/vision_nav/README.md)。

## 授權

本專案採用 [MIT License](LICENSE)。
