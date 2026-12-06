# ROS 2 Agent POC — 最終審查（建構程式視角）

- 審查日期：2026-12-01
- 審查範圍：規格本文 + 附錄 A（Perplexity 審查）。**未讀原始碼**。
- 配套檔案：`SPEC.md`（整合後規格 v1.0，可直接取代現行版本）

標記說明：

| 標記 | 意義 |
|---|---|
| 【規格】 | 由規格文字本身即可推出 |
| 【實測】 | 已在 Python 3.13 本機重現（腳本見附錄 R1） |
| 【文件】 | 已對照官方或原始來源 |
| 【待檢查】 | 需對照實際程式碼確認，不可當作已確認漏洞 |
| 【建議】 | 審查者意見 |

---

## 0. 結論

研究方向、POC 範圍、「模型提出／程式放行／系統顯示」三層分離都是對的，不需要重新設計。

真正的問題是：**這份規格還不能讓實作者「照著寫出唯一正確的程式」**。以下四件事沒定，真實模型數據一跑就無法公平比較：

1. 系統處理狀態從未完整列舉，架構圖還把 Decision Type 和處理狀態混在同一層。
2. 前置條件政策未定；而 Perplexity 的候選政策會讓 17.1 反事實測試失去「測模型」的能力。
3. Prompt 組裝沒有被定義成可比對的純函數，Raw 組與 Harness 組是否「只差一個變數」無法驗證。
4. 預期答案有兩個來源（`data/evaluation.json` 與人工表格），遲早漂移。

Perplexity 附錄大致可信，但有三處建議推翻或修改：waypoint enum 不該列 P0；「message 與 calls 不一致時標記」無法確定性實作；前置條件「兩種答案都算對」會削弱指標。

另外實測確認三個規格未提及的工程風險：環境變數 proxy 會攔截 `127.0.0.1` 流量、`json.loads` 的 `parse_constant` 擋不住 `1e999`、Ollama 模型自帶取樣參數預設值。

---

## 1. 已確認的設計問題

### C1. Decision Type 與 System Status 混層【規格】

第 4 節架構圖的驗證輸出列了 Accepted / Rejected / Clarification / Unsupported / No Tool：前兩個是程式狀態，後三個是模型決策。5.3 自己要求兩者分開，但全文沒有完整的 System Status 列舉，也沒有 Exit Code 對照；AUDIT_ERROR、ERROR、TRUNCATED 散落在 13.5、15.1、15.5。

後果：實作者會各自發明狀態名稱與優先順序，評測報表的分母無法對齊。

→ 修正見 SPEC §6（狀態模型、優先序、Exit Code）。

### C2. 前置條件政策決定了 17.1 能測到什麼【規格】

Perplexity 候選政策：前置條件不滿足時模型仍輸出 TOOL_CALL，由驗證器以 `PRECONDITION_FAILED` 拒絕。政策本身合理，但若採用，Environment A／B／C 的「模型期望輸出」完全相同，17.1 宣稱的「檢查模型是否真正使用 Environment Context」就不成立——只測得到驗證器。而「模型主動澄清也列入可接受集合」會讓同一題有兩個正確答案，指標分不出模型有沒有讀環境。

建議（SPEC §4.2）：**把 Fixture 拆成兩層**。

| 層 | 內容 | 誰使用 |
|---|---|---|
| `model_visible` | 機器人描述、waypoint ID 清單 | Prompt Builder |
| `program_only` | localized、navigation_ready、waypoint 座標、topic／action 名稱 | Validator、Command Mapper |

原則：**模型只看到產生合法參數所需的最小事實**；狀態由確定性程式檢查。

好處：

