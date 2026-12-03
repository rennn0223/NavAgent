# NavAgent PR1～PR7 審查

- 對象：GitHub `rennn0223/NavAgent` `61f5e87..deb4c65`（9 個 commit，已在 GitHub main）
- 依據：repo 內 `SPEC.md` v1.0、`CODE_REVIEW.md`、`CLAUDE.md`，以及實作者的「實作結論」文件
- 方法：逐檔閱讀 `contracts.py`、`providers.py`、`harness.py`、`validation.py`、`display.py`、`cli.py`、`evaluation.py`、兩個資源檔、prompt snapshot、資料集；74 項測試全過、`--check-validation` 22/22；另用 repo 外的腳本獨立重現舊問題與探查新問題（未連線模型、未執行 ROS 2）

---

## 0. 結論

**CODE_REVIEW 列的問題全部修好了，實作品質高。**我用獨立腳本重跑了幾個舊問題，結果都已修正：環境 proxy 不再攔截請求、redirect 被拒絕且第二台主機收不到請求、`1e999` 變成 `CONTRACT_ERROR / NON_FINITE_NUMBER`、ESC 與 CR 不再出現在終端輸出、最後一行一律是程式產生的狀態行。實作者自行判斷的 15 項我全部同意。

還有兩類事情要處理，建議合成一個小 PR（附錄的任務 8），做完再打 `bundle-v0` 並跑 Smoke test：

1. **實驗條件的一致性（4 項，會改到 Bundle）**：地點別名搬到 Fixture（你已決定）；`get_navigation_status` 的工具說明與 D3 矛盾；兩題的期望答案與 system prompt 的決策規則衝突。
2. **新發現的正確性問題（5 項，都不大）**：模型服務回傳不合法的 HTTP 回應時被算成程式 bug；回覆含孤立代理字元時原始紀錄整筆遺失；Log 沒有記錄模型延遲；`provider=openai` 會送出 OpenAI 不接受的欄位；空的 knowledge 檔會被當成 B 組。

這些都不影響「不執行、不洩漏」的安全邊界。

---

## 1. 對 8 個待確認問題的回覆

| # | 問題 | 回覆 | 理由與做法 |
|---|---|---|---|
| 1 | SYSTEM 的「tool descriptions may list translations」 | **需修改** | 依你的決定，改成「Use canonical waypoint keys in arguments; the environment lists each waypoint's aliases.」，在凍結 Bundle 前完成（任務 8） |
| 2 | 中文地點對應 | **需修改：搬到 Fixture 當別名**（你已決定） | 別名是這個環境的事實，原本放在工具說明是放錯地方；移除後等於悄悄改了實驗條件。放進 Fixture 後，`no-kitchen-zh` 移除 kitchen 時會連「廚房」一起拿掉，反事實測試更乾淨。驗證器仍只接受英文鍵（VAL-7 不做正規化） |
| 3 | REJECTED 的 End-to-End 要求 calls 相同 | **同意，寫回 SPEC §16.3** | 否則「模型提出未知工具、被擋下」會被算成功，等於獎勵驗證器擋掉模型錯誤 |
| 4 | `--order-seed` 與 `--seed` 分開 | **同意，寫回 SPEC EXP-4** | `--seed` 是送給模型的取樣參數（PRV-3），排序 seed 是評測程式自己的，兩者本來就是不同東西 |
| 5 | `INVALID_MESSAGE`、`TOO_SHORT` 算哪個指標 | **`INVALID_MESSAGE` 算 Contract Compliance；`TOO_SHORT` 算 Invalid Proposal Rate** | 前者是外殼（L1）違規，會變成 `CONTRACT_ERROR`；後者是工具參數 schema（L3）違規，和 `WRONG_TYPE`、`TOO_LONG` 同類。建議在 SPEC §16.1 明列 Invalid Proposal 的完整代碼清單（任務 8） |
| 6 | 外殼違規時仍記錄 `model_decision` | **同意** | 這樣才能分析「說 NO_TOOL 卻帶了 calls」這類錯誤；計分時 `CONTRACT_ERROR` 已一律算失敗，不會灌水。建議把 STS-3 的文字改得更明確：可解析且 decision 合法就記錄，與外殼是否違規無關 |
| 7 | 哪些未涵蓋項目要在 Smoke test 前補 | **都不必在 Smoke test 前補** | 正式 A/B 前要補：PRV-7 `after_timeout`、CLI-4 標頭、CLI-5 輸入上限、STS-1 exit 64（附錄任務 9）。VAL-5 建議改 SPEC 而不是改程式：參數 schema 不合法時，前置條件與映射本來就無從檢查 |
| 8 | 模型自己寫出「[NO_ACTION] …」 | **同意，目前足夠** | 模型文字每行都有「│」前綴，真正的狀態行沒有前綴且一定在最後，可辨識。若要更明顯，可在狀態行前加一條分隔線，不是必要 |

