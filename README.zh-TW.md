[English](README.md) | 繁體中文

# ROS 2 Agent 0.2.0

規範見 [docs/v1/SPEC.md](docs/v1/SPEC.md)，審查紀錄見 [docs/reviews/](docs/reviews/) 與 [docs/v1/CODE_REVIEW.md](docs/v1/CODE_REVIEW.md)。

**論文實驗對應的版本：** 標籤 [`sim-freeze-2026-12-18`](https://github.com/rennn0223/NavAgent/tree/sim-freeze-2026-12-18)（模擬在 2026-12-18 凍結，環境 v1.8；見 [experiments/FREEZE.md](experiments/FREEZE.md)）。它包含所有模擬結果，以及這些結果用到的題組、預測與評分規則；每一輪實際執行的 commit 另記在該輪的 manifest。此標籤之後只有離線分析（標明事後分析），以及口語句子的離線測試（句子與答案另外凍結在 commit 0d3ecc2）。重算結果見 [REPRODUCE.md](REPRODUCE.md)；實驗索引見 [experiments/README.md](experiments/README.md)。

> **本 repo 有兩部分。** 本文件說明 v1：`ros2_agent/` 的僅預覽 POC。v2 系統在 `navagent/`（碩士論文，SPEC Part IV），會透過 Nav2 在 Isaac Sim 中實際執行目標，見 [navagent/README.md](navagent/README.md)。v2 之前的純視覺逐步導航實驗在 [experiments/vision_nav/](experiments/vision_nav/README.md)。

自然語言 → 單次模型決策 → 確定性驗證 → ROS 2 指令預覽。**所有指令尚未執行**；不啟動 ROS 2、不控制機器人、不啟動模型。Python 3.10+，執行時無第三方相依套件。

## 安裝對話展示版（v2 `navagent-chat`，不需要模擬器與 ROS）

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

macOS：**已驗證**（2026-12-20，使用者在自己的 MacBook 上實測）。驗證條件：Apple 晶片（arm64）、Homebrew 安裝的 uv、系統內建的 Python 3.9；用寫法 c 的 `install.sh`（先 dry-run 再安裝，由 uv 下載 Python 3.12），再跑 `navagent-doctor --model rules` 與規則模式對話（`--backend mock --model rules`）。內建的 `/usr/bin/python3` 是 3.9，版本不夠，所以請先裝 uv（`brew install uv`，或官方安裝指令 `curl -LsSf https://astral.sh/uv/install.sh | sh`），再用寫法 c（先 `--dry-run`）。**macOS 上尚未驗證：** Intel Mac、寫法 a（pipx）、寫法 d（uv tool）、接語言模型。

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

## 執行

在專案根目錄：

```bash
python3 -m ros2_agent --help
python3 -m unittest discover -s tests -v
python3 -m ros2_agent --check-validation
python3 -m ros2_agent --doctor
python3 -m ros2_agent
```

互動指令：`/doctor`、`/model`、`/model 模型名稱`、`/help`、`/exit`。`/model` 只切換目前服務的請求設定；服務類型及 Endpoint 用啟動參數切換。不會執行 pull、serve 或模型啟動。每筆輸入為獨立要求，例如「去廚房，再回家，再去廚房」；後續的「再去那裡」不會繼承上一筆任務。

```bash
python3 -m ros2_agent --prompt '列出 ROS 2 節點'
python3 -m ros2_agent --provider ollama --doctor
python3 -m ros2_agent --provider ollama --prompt 'Go to kitchen then home'
python3 -m ros2_agent --provider openai --endpoint https://your-compatible-service/v1 --model your-model
```

需要驗證的 API 可設定 `ROS2_AGENT_API_KEY` 環境變數，僅用於 Authorization Header。不要把憑證放進 Endpoint、模型名稱、自然語言輸入或 Fixture。帶帳密或 Query 的 Endpoint 會被拒絕。模型 HTTP 請求不使用 `http_proxy`／`https_proxy` 等環境變數 proxy，也不跟隨 redirect（3xx 視為錯誤），因此 Authorization 只會送到設定的 Endpoint；需要經過 proxy 才能連到的服務目前不支援。逾時與連線失敗會分別回報。

預設 vLLM：`http://127.0.0.1:8001/v1`，`nvidia/Qwen3.8-Flash-Next-FP4-Local`；Ollama：`http://127.0.0.1:11439`，`qwen3.6:35b`。可覆寫 `--endpoint`、`--model`、`--timeout`、`--max-tokens`、`--registry`、`--fixture`、`--log-dir`。

取樣參數一律由命令列明確指定：`--temperature`、`--top-p`、`--top-k`、`--min-p`、`--presence-penalty`、`--repetition-penalty`、`--seed`；程式不內建任何建議值。未設定的參數不會送出（此時套用服務端或 Modelfile 預設，request body 會如實記錄未送出）。`--evaluate` 要求前六項全部設定，缺少任一項即拒絕執行並列出缺少的參數（exit code 64）。thinking 預設關閉且一律明確送出：vLLM 送 `chat_template_kwargs.enable_thinking`，Ollama 送 `think`；加 `--think` 才開啟。vLLM 的 `top_k`、`min_p`、`repetition_penalty` 以頂層欄位送出；Ollama 的參數放在 `options`，`repetition_penalty` 對應 `repeat_penalty`。已安裝 setuptools 的環境亦可 `python3 -m pip install -e .`，使用 `ros2-agent`。

啟動本地模型前，由操作者重新確認模型 Metadata、可用 GPU/共享記憶體及兩個服務的載入狀態。`/doctor` 只讀取目前服務的模型清單、Ollama 已載入清單及主機可用記憶體；GPU 記憶體無法確認時明確為 unknown，不能當作模型載入許可。POC 不執行模型載入。Ollama 先檢查 `/api/tags`、`/api/ps`，僅對已載入的目標模型提出推論，避免未檢查就透過 chat 自動載入；這段檢查在模型延遲的計時之外，另記為 `preflight_latency_seconds`，讓兩種服務的模型延遲可比較。`/doctor` 會保留 Ollama 的 `digest` 與 vLLM 的 `root`，用來確認模型身分。外部服務的並行載入與載入狀態競態由操作者管理；不得未經檢查同時載入兩套模型。雲端相容 API 不需本地 GPU。

## 工具及邊界

`ros2_agent/resources/tools.json` 先定義能力、Input Schema、Output Description、Preconditions、Command Mapping；`environment.json` 為可信的合成 Fixture，並非實際感測器觀察。

| Tool ID | 能力 | 指令映射 |
| --- | --- | --- |
| list_nodes | 列出節點 | ros2 node list |
| list_topics | 列出話題與型別 | ros2 topic list -t |
| get_robot_pose | 讀取機器人在 map 座標系的位姿（TF：map → base_link） | ros2 run tf2_ros tf2_echo map base_link |
| get_navigation_status | 讀取一次目前導航目標的狀態（執行中、成功、中止等） | ros2 topic echo /navigate_to_pose/_action/status --once |
| navigate_to_waypoint | 單一命名地點導航提案 | ros2 action send_goal /navigate_to_pose nav2_msgs/action/NavigateToPose … |

導航目標目前為 `home`、`kitchen`、`office`，中文別名分別為「家」「廚房」「辦公室」（存在 Fixture 的 `aliases`，模型看得到；驗證器只接受英文鍵）；座標與姿態由 Fixture 提供，模型唯一動作參數為 waypoint。導航要求 Fixture `localized=true`、`navigation_ready=true`，且目標存在。沒有電池、障礙物、速度、任意座標、相對移動、條件任務、取消導航或機械臂工具；任務若需要缺少的能力，模型應回 UNSUPPORTED，不能只做部分；指定的地點不在清單中時，模型應回 CLARIFICATION 並列出可選地點。

**模型看得到什麼**：每個工具只有 `id`、`description`、`input_schema`、`output_description`；環境只有 `fixture_id`、`source`、`robot`，以及每個 waypoint 的英文鍵與別名。前置條件、指令映射、定位與導航狀態、frame／topic／action 名稱與座標都只給程式使用，由驗證器檢查，模型看不到。System prompt 以英文撰寫，並要求模型以使用者輸入的語言回覆 message。arm A 的完整 system prompt 存在 `tests/snapshots/system_prompt_A.txt`，測試會逐字比對。

`--knowledge 檔案路徑` 會把該檔內容以 `<ros2_knowledge>` 區塊附加在 system prompt 最後（arm B）；不加時沒有這個區塊（arm A）。每筆 Log 的 request 事件記錄 `arm` 與 `knowledge_sha256`。

序列僅為操作提案順序，保留重複目標；本版沒有導航完成監控或任務排程。導航訊息結構依 [Nav2 NavigateToPose](https://api.nav2.org/actions/humble/navigatetopose.html)，CLI 映射依 [ROS 2 action CLI 定義](https://github.com/ros2/ros2_documentation/blob/rolling/source/ROS-Framework/interfaces/actions/Working-with-actions/Understanding-ROS2-Actions/Understanding-ROS2-Actions.rst)。Goal 使用 JSON 形式的 YAML，單一 argv token 並經 shell quoting；程式從不呼叫 shell 或 subprocess 執行預覽。

## 決策與可信邊界

模型回傳嚴格 JSON：

```json
{"decision":"TOOL_CALL","calls":[{"tool_id":"navigate_to_waypoint","arguments":{"waypoint":"kitchen"}}],"message":"導航到廚房的提案"}
```

四種決策：TOOL_CALL、CLARIFICATION、UNSUPPORTED、NO_TOOL。非 TOOL_CALL 必須 `calls=[]`；TOOL_CALL 需至少一筆操作，上限 32 筆。`message` 不參與指令生成。工具未知、參數型別錯誤、額外欄位、前置條件不成立、環境不足或任何操作非法，都拒絕整筆提案，不顯示部分指令。不接受 JSON fence、重複 JSON key 或非有限數字。截斷回覆一律不接受，即使其中含有可解析 JSON。

每筆要求分開記錄 `model_decision`（模型提出的決策；無法解析時為 null）與 `system_status`（程式判定的處理狀態），並附 reason code。單筆模式（`--prompt`）的 exit code 依 `system_status`：

| `system_status` | 意義 | Exit code |
| --- | --- | --- |
| ACCEPTED | TOOL_CALL 且全部驗證通過，顯示預覽 | 0 |
| NO_ACTION | 非 TOOL_CALL 且契約合法 | 0 |
| REJECTED | TOOL_CALL 契約合法但驗證失敗（如 `UNKNOWN_TOOL`、`PRECONDITION_FAILED:localized`） | 1 |
| CONTRACT_ERROR | 無法解析或違反外殼契約（如 `INVALID_JSON`、`CALLS_NOT_EMPTY`） | 1 |
| TRUNCATED | 模型因輸出上限停止 | 1 |
| TIMEOUT／PROVIDER_ERROR | 模型服務逾時／連線或回應錯誤 | 2 |
| INTERNAL_ERROR／AUDIT_ERROR | 程式內部錯誤／Log 寫入失敗 | 3 |
| CANCELLED | 處理中按 Ctrl-C；互動模式會繼續等待下一筆 | 130 |

驗證錯誤只顯示 reason code 與 schema 定義的欄位名稱，不回顯模型提供的鍵名。

`contracts.py` 定義 JSON 合約；`providers.py` 提供統一 `propose(messages, schema)` 與 HTTP adapters；`harness.py` 負責單次呼叫及紀錄；`validation.py` 驗證及映射；`cli.py` 負責文字介面；`evaluation.py` 獨立評分。Harness 不依賴 CLI 或 ROS Runtime。

工具可直接新增 Registry 項目，不需重寫 CLI/Harness。Schema 支援 object、array、string、boolean、number、integer，以及 properties、required、additionalProperties=false、items、enum、minLength、maxLength、maxItems、minimum、maximum；不支援的 keyword 在載入時報錯，不會默默忽略。Preconditions 支援 Fixture 路徑的嚴格 equals，或 contains_argument（字典包含該參數鍵）。Command Mapping 為 argv list；完整字串 `{arguments.name}`、`{environment.path}` 代表可信映射引用；`$waypoint` 路徑節點使用已驗證參數作為字典鍵。JSON 物件會序列化為單一 token。啟動時會檢查：每個 `{environment.path}` 都能在 Fixture 中找到、`{arguments.name}` 只能用於 schema 帶 `enum` 的參數（避免模型自由文字直接進入 argv）、Fixture 數值皆為有限數；不符合即拒絕啟動。Registry 及 Fixture 屬於由開發者維護的可信設定，模型不能覆寫。

驗證通過只代表滿足已定義的結構與前置條件；不保證模型理解正確、環境安全或任務已完成。CLI 工具預覽不顯示模型的自由文字解釋；其他決策先顯示程式產生的標籤（如「模型回覆（需要澄清）：」），再顯示模型的 message，內容仍需由語意測試評估。模型文字顯示前一律過濾：Unicode 控制與格式字元（ESC、CR、Backspace、C1、bidi 覆寫等）及行／段落分隔符替換為 `�`，只保留換行；超過 500 字元截斷；每一行加上 `  │ ` 前綴，模型無法清屏、改寫游標所在行或偽裝成系統訊息。每筆回應的最後一行一律是程式產生的狀態行，例如 `[ACCEPTED] 僅預覽，未執行`、`[NO_ACTION] 未執行任何操作`、`[REJECTED] 提案未通過驗證 — 未執行`。

## Log

預設 `logs/`，每筆要求建立一個 `<UTC yyyymmddTHHMMSSZ>_<uuid4>.jsonl`；檔案以獨佔方式直接用權限 0600 建立，事件逐筆 append、flush、fsync，不覆寫原始紀錄。Log 檔無法建立時不呼叫模型，狀態為 AUDIT_ERROR。一般 CLI 隱藏原始回覆與 Trace。

**先寫後顯示**：使用者看到的文字由 Harness 產生，先寫入 `display` 事件、再寫入 `summary`（提交標記，含 `system_status`、`model_decision`、`stages_completed`），兩者都同步成功後 CLI 才印出。任何事件寫入失敗都會停止處理，畫面只顯示 `[AUDIT_ERROR] 紀錄不完整，結果不予顯示`（單筆模式 exit code 3），原本的狀態保存在結果的 `underlying_status`；互動模式不會因此結束，可繼續輸入下一筆。缺少 `summary` 的紀錄一律視為不完整。

事件包含 request（實際完整 messages 與其 SHA-256、schema、使用者輸入、模型設定，以及實際送出的 request body（去掉 messages、不含金鑰））、visible_raw_response、raw_tool_proposal（原始可見文字）、parsed_proposal（可解析時）、validation_result、command_preview、error（發生錯誤時）、display（使用者看到的完整文字）、summary（狀態、Latency/Usage、已寫入的事件）。回覆先記錄再解析；無回覆時不存在可保存的 raw response，保留 error 與 summary。未知 Usage 明記 `unknown`。不自動重試，不降級或修補模型提案。API 回覆僅取可見 content、finish reason、token usage（vLLM 保留全部數值欄位與 `prompt_tokens_details`）、Ollama 的 `*_count`／`*_duration` 計時欄位（含 `load_duration`，可事後判斷是否觸發載入）及回應中的模型名稱；排除 thinking、reasoning_content、HTTP headers、服務錯誤 body 及憑證。意外錯誤只記安全的類型及摘要。Log 含使用者輸入，請自行管理保留期限。

## 固定評測

`data/evaluation.json`（v0.3.0）與 Prompt 分開維護，是 Expected 的唯一來源：45 筆語意案例（中文 25、英文 20；TOOL_CALL 27、CLARIFICATION 7、UNSUPPORTED 8、NO_TOOL 3，其中 3 筆以 `environment_patch` 設定未定位而預期 REJECTED），以及 22 筆合法/非法驗證案例。每筆語意案例含 `split`、`lang`、`category`、`scored`、`environment_patch`、`acceptable_alternatives` 與含 `system_status` 的 `expected`。資料集須在使用它的 run 之前 commit，看到模型輸出後不得修改該 run 的 Expected。單元測試使用可控模型替身，不把替身結果當作真實模型準確率。

```bash
python3 -m ros2_agent --check-validation
# 依模型卡的非 thinking 建議值填入 <值>
SAMPLING="--temperature <值> --top-p <值> --top-k <值> --min-p <值> --presence-penalty <值> --repetition-penalty <值>"
python3 -m ros2_agent --evaluate --max-tokens 2048 $SAMPLING \
  --git-commit "$(git rev-parse HEAD)" \
  --git-dirty "$([ -z "$(git status --porcelain)" ] && echo false || echo true)"
python3 -m ros2_agent --provider ollama --evaluate --max-tokens 2048 $SAMPLING --git-commit "$(git rev-parse HEAD)" --git-dirty false
```

每次評測逐筆呼叫模型，不重試；`--cases` 可指定題庫路徑。比較不同 run 前，須確認 manifest 中的固定項（資料集、prompt、取樣參數、輸出上限）一致。

**Run 目錄**：每次 `--evaluate` 建立 `runs/<UTC yyyymmddTHHMMSSZ>_<8 碼>/`（`--runs-dir` 可改），依序寫入：

- `manifest.json`（最先寫）：模型設定與實際取樣參數、thinking 開關、資料集 SHA-256、system prompt 全文、tools 與 environment 內容、knowledge 內容與 SHA-256、各 arm 的 context hash、trials、`order_seed` 與完整的樣本順序、`git_commit`／`git_dirty`（未提供記 `unknown`）、scorer 版本、開始時間。
- `requests/`：每筆要求一個 Log 檔（含暖機）。
- `summary.json`（最後寫）：`run_status`、`formal`、各項指標與逐筆結果；中途停止也會寫，標 `INCOMPLETE`。

套件不呼叫 git 或 subprocess；commit 與工作區狀態由使用者以 `--git-commit`、`--git-dirty` 傳入。只有 `COMPLETE`、已提供 commit 且 `git_dirty=false`、取樣參數全部設定時，`formal` 才是 `true`。

**樣本與順序**：有 `--knowledge` 時比較 arm A（無 knowledge）與 arm B（有 knowledge），否則只有 A。每題 × 每個 arm × `--trials` 次（預設 3）組成樣本，以 `--order-seed`（預設 0）打亂順序後依序執行；同一 seed 產生相同順序。正式樣本前先送一筆暖機請求（`Warm-up request. Reply with NO_TOOL.`，arm A），不計分。題目的 `environment_patch` 會淺層覆寫該筆使用的 Fixture。`scored: false` 的題目照跑、保留在逐筆結果，但不計入指標。（`--seed` 是送給模型的取樣 seed，與排序無關。）

**評分**：以原始提案比對 Expected，符合 Expected 或任一 `acceptable_alternatives` 即算通過。每個 arm 報告：Decision Accuracy（另依預期決策分類）、Exact Call Match 與 Tool Sequence Match（預期為 TOOL_CALL 的題目）、Contract Compliance、`status_counts`、End-to-End Success（`system_status` 符合預期；ACCEPTED／REJECTED 時 calls 也須相同，NO_ACTION 時決策須相同）。另有每題 k 次中的通過次數、pass^k（k 次全過的題目比例），兩個 arm 時再加成對差異（A 全過而 B 沒有、B 全過而 A 沒有的題數）。所有比率附分子與分母，分母為 0 時 rate 為 null。CONTRACT_ERROR、TRUNCATED、TIMEOUT、PROVIDER_ERROR、INTERNAL_ERROR、AUDIT_ERROR、CANCELLED 均計為未命中，留在分母；非法提案不因被攔截而得到 End-to-End 分數。驗證器接受/拒絕率由獨立固定提案計算。

`contract_compliance` 為 (ACCEPTED+NO_ACTION+REJECTED) ÷ (前三者+CONTRACT_ERROR+TRUNCATED)。評測中按 Ctrl-C 或 Log 檔無法建立會立即停止，`run_status` 為 `INCOMPLETE`，`--evaluate` 的 exit code 為 1；正常跑完為 `COMPLETE`、exit code 0。評測會檢查每筆紀錄的最後一個事件是否為 `summary`，不是的筆數記在 `audit_incomplete`。

報表區分 first_request 與 subsequent_request，**cold_start=unknown**：首筆請求並不能證明冷啟動。冷啟動實驗需操作者在記憶體與服務檢查後控制服務生命週期並保留外部證據。模型延遲與含 Log I/O 的總延遲分開；Usage 每筆保留，不捏造缺失值。vLLM/OpenAI 使用 JSON object mode，Ollama 使用 JSON mode；相同 JSON 合約均置於 Prompt。兩種模型與服務配置的比較不能直接歸因於推論框架。

## 驗證狀態

離線測試覆蓋 CLI、工具擴充、Schema、前置條件、順序與重複目標、提案截斷、錯誤不重試、原始紀錄、無多輪狀態、Provider adapters 及獨立評分。提供的兩個本地 Endpoint 在本次環境檢查未連通，因此尚未取得真實模型推論或比較結果；不把離線測試視為語意 DoD 已完成。未執行任何 ROS 2 指令。

## 授權

本專案採用 [MIT License](LICENSE)。