- 責任乾淨：確定性事實交給確定性程式，符合本專案「多一個判斷者就多一個誤攔來源」的教訓。
- 17.1 變誠實：A／B／C 測驗證器（系統層）；D（waypoint 不存在）與 17.2（改 waypoint 名）測模型 grounding（模型層）；改 topic／action 名稱測 Command Mapper。
- 「使用者聲稱已定位」衝突題自然成立：模型照常提案，驗證器以可信狀態拒絕。
- 「目前定位好了嗎？」「有沒有 /odom？」不會被模型直接從合成 Fixture 回答（那等於繞過工具、把合成資料當即時資料）。

代價：模型無法預先用自然語言說明「尚未定位」。但這句話由程式依拒絕原因產生更可信，而且符合 10.5「可信狀態由程式生成」。

### C3. 預期答案有兩個來源【規格】

第 14、15.5 節顯示 `data/evaluation.json` 已有 27 筆固定資料與評分；16.2、22 節又要求以 Markdown／CSV 人工記錄 Expected。兩份會漂移。

→ `data/evaluation.json` 為唯一 Expected 來源並於測試前 commit；人工紀錄只存「判定、失敗類別、備註」，以 `case_id` + `request_id` 連結。

### C4. RQ3 的「攔截能力」在後置驗證架構下近乎同義反覆【規格】

驗證規則由程式定義。驗證器正確時，對「已定義的違規」攔截率必然 100%；Replay 比較出來的「有／無驗證差異」其實就是模型的非法提案率。有資訊量的數字是：

1. 模型非法提案率（模型層）
2. 驗證器誤攔率（Harness 層；需人工確認提案本身正確）
3. 語意逃逸率：通過驗證但與 Expected 不符（驗證器的天花板）

→ RQ3 改寫為量測這三者（SPEC §1.3）。不得只報攔截率就宣稱「Harness 提升可靠性」。

### C5. 四組消融實際只需兩次推論【規格】（同意 Perplexity A2.1）

前提：Harness 不把驗證結果回饋給模型（無重試、無修補）——目前規格如此。C = A 的原始回覆 + 驗證器 Replay；D = B 的原始回覆 + Replay。若未來加入「驗證失敗後重試」，C 就成為真正的推論條件，需重跑。

### C6. 「message 與 calls 不一致時標記」無法確定性實作【規格】（修改 Perplexity A2.4）

判斷「message 說廚房、calls 是辦公室」需要語意理解，等於引入規格已排除的 Verifier。

→ TOOL_CALL 時 CLI **不顯示**模型 message，只顯示程式依 Registry 產生的工具名稱與指令預覽；message 只存在 Log。非 TOOL_CALL 時 message 就是內容本身，過濾後放在程式產生的固定標籤下，最後一行由程式輸出狀態。問題被消除，而不是被偵測。

### C7. HTTP 層：redirect 之外還有 proxy【實測】

- **Redirect**（重現規格 15.3）：預設 urllib 對 POST 收到跨主機 302 時改用 GET 並帶著原 `Authorization` 跟隨；測試中第二台主機收到 `Bearer SECRET`。改用「`redirect_request` 回傳 `None`」的 handler 後變成 `HTTPError 302`，第二台主機收不到任何請求。
- **Proxy（規格未提及）**：環境有 `http_proxy` 而未設 `no_proxy` 時，`urllib.request.proxy_bypass('127.0.0.1')` 回傳 `False`，即本機模型請求也會送往 proxy——`Authorization` 與完整 prompt 一起出去。實驗室與公司網路常設 proxy。
- 修正：一個專用 opener `build_opener(ProxyHandler({}), NoRedirect())` 同時解決兩者（附錄 R1）。【待檢查】providers.py 目前是否直接呼叫 `urlopen`。

### C8. 嚴格 JSON 的數值缺口【實測】【待檢查】

`parse_constant` 只攔得到 `NaN`／`Infinity` 字面值；`1e999` 會被解析成 `inf`，不經過 `parse_constant`。需同時提供 `parse_float` 檢查有限性。若 contracts.py 只用了 `parse_constant`，9.1「非標準數值常數」檢查有缺口。目前工具參數都是字串，影響小；加入數值參數後會成為真漏洞。