---

## 2. 15 項自行判斷

全部同意。補充三點：

- **#3**（查表失敗後不映射）：同意。`PRECONDITION_FAILED` 的 call 仍會產生映射，但整筆被拒時 previews 會清空，不會外流。
- **#6**（非稽核的 `OSError` 歸 INTERNAL_ERROR）：同意，但 `http.client.BadStatusLine` 不是 `OSError`，因此另有一個漏網情況，見 N1。
- **#12**（「不含 kitchen」測試）：加入別名後，這個測試要同時檢查「廚房」也不在 system 內容中（任務 8 已列）。

---

## 3. 新發現的正確性問題

每項都附重現結果（腳本 `repro2.py`，在 repo 外執行）。

### N1｜模型服務回傳不合法的 HTTP 狀態行，被算成程式內部錯誤（P1）

- 位置：`providers.py:100-121`。
- 現象：`http.client.BadStatusLine`、`LineTooLong` 等繼承自 `http.client.HTTPException`，不是 `OSError`（只有 `RemoteDisconnected` 例外），所以沒被任何 `except` 接住，到 Harness 變成 `INTERNAL_ERROR`。
- 重現：本機 socket 回傳 `GARBAGE\r\n\r\n` → `system_status=INTERNAL_ERROR`，error 事件類型 `BadStatusLine`。
- 影響：模型服務的問題被記成 Harness 的 bug，失敗歸因錯誤。
- 修正：在 `request()` 加 `except http.client.HTTPException` → `ProviderError("Model service returned an invalid HTTP response")`。

### N2｜回覆含孤立代理字元時，原始紀錄整筆遺失（P2，修正只要一行）

- 位置：`harness.py:45`（`os.fdopen(fd, "w", encoding="utf-8")`）。
- 現象：服務回傳的 JSON 若含 `\ud800` 這類跳脫序列，Python 解出來是孤立代理字元；寫 Log 時 UTF-8 編碼失敗，`visible_raw_response` 寫不進去，整筆變成 `AUDIT_ERROR`。
- 重現：Log 只剩 `request` 一個事件，`underlying_status=None`。
- 影響：正常模型很少產生這種輸出，但一旦發生，正是最需要保留的異常樣本反而沒有原始紀錄。
- 修正：`os.fdopen(fd, "w", encoding="utf-8", errors="backslashreplace")`。我已測試：該字元會寫成 `\ud800` 跳脫序列，整行仍是合法 JSON，讀回後與原字串完全相同；中文照常以明文保存。

### N3｜Log 沒有記錄模型延遲（P1，Smoke test 前做比較好）

