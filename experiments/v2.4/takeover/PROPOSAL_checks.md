# 提案：兩個程式檢查（只提案，不實作）

第 15 輪使用者決定，2026-12-16。對象是第 14 輪一致性測試中，4B 第一輪的兩種錯誤（`RESULTS_round14.md`）。實作與否、在哪些實驗用，都等使用者決定。

## 共同原則

- **觸發時**：工具不執行該動作，回覆一個固定的修正訊息（逐字固定，hash 記進 manifest），讓 LLM 自己重來。不替 LLM 選物件，也不改它的參數。
- **選項**：預設關閉，manifest 只在開啟時多一個欄位。關閉時，現有輸出逐字不變，用測試證明。
- **條件改動**：開啟時，LLM 看到的工具結果變了。`RESULT_FORMAT` 與 `result_format_sha256` 會不同，所以**這算實驗條件的改動**：
  - 要有新的 toolset 版本（例如 m1n 0.4.0）；
  - 寫進 CONDITIONS.md；
  - 已完成的實驗結果不受影響，因為它們都是關閉狀態。

## (a) go_to 的 id 必須來自最近一次 find 的結果

**現在的行為**（`navagent/agent.py` `execute`，go_to 分支）：
- id 不在記憶中：回覆 `{"error": "UNKNOWN_ID"}`。4B 的 go_to "information desk"、"1"、"<sofa_id>" 都屬於這一類。這個訊息只說 id 不存在，沒有說該怎麼做。
- id 在記憶中但不在最近一次 find 的結果中：照常送出目標，只在 log 的 `goal` 事件記 `find_rank: null`，LLM 看不到任何提示。

**改動**：go_to 在送出目標之前，檢查 id 是否在 `self._last_find_ids`（最近一次成功 find 顯示的 id，最多 5 個）。
- 不在時回覆固定訊息，例如：`{"error": "ID_NOT_FROM_FIND", "hint": "call find first and use an id from its objects list"}`。
- id 不在記憶中的情況也一起改用這個訊息。原本的 `UNKNOWN_ID` 留給 done。

**影響範圍（已查證，v2.3 正式輪 35B log）**：
- 216 個 go_to 目標中，`find_rank` 為 null 的是 0 個；108 個採用推測的目標也是 0 個。
- 所以 35B 在 v2.3 上不會觸發 (a)。

**要使用者決定**：
1. 「最近一次 find」還是「本回合任何一次 find」。
   - 多步驟指令（M1、M2）中，第二步之前一定會再 find，兩者都可以。
   - 如果 LLM 在 go_to 失敗後想回去前一個 find 的物件，只有後者允許。
2. S1/S1g 採用推測時，LLM 的 go_to 也要先經過 find，這和現在相同，不另外處理。

## (b) 指令有關係詞、但 find 沒帶 near

**現在的行為**：
- find 不看指令，直接回傳最近的同類物件。
- 漏掉 near 時，N1、N3、N4 的第一名都不是答案（離線查證：Sofa8、Sofa11、Plant10），4B 會照著走到錯的物件並 done。
- near 寫成記憶中沒有的標籤（4B 的 "coffee table"）時，回覆 `{"error": "UNKNOWN_ID_OR_LABEL", "near"}`。這一點已經會叫 LLM 重來。

**改動**：
- 代理在 `_run` 開始時記下指令的關係詞。
- find 沒帶 near（或 near 是空字串）而指令有關係詞時，**第一次**不回傳物件，回覆固定訊息，例如：`{"error": "RELATION_MISSING", "hint": "the instruction names a relation (\"旁邊\"); call find again with near set to the reference object or class"}`。
- 同一回合只提醒一次。LLM 堅持不帶 near 時，第二次照常回傳，避免卡住。

**偵測用的詞表**：
- 不能直接用閘門的整份限定詞表（`rules.qualifiers`），因為它也包含指示詞、序數、顏色等。
- 已查證：v2.3 的 sofa-behind「去沙發那邊」會因為「那邊」被判為有關係詞，35B 的 36/36 次 find 都會被擋。
- 所以只用其中的**位置／關係**子集，`rules.py` 的 G2 第一組：
  - 中文：旁邊、旁的、附近、隔壁、對面、前面、後面、靠近、之間……
  - 英文：next to、near、nearby、beside、by the、behind、in front、opposite、between……
- 用這個子集時，v2.3 的 9 題中只有 N1、N3、N4、K1 有關係詞，35B 在這四題都帶了 near，所以觸發 0 次（已查證）。
- 子集要在實作前列成固定清單並加測試。

**要使用者決定**：
1. 詞表子集的確切內容。
2. 「只提醒一次」還是每次都擋。
3. 多步驟指令中，關係詞屬於哪一步（例如「先去服務台，再去茶几旁的沙發」）：
   - 簡單版：只要指令有關係詞，每一次 find 都檢查；
   - 這會誤擋第一步的服務台，所以建議只檢查「label 是指令中關係詞後面那個類別」的 find。實作較複雜。

## 改動點（兩者共同）

- `navagent/agent.py`：
  - 新參數（例如 `checks=("find_source", "relation")`，預設空）；
  - `_run` 記下指令；
  - go_to 與 find 分支各加一段；
  - `RESULT_FORMAT` 加入新的錯誤；
  - manifest 記錄開啟的檢查與固定訊息的 hash。
- `experiments/nav2_agent/run_m1.py`：`--checks` 旗標。
- `navagent/rules.py`：新增 `RELATIONS_ZH`、`RELATIONS_EN`（現有清單的子集，不改 G2 的清單，S1g 閘門不受影響）。
- 測試：
  - 關閉時輸出逐字不變（與 `test_find_ref_committed` 同樣的寫法）；
  - 開啟時兩種錯誤都觸發，正常路徑不觸發；
  - 用 v2.3 的 log 重播，證明 35B 的決定點觸發 0 次。

## 怎麼驗證效果（提案，未核准）

- **離線**：用第 14 輪的重播（`consistency.py`）把第一輪送給 4B。觸發時把固定訊息當成工具結果附上，再送一次，看 4B 能否改正：
  - info-desk 的 27 個跳過 find；
  - sofa-from-c2 的 5 個；
  - N/K 的 37 個漏掉關係。
- 這只需要 4B 服務，不需要模擬器。之後再決定要不要上模擬器。

## 補充：4B 模擬實測（第 15 輪，`RESULTS_pilot4b.md`）

- **(a) 的情境**：info-desk 5/6 回合第一輪跳過 find。現有的 `UNKNOWN_ID` 回覆已經讓 4B 在下一輪改呼叫 find，5/5 成功，每次多 1 輪。所以 (a) 在這裡的增益有限，主要價值在「id 存在但不是 find 結果」的情況。
- **(b) 的情境**：N/K 有 7/24 回合漏掉 near，全部失敗：5 次謊報，2 次選到到不了的 Plant10 而 STUCK。
  - 現有程式對這種情況沒有任何回饋；
  - 這是 4B 唯一造成失敗的錯誤。