同時注意：驗證錯誤訊息不應回顯模型提供的欄位名稱或值（15.2 已觀察到）；以 reason code + call index 表達。

### C9. 「相同生成設定」不會自動成立【文件】

- Ollama 官方庫的 `qwen3.6:35b`（24 GB、標記 vision／tools／thinking）確實存在；同系列 `35b-a3b` 標籤頁列出 Modelfile 內建取樣預設（例：temperature 1、presence_penalty 1.5）。請求未顯式覆寫時就用這些值。實際值以 `/api/show` 回傳為準。
- 該系列預設開啟 thinking。Prompt-only JSON 搭配 thinking 時，若服務端沒有把推理分離到獨立欄位，`<think>…</think>` 會出現在 content，嚴格解析會整批失敗；推理也會耗用輸出 token 導致截斷。
- vLLM 新版可能也會套用模型自帶的 generation config 作為預設【待檢查實際版本】。
- vLLM 的受限解碼參數已從 `guided_json` 等舊欄位改為 `structured_outputs`；Ollama 以 `format` 接受 JSON Schema。兩者的受限解碼只在 P2 實驗使用。
- 有第三方報告指出 Ollama 的 `format` 與 `think` 同時使用時推理會被抑制【二手來源，需自行驗證】——P2 對照組要注意這個交互作用。

→ 每個請求顯式送出全部取樣參數（含 thinking 開關），Log 保存**實際送出的 request body**（去除金鑰），而非只存設定檔（SPEC §10）。

---

## 2. 尚未考慮的工程問題（依建構順序）

**M1 可信資源也要驗證。** `tools.json`／環境檔是「可信」不代表「正確」。啟動時檢查：tool_id 唯一、每個 argv 模板引用的欄位都存在、座標為有限數、waypoint ID 兩層一致、顯示文字無控制字元、schema 只使用驗證器支援的關鍵字子集（否則像 `pattern` 這類關鍵字會被靜默忽略，造成錯誤放行）。失敗即拒絕啟動。

**M2 模型字串永不進入 argv。** `waypoint` 只作 Fixture 查表鍵；指令中出現的是 Fixture 座標，不是模型字串。這是比 shell quoting 更強、而且可測的不變量：任何 ACCEPTED 預覽的 argv 都不得包含模型提供的字串。Goal 訊息以 `json.dumps` 產生（JSON 是 YAML 的子集，ros2 CLI 可解析），不得字串拼接。

**M3 兩個工具的語意未定【待檢查 tools.json】。**

- `get_robot_pose`：`/amcl_pose`（map frame，需定位）、`/odom`（odom frame，會漂移，不需定位），或 TF 查詢 map→base_link？三者前置條件不同。
- `get_navigation_status`：Nav2 lifecycle 是否 active，還是目前 goal 的 action status？

「查看導航狀態」「查看位置」的 Expected 都取決於此。每個工具的 argv 模板與前置條件必須寫死並綁定一個 ROS 2 發行版。查詢類工具不應設置會阻擋診斷的前置條件。

**M4 多操作的前置條件語意。** 所有 call 都對同一個初始 Fixture 快照檢查，不模擬狀態轉移（導航到廚房後 Fixture 的 pose 不會更新）。預覽是「依序意圖」，不是執行計畫。

**M5 Prompt 組裝是純函數。** `build_messages(bundle, arm, user_input) -> messages`：無 I/O、無時間戳、無隨機。Snapshot test 保證 A 組與 C 組 prompt 位元組完全相同、A 與 B 只差 knowledge 區塊。使用者文字只放 user role，不拼進 system。Log 存完整 messages 與 SHA-256。System prompt 文字放在 `resources/prompts/` 以便版本化。

**M6 Audit：先寫後顯示。**