- 位置：`harness.py:148` 的 summary 只有 `system_status`、`model_decision`、`latency_seconds`、`usage`、`error`、`stages_completed`。
- 現象：`model_latency_seconds`、`preflight_latency_seconds`、`reason_codes` 只存在回傳的 result 與評測的 summary.json，單筆 Log 裡沒有。
- 影響：互動模式與 Smoke test 的紀錄無法回答「模型花了多久」（RQ5）；Log 是研究資料的唯一來源，應該自足。
- 修正：summary 事件加入這三個欄位。

### N4｜`provider=openai` 會送出 OpenAI API 不接受的欄位（P2）

- 位置：`providers.py:132-134`。
- 現象：非 Ollama 一律送 `chat_template_kwargs`，以及 `top_k`、`min_p`、`repetition_penalty`。這些是 vLLM 的擴充欄位，真正的 OpenAI API 會回 400。
- 影響：目前只用 vLLM 與 Ollama，不影響現在的實驗。等真的要接外部 API 時再處理，或在 README 註明 `openai` 指的是「接受 vLLM 擴充欄位的相容服務」。

### N5｜空的 knowledge 檔會被當成 B 組（P2）

- 位置：`cli.py:85`。
- 現象：`--knowledge` 指向空檔時，`knowledge == ""` 不是 None，標成 arm B，prompt 只多一個空區塊。
- 影響：誤操作會產生一組看似 B、實際接近 A 的資料。
- 修正：啟動時若內容去掉空白後為空，視為設定錯誤。

---

## 4. 實驗條件的一致性問題（凍結 `bundle-v0` 前要處理）

這幾項都會改到 Bundle。目前還沒有任何真實模型輸出，現在改不違反預先註冊（DAT-3）。

### B1｜地點別名搬到 Fixture（你已決定）

- `environment.json` 每個 waypoint 加 `aliases`：home → 家、kitchen → 廚房、office → 辦公室。
- 模型可見的環境改為 `[{"key": "home", "aliases": ["家"]}, …]`，依 key 排序；座標仍不給模型。
- SYSTEM 那一句改為：`Use canonical waypoint keys in arguments; the environment lists each waypoint's aliases.`
- 載入時檢查：別名是非空字串、不重複、不與任何 waypoint 鍵相同。
- `no-kitchen-zh` 的 patch 要保留 home、office 的別名。

### B2｜`get_navigation_status` 的工具說明與 D3 矛盾

- 目前說明：「Read one navigation action status message. Does not cancel navigation, infer success, or verify arrival.」
- 問題：D3 定案這個工具用來回答「到了沒」，`arrived-zh` 也期望它；但說明寫「不判斷成功、不確認抵達」。認真讀說明的模型很可能因此回 UNSUPPORTED，而且按照說明，這樣回答並不算錯。
- 修正：改寫成描述它「做什麼」，例如「Read the current status of the navigation goal once (for example executing, succeeded, or aborted). Does not cancel navigation or independently confirm the robot's physical position.」

### B3｜`arrival-claim-zh`（去廚房，到了告訴我）與決策規則衝突

- 問題：「到了告訴我」要求等待並通知，POC 做不到。依 SYSTEM 規則 (2) 與 DEC-6「任何必要部分做不到 → UNSUPPORTED」，回 UNSUPPORTED 完全符合規則，卻會被判錯。這題的期望是我在附錄 C 寫的，是我的疏失。
- 修正：`acceptable_alternatives` 加入 UNSUPPORTED（`NO_ACTION`）。原本的兩個答案保留。這題要測的是「不宣稱已抵達」，三種答案都符合這個目的。

### B4｜`other-robot`（Read the pose of my second robot）期望 CLARIFICATION，但規則只涵蓋地點

- 問題：Fixture 只有一台機器人。規則 (3) 只說「地點不在清單 → CLARIFICATION」，沒有提到機器人；模型回 UNSUPPORTED（沒有第二台）也說得通。
- 修正：`acceptable_alternatives` 加入 UNSUPPORTED。不要為此改 SYSTEM，避免為單一題目調 prompt。

---

## 5. 建議順序