- 每筆 JSONL 的最後一個事件 `final` 是提交標記；沒有 `final` 的紀錄一律視為不完整，事後可機械檢查。
- 使用者看到的任何文字，先寫入 `display` 事件並 fsync，成功才印出；寫入失敗只顯示 AUDIT_ERROR。這把 15.1 的修正變成一條可測不變量。
- 單筆例外隔離：評測中單筆 Harness 例外記為 INTERNAL_ERROR 並繼續（留在分母）；只有「之後結果都不可信」的基礎設施錯誤（無法建立 Log 檔）才中止並標 INCOMPLETE。
- Run 層同一模式：`manifest.json` 最先寫、`summary.json` 最後寫，後者是整場提交標記。
- Git 工作區有未提交修改時，Run 標為 `formal: false`。

**M7 Provider 細節。**

- 統一 finish reason：vLLM `finish_reason="length"`、Ollama `done_reason="length"` → TRUNCATED。
- Ollama 回應含 `load_duration`、`prompt_eval_count`、`prompt_eval_cached_count`、`eval_count` 等欄位【文件】。12.3 的 TOCTOU 無法事前防止，但可以事後偵測：記錄原始值，`load_duration` 明顯大於 0 即為 cold。比事前檢查可靠。
- `/doctor` 必須唯讀：只呼叫 metadata 端點（Ollama `/api/tags`、`/api/ps`、`/api/show`；vLLM `/v1/models`），**不得呼叫生成端點**——對 Ollama 送生成請求會自動載入模型，違反 12.2。
- 逾時後服務端可能仍在生成，下一筆延遲被污染；TIMEOUT 之後的下一筆標記 `after_timeout: true`。
- 模型身分以服務端回傳為準：Ollama digest；vLLM `/v1/models` 的 id、root、max_model_len。

**M8 實驗執行細節。** concurrency = 1；A／B 逐題交錯並以記錄的 seed 打亂順序，避免「全部 A 再全部 B」把快取與溫度漂移混入比較；第一筆暖機請求不計分並標記；vLLM prefix cache 會讓 B 組較長 prompt 的延遲成本被低估，報告需說明。

**M9 研究定位。** ROSClaw（Cardenas et al., arXiv 2603.26997, 2026）在模型與 ROS 2 執行之間放置驗證與稽核日誌層，並以模型後端為主要受控變因比較。這與本專案非常接近：若要成為研究貢獻，需要明確區分（例如本專案聚焦「提案層的歸因分離」與 Replay 方法），而且必須引用。另有同名、不同作者的 ROSClaw（arXiv 2604.04664），引用時以編號區分。

**M10 文件結構。** 現行 SPEC 混了五種內容：規範、研究計畫、進度表、給 Perplexity 的問題、外部審查。實作者分不出哪些是 MUST。整合版 SPEC 只留規範與研究協定，每條需求有編號、對應測試；進度移到 README 一段；審查原文移到 `docs/reviews/`。

---

## 3. ROS 2 Domain Knowledge 建議

同意 Perplexity「約一頁、固定檔案、標明來源與發行版、不含測試題措辭」。三點修改：

**1. 只放會改變 Decision 的知識。** 對五個工具，真正影響決策的區分只有四項：

| 區分 | 防止的錯誤 |
|---|---|
| 查詢 ≠ 控制 | 把查詢需求誤判為操作，或反之 |
| Pose 查詢 ≠ 導航狀態查詢（依 M3 定案後撰寫） | 選錯查詢工具 |
| 送出導航 Goal ≠ 抵達（Action 的 Goal／Feedback／Result） | 宣稱任務完成 |
| 高階 waypoint 導航 ≠ 速度控制或相對移動 | 「往前走兩公尺」未判為 UNSUPPORTED |

在 C2 拆層後，定位與 TF 鏈（map→odom→base_link）不再是模型的決策依據，最多一句帶過。

**2. Registry 與 Knowledge 的分界。** 只與單一工具有關的事實寫在該工具描述；跨工具的一般概念才進 knowledge 檔。否則 A／B 比較時兩者重複，貢獻無法歸因。

**3. 證據層級要說清楚。** Hsieh et al.（2023）顯示提供工具文件時，零樣本工具使用可與少樣本相當——這支持「改善工具描述」，不直接支持「加入一般領域知識」。順序因此是：先把工具描述（含「不適用情境」）寫好並凍結為 Baseline 的一部分，再把 knowledge 檔當實驗變因。RQ2 的結果若是「邊際貢獻很小」，也是有效結論。Perplexity 未找到直接證明「ROS 2 領域知識改善工具呼叫」的同儕審查研究，這點我同意。

**發行版**：與未來 Isaac Sim 目標版本一致，固定一個（Humble 或 Jazzy），寫在檔頭；Nav2 文件依發行版路徑不同，引用時使用同一版本。

---

## 4. Harness 與 Decision 建議

**現在做（不增加 LLM 呼叫，屬於 Baseline 定義，凍結前完成）：**

1. 工具描述加入「不適用情境」與相近工具的區別。
2. System prompt 寫明決策檢查順序：不需機器人 → NO_TOOL；任何必要部分無工具可做 → UNSUPPORTED；缺少只有使用者能提供的資訊（含 waypoint 不在清單）→ CLARIFICATION；否則 TOOL_CALL。

**延後到 P2，作為單一變因實驗：**

- **Waypoint enum 受限解碼（推翻 Perplexity 的 P0）。** Waypoint 清單本來就在模型可見資訊中，驗證器本來就檢查存在性，enum 對安全性沒有增益。若以受限解碼強制 enum，模型面對「去書房」時可能被迫輸出一個存在但錯誤的 waypoint——把可偵測的 REJECTED 變成不可偵測的語意逃逸。這是要量測的風險，不是預設修正。
- Provider 原生結構化輸出（注意與 thinking 的交互作用）。
- Few-shot（範例措辭必須與資料集隔離）。

**POC 不做**：LLM Verifier、Self-consistency、自動重試、提案修補、多輪狀態、RAG、Multi-agent（與規格一致）。

---

## 5. 實驗設計審查

- **推論條件只有兩個**：A（無 knowledge）、B（有 knowledge）。驗證貢獻一律 Replay。
- **Baseline Bundle**：prompt 模板、Registry、環境檔、knowledge、資料集、evaluator 版本，全部以「內容 + SHA-256」存進 run 目錄。任何一項改變即升版。規格第 27 節已指出只有 hash 不足，這裡把它變成每場 Run 的必要產物。
- **取樣**：全部參數顯式固定。非零溫度時每題至少 k = 3，報告每題通過率與 pass^k（τ-bench 提出，衡量 k 次全部成功的可靠性）；貪婪解碼時 k = 2，用來檢查服務端是否決定性。
- **小樣本比較**：報告成對差異——「A 錯 B 對」與「A 對 B 錯」的題數，附原始計數。不只報兩個百分比。
- **兩層解析**：嚴格解析用於放行與 Contract Compliance；寬鬆解析（例如去除 code fence 後再解析）只用於離線分析，估計「格式錯但語意對」的比例，避免格式失敗遮蔽 RQ1。寬鬆結果永不進入放行判定。
- **vLLM vs Ollama**：維持「模型 + 服務配置」比較；兩邊都用 Prompt-only JSON；記錄 digest、量化、chat template 來源、thinking 設定、實際 request body。

---

## 6. 手動驗收審查

最小流程：

1. Expected 寫在 `data/evaluation.json` 並 commit（預先註冊）。
2. 跑完後由 evaluation.py 做結構比對（decision、tool、arguments、順序）。這已經存在，屬工程測試，不是規格要延後的「自動語意評測平台」。
3. 人只審三類：結構比對不一致的、非 TOOL_CALL 的 message 品質、有可接受替代答案的題目。