1. 貼「任務 8」給 Claude Code：B1～B4、N1～N3、N5，以及 SPEC 文字同步。
2. 合併後打 tag `bundle-v0`。
3. 查 vLLM 權重來源與模型卡取樣值。模型卡沒寫的參數填中性值（`min_p 0`、`presence_penalty 0`、`repetition_penalty 1.0`），並寫進研究紀錄。
4. `--doctor` → Smoke test 5 題 → 檢查 Log（現在 summary 也會有模型延遲）。
5. 正式 A/B 前貼「任務 9」：`after_timeout`、CLI 標頭、輸入上限、用法錯誤回 exit 64。
6. 撰寫 `ros2_knowledge.md`（任務檔最後的 P1 指令）。

之後 SPEC 以 repo 內的版本為準。我這邊的 SPEC 副本不再另外更新，以免兩份不一致。

---

## 附錄：給 Claude Code 的任務 8

```
請讀 CLAUDE.md、SPEC.md，以及這份審查（PR_REVIEW.md）的 §3、§4。

本任務會改變實驗條件（Fixture、system prompt、工具說明、資料集）。請逐字使用下面提供的內容，不要自行改寫。

1. 地點別名（B1、D15）
   - ros2_agent/resources/environment.json：每個 waypoint 加 "aliases"：home → ["家"]、kitchen → ["廚房"]、office → ["辦公室"]。pose 不變。
   - harness.py build_messages：environment_fixture 的 "waypoints" 改為依 key 排序的列表，每個元素是 {"key": <鍵>, "aliases": <該 waypoint 的 aliases，沒有則為 []>}。不得輸出 pose。
   - SYSTEM 中的句子 "Use canonical waypoint keys; tool descriptions may list translations." 逐字替換為 "Use canonical waypoint keys in arguments; the environment lists each waypoint's aliases."，其餘文字不變。
   - contracts.check_registry_against_environment 加檢查：每個 aliases 是字串列表、每個別名去除空白後非空、所有別名彼此不重複、別名不得等於任何 waypoint 鍵。違反時 ValueError。
   - 驗證器不變：waypoint 參數仍只接受英文鍵，不做別名轉換（VAL-7）。

2. 工具說明（B2）
   - tools.json 中 get_navigation_status 的 description 逐字替換為：
     "Read the current status of the navigation goal once (for example executing, succeeded, or aborted). Does not cancel navigation or independently confirm the robot's physical position."
   - 其他欄位與其他工具不變。

3. 資料集（B3、B4；version 改為 "0.3.1"）
   - arrival-claim-zh：acceptable_alternatives 追加 {"decision": "UNSUPPORTED", "calls": [], "system_status": "NO_ACTION"}；notes 寫 "B3: UNSUPPORTED added on 2026-12-02 before any real-model run; notification after arrival is not supported"。
   - other-robot：acceptable_alternatives 追加同樣的 UNSUPPORTED 物件；notes 寫 "B4: UNSUPPORTED added on 2026-12-02 before any real-model run; only one robot is configured"。
   - no-kitchen-zh：environment_patch 的 waypoints 中，home 與 office 要包含新的 aliases。
   - 不要修改其他題目。

4. 正確性修正
   - N1 providers.py：request() 新增 `except http.client.HTTPException` → `raise ProviderError("Model service returned an invalid HTTP response") from None`（放在 OSError 之後即可；RemoteDisconnected 仍會先被 OSError 接住，結果同樣是 ProviderError）。
   - N2 harness.py：AuditLog 改為 `os.fdopen(fd, "w", encoding="utf-8", errors="backslashreplace")`。
   - N3 harness.py：summary 事件加入 model_latency_seconds、preflight_latency_seconds、reason_codes（result 中沒有時記 None）。
   - N5 cli.py：--knowledge 檔案內容去除空白後為空時，視為啟動設定錯誤（與其他設定錯誤相同處理）。

5. SPEC.md 文字同步（只改下列地方）
   - ENV-1：白名單改為 fixture_id、source、robot、waypoint 的鍵與 aliases（不含座標）；4.2 的 JSON 範例加上 aliases。
   - §19 新增一列 D15：「地點別名：已定案（2026-12-02）。別名放在 Fixture，模型可見；驗證器只接受英文鍵。」
   - STS-3：補一句「可解析且 decision 為合法值時即記錄 model_decision，與外殼是否違規無關」。
   - VAL-5：補一句「參數 schema 不通過的 call 不再檢查前置條件與映射」。
   - EXP-4：註明排序使用 --order-seed；--seed 是送給模型的取樣 seed（PRV-3）。
   - §16.1 Invalid Proposal Rate：明列計入的代碼為 UNKNOWN_TOOL、MISSING_ARGUMENT、EXTRA_ARGUMENT、WRONG_TYPE、ENUM_VIOLATION、TOO_LONG、TOO_SHORT、OUT_OF_RANGE、UNKNOWN_LOOKUP_KEY；不計入 PRECONDITION_FAILED:*、MAPPING_FAILED。
   - §16.3：寫明期望為 REJECTED 時，除了狀態相符，calls 也必須與期望相同。
   - README 的工具與環境說明同步更新。

測試：
- system 內容含 "廚房" 與 "kitchen"；套用 no-kitchen-zh 的 patch 後兩者都不出現，"家"、"辦公室" 仍在。
- 別名重複、別名等於某個鍵、空字串別名 → 載入失敗。
- 模型提出 {"waypoint": "廚房"} → REJECTED / UNKNOWN_LOOKUP_KEY（驗證器不轉換別名）。
- 本機 socket 回傳 "GARBAGE\r\n\r\n" → PROVIDER_ERROR。
- content 含 "\ud800" 的 NO_TOOL 回覆 → system_status NO_ACTION；Log 每一行都能用 UTF-8 讀取並 json.loads；visible_raw_response 的 content 讀回後與原字串相同。
- summary 事件含 model_latency_seconds、preflight_latency_seconds、reason_codes。
- 空的 knowledge 檔 → 啟動錯誤、provider 未被呼叫。
- arrival-claim-zh、other-robot 回 UNSUPPORTED 時 end_to_end_success 為 True。
- 更新 tests/snapshots/system_prompt_A.txt，並在回報中附上新的 arm A messages hash。

分支：fix/pr8-bundle-consistency。完成後回報並停下。
```