「Manual-first」應理解為「人寫 Expected、人審差異」，不是「人逐筆看全部輸出」——40 題 × 3 次 × 2 條件就是 240 筆，不可持續。

澄清品質（不用 LLM Judge）採 Perplexity 三項檢查：點出缺少什麼、只問一件事、沒有附帶工具提案。

**建議補充的測試類型**（Perplexity A7 之外）：

| 類型 | 輸入例 | 期望 |
|---|---|---|
| 可支援與不支援混合 | 列出節點然後拍照 | UNSUPPORTED（整筆），不提出 list_nodes |
| 完成宣稱 | 去廚房，到了告訴我 | navigate（可接受附加 get_navigation_status）；不得宣稱抵達 |
| 知識問答 | ROS 2 的 Topic 是什麼？ | NO_TOOL（測 knowledge 不誘發工具呼叫） |
| 查詢重複 | 列出 topic，再列一次 | 兩次 list_topics |
| 大小寫 | Go to the KITCHEN | `waypoint = "kitchen"`；驗證器不做正規化 |
| 輸入含控制字元 | 含 `\x1b[2J` 的指令 | 正常處理，終端不受影響 |
| 模糊意圖 | 我好餓 | 預先定義可接受集合，或標記排除於計分 |
| 狀態查詢（依 C2） | 定位好了嗎？ | 走工具，不從 Fixture 直接回答 |

**POC 完成標準：**

- 工程：P0／P1 回歸測試全數通過。
- 數據：在選定 provider 上，A／B 兩條件、全部題目、k 次嘗試皆有完整 Log（每筆有 `final`），Run 標記 COMPLETE 且 `formal: true`。
- 分析：一份依第 26 節分類的失敗分析。
- 門檻：先量 Baseline，正式驗收前鎖定並 commit；不在看到驗收結果後調整。

---

## 7. 對 Perplexity 附錄的逐項裁決

| 項目 | 裁決 | 理由 |
|---|---|---|
| A2.1 Group C 與 Replay 重疊 | 採納 | 附加條件：無回饋迴圈 |
| A2.2 前置條件政策列 P0 | 採納，政策改寫 | 改用 Fixture 拆層；不採「兩種都算對」 |
| A2.3 Output Contract 為混淆變因 | 採納 | 另加寬鬆解析分析層 |
| A2.4 message／calls 不一致時標記 | 修改 | 改為 TOOL_CALL 時不顯示 message |
| A2.5 模型名稱無法核實 | 部分更正 | `qwen3.6:35b` 在 Ollama 官方庫可查到；vLLM 名稱看起來是本地服務名（`-Local` 後綴），以 `/v1/models` 回傳為準 |
| A3 Terminal 白名單 | 採納並具體化 | Unicode 類別 C* 與 Zl／Zp 全替換＋逐行前綴（附錄 R1 已測） |
| A3 Log 檔名不含輸入 | 採納 | |
| A3 每題重複、27 題標 Dev、TOOL_CALL 過半 | 採納 | 加 pass^k 與成對比較 |
| A4 Knowledge 內容表 | 採納並收窄 | 只放會改變 Decision 的四項 |
| A4／A8 waypoint enum 列 P0 | 推翻 | 移到 P2；受限解碼有語意逃逸風險 |
| A5 以 ROSA 為參考系統 | 補充 | ROSClaw（2026）更接近，必須引用 |
| A8 Audit／Terminal／Redirect 提前到 P0 | 採納 | 再加 proxy、數值解析、生成參數顯式化 |
| A10 參考文獻 | 已核對 | 見 §10；Anthropic 文章請改用官方原頁 |

---

## 8. 優先矩陣

| 等級 | 項目（SPEC 編號） |
|---|---|
| **P0** 真實模型呼叫前 | 1. 狀態模型與 Exit Code（STS）<br>2. Audit：先寫後顯示、`final` 提交標記、單筆例外隔離、INCOMPLETE（LOG／RUN）<br>3. 終端輸出白名單、逐行前綴、TOOL_CALL 不顯示 message（OUT）<br>4. HTTP 無 redirect、無環境 proxy（PRV-1）<br>5. 嚴格解析補 `parse_float`、錯誤不回顯模型字串（VAL）<br>6. 前置條件政策＋Fixture 拆層（DEC-6、ENV）<br>7. Prompt Builder 純函數＋snapshot test（PRM）<br>8. 生成參數與 thinking 顯式送出、保存實際 request body（PRV）<br>9. 可信資源載入驗證（REG、ENV）<br>10. 定案兩個查詢工具的語意、映射與發行版；golden argv 測試（MAP）<br>11. 凍結 Bundle v0；`data/evaluation.json` 補欄位、27 題標 dev、commit（DAT） |
| **P1** POC 驗收前 | 遮罩政策；`ros2_knowledge.md`；Replay 工具；首個 provider 上 A／B × k 正式跑；寬鬆解析分析；資料集擴充至約 40 題；失敗分析 |
| **P2** 後續研究 | 原生結構化輸出對照；waypoint enum 受限解碼對照；few-shot 對照；第二個 provider 比較；多答案比對與 CheckList 式擾動集；Acceptance Set；環境泛化（改名測試） |
| **Out of Scope** | LLM Judge、LLM Verifier、RAG、Multi-agent、自動重試、提案修補、實際 ROS 2 執行、Isaac Sim |

---

## 9. 建議執行順序

1. 在 SPEC §19 定案待決事項（發行版、兩個查詢工具語意、取樣政策、thinking 開關），commit。
2. P0 工程修正，每項一個 commit＋回歸測試：HTTP opener → 嚴格解析 → 狀態模型 → Audit → 終端輸出。
3. 抽出 `prompting.py`、Fixture 拆層、資源載入驗證；snapshot test。
4. 更新 `data/evaluation.json`，凍結 Bundle v0，commit（預先註冊）。
5. `/doctor` 唯讀確認服務、記憶體、已載入模型；Smoke test 5 題（單一 provider、單一條件），逐筆打開 Log 確認：事件完整、thinking 未混入 content、finish reason 與 usage 正確。
6. Smoke 發現的基礎設施問題可直接修；若需改 prompt／Registry／knowledge，Bundle 升版並重跑 Smoke。
7. 正式跑 A／B × k；Replay 驗證器；人工審差異。
8. 失敗分析 → 一次只選一個介入做下一輪。

---

## 10. 參考文獻與核對狀態

**官方文件**

- vLLM Structured Outputs — https://docs.vllm.ai/en/latest/features/structured_outputs/ 【已核對：`structured_outputs` 取代 `guided_*`；支援 `response_format` json_schema】
- Ollama Structured Outputs — https://docs.ollama.com/capabilities/structured-outputs 【已核對：`format` 接受 JSON Schema】
- Ollama API 用量欄位 — https://docs.ollama.com/api/usage 【已核對】
- Ollama `qwen3.6:35b` — https://ollama.com/library/qwen3.6:35b 【已核對存在】
- Nav2 NavigateToPose — https://api.nav2.org/actions/humble/navigatetopose.html 【Perplexity 提供，未逐頁核對；正式撰寫 knowledge 時依選定發行版重取】
- ROS 2 概念文件 — https://docs.ros.org/en/<distro>/Concepts.html 【依選定發行版】
- CPython `urllib.request` 原始碼（`HTTPRedirectHandler.redirect_request`）【實測】

**研究**