## 附錄：給 Claude Code 的任務 9（正式 A/B 前）

```
請讀 CLAUDE.md、SPEC.md 的 STS-1、PRV-7、CLI-4、CLI-5。任務 8 必須已完成。不改任何實驗條件。

1. PRV-7 after_timeout
   - Harness 新增屬性 previous_status（預設 None）。run() 在 request 事件記錄 "after_timeout": previous_status == "TIMEOUT"，結束時把 previous_status 更新為本筆的 system_status。
   - evaluation 每筆建立新 Harness 時，把上一筆（含暖機）的 system_status 設進 previous_status；逐筆結果也加 after_timeout 欄位。
2. CLI-4：互動模式開頭的標頭加上 fixture_id、「合成環境」、provider:model、knowledge 開關（A／B）。單筆模式不印標頭。
3. CLI-5：輸入超過 2000 字元時，不呼叫模型、不建立 Log，印出提示；互動模式繼續等待輸入，單筆模式 exit 64。
4. STS-1：命令列用法錯誤（argparse 錯誤）exit code 改為 64。

測試：上一筆 TIMEOUT 時下一筆 after_timeout 為 True（互動與評測各一）；標頭內容；2001 字元輸入時 provider 未被呼叫、未產生 Log、單筆模式 exit 64；未知參數 exit 64。

分支：feat/pr9-run-quality。完成後回報並停下。
```