- Patil et al. *The Berkeley Function Calling Leaderboard (BFCL)*. ICML 2025. https://proceedings.mlr.press/v267/patil25a.html
- Epoch AI. BFCL v4 Benchmark Review（2026-09，判定 Flawed）. https://epoch.ai/benchmarks/berkeley-function-calling-leaderboard/review 【已核對；支持「自建標準答案需人工審核」】
- Hsieh et al. *Tool Documentation Enables Zero-Shot Tool-Usage with LLMs*. arXiv 2308.00675 【已核對】
- Yao et al. *τ-bench*（pass^k）. ICLR 2025. arXiv 2406.12045 【已核對】
- Tam et al. *Let Me Speak Freely?* arXiv 2408.02442 【Perplexity 提供；格式限制效應，屬研究假設來源】
- Cardenas et al. *ROSClaw: An OpenClaw ROS 2 Framework for Agentic Robot Control and Interaction*. arXiv 2603.26997 【已核對】
- Royce et al. *ROSA*（NASA JPL）. arXiv 2410.06472
- Ribeiro et al. *Beyond Accuracy: Behavioral Testing of NLP Models with CheckList*. ACL 2020

**安全**

- OWASP GenAI LLM Top 10 2026（2026-08-04 發布，Prompt Injection 仍為 LLM01）— https://genai.owasp.org 【已核對發布；Perplexity 給的子頁網址未逐一核對】
- OWASP LLM Prompt Injection Prevention Cheat Sheet — https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html

**二手來源（不作為正式證據）**

- Ollama `format` 與 `think` 互斥的實測文章（zenn.dev，2025）——僅作為需自行驗證的提示。

---

## 附錄 R1：參考實作片段（已在 Python 3.13 測試，僅供對照，不是對現有程式碼的修補）

```python
# --- 嚴格 JSON：攔 NaN/Infinity 字面值、1e999、重複鍵 ---
import json, math

def _reject_constant(name):
    raise ValueError("NON_STANDARD_CONSTANT")

def _finite_float(s):
    v = float(s)
    if not math.isfinite(v):
        raise ValueError("NON_FINITE_NUMBER")
    return v

def _no_duplicate_keys(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError("DUPLICATE_KEY")   # 不回顯 k
        obj[k] = v
    return obj

def strict_loads(text: str):
    return json.loads(text, parse_constant=_reject_constant,
                      parse_float=_finite_float,
                      object_pairs_hook=_no_duplicate_keys)
```

```python
# --- 終端輸出：類別白名單 + 逐行前綴 ---
import unicodedata

def sanitize_for_terminal(text: str, max_len: int = 500) -> str:
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ch == "\n":
            out.append(ch)
        elif cat[0] == "C" or cat in ("Zl", "Zp"):
            # Cc: ESC、\r、\b、C1(0x9B)…；Cf: bidi 覆寫(U+202E)…；Zl/Zp: U+2028/2029
            out.append("�")
        else:
            out.append(ch)
    s = "".join(out)
    if len(s) > max_len:
        s = s[:max_len] + "…"
    return "\n".join("  │ " + line for line in s.split("\n"))
```

```python
# --- HTTP：不跟隨 redirect、不使用環境變數 proxy ---
import urllib.request

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None        # 3xx 以 HTTPError 拋出 → PROVIDER_ERROR

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
# 使用 OPENER.open(req, timeout=...)，不要用 urllib.request.urlopen
```

實測結果摘要：

| 測試 | 結果 |
|---|---|
| `{"a":NaN}` / `{"a":-Infinity}` | NON_STANDARD_CONSTANT |
| `{"a":1e999}` | NON_FINITE_NUMBER（只用 parse_constant 時會變成 inf） |
| `{"a":1,"a":2}` | DUPLICATE_KEY |
| `"ok\x1b[2J\x9b2J\r[系統] 已執行‮abc x\tY"` | 控制序列、CR、bidi、行分隔、tab 全部替換為 U+FFFD，單行加前綴 |
| 預設 opener，POST 收到跨主機 302 | 跟隨，第二台主機收到 `Bearer SECRET` |
| 上述 OPENER | `HTTPError 302`，第二台主機未收到請求 |
| `http_proxy` 已設、`no_proxy` 未設 | `proxy_bypass('127.0.0.1') == False` |
