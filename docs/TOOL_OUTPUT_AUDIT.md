# 工具輸出稽核（Tool output audit）

範圍：`navagent/agent.py` 的 `Agent.execute` 回給 LLM 的每個欄位（toolset m1、m1n、m3，加上 chat 前端 `ChatAgent` 的一個欄位）。
本文件與 `tests/test_tool_output_audit.py` 一起維護（maintenance 分支第 1 項，2026-12-22）：只加文件與測試，不改任何行為。

## 怎麼讀

- **隨目前位置**：值是否取決於機器人「此刻」的估計位置（`nav.pose()`）。由讀程式判斷。
- **隨時間**：同一位置下，值是否會因為等待、Nav2 進度、costmap 更新或相機畫面而變。由讀程式判斷。
- **先動（S0）**：測試結果。同一指令「去沙發」、同一腳本，在 mock 後端跑兩次：
  - 一次車子不動；
  - 一次在指令讀進來之後、第一個工具執行之前，把車子從 (2, 2) 移到 (13, 4)。
  
  逐欄位比對兩次的回傳，記為「相同」、「不同」或「—」（這個比較中沒有出現）。
- **S1/S1g**：測試結果。車子不動，S0 與 S1、S0 與 S1g 各比一次。S1/S1g 在 LLM 思考時就先往推測的沙發開，所以位置在第一個工具前已經改變。
- 每一欄再依 `find_ref` 分成 current、instruction、committed 三格。

測試會檢查四件事：

1. 回傳的每個欄位都在下表中。之後新增欄位而沒更新本表，測試就會失敗。
2. 「相同」或「不同」與實際比對結果一致。
3. 標「—」的格子在測試中確實沒有出現。
4. 「隨目前位置 = 否」的列，所有格子都不得是「不同」。

mock 的限制：

- `MockNav` 走直線、一定到達、沒有 costmap；相機確認（`looker`）和探索（`explorer`）都用固定的 fake。
- 所以「隨時間」以及靠 costmap 或相機才會變的欄位，在測試中都是「相同」。表中寫「是」的依據是程式碼，不是這個測試。
- 「先動」與「S1/S1g」兩欄是這個 demo 場景與這組腳本的結果，不保證其他場景也一樣。例如 `wait.distance_to_target_m` 在這裡兩次都是 0.4 m，但不同起點可能選到不同的接近點。

## 欄位表

`find` 的 `objects` 拆成：`objects[].id` 比整串 id（含順序），其他欄位按 id 比。`distance_from_<名稱>_m` 統一寫成 `distance_from_<ref>_m`。

<!-- audit-table:start -->
| 工具 | 欄位 | 隨目前位置 | 隨時間 | 先動 current | 先動 instruction | 先動 committed | S1 current | S1 instruction | S1 committed | 說明 |
|---|---|---|---|---|---|---|---|---|---|---|
| find | `objects[].id` | 是 | 否 | 不同 | 相同 | 相同 | 不同 | 相同 | 相同 | 沒有 near：依參考點的距離排序，取前 5。有 near：依與參考物的距離再依 id 排序，與位置無關。參考點見下方「find_ref」。 |
| find | `objects[].label` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 物件類別，來自記憶。 |
| find | `objects[].distance_m` | 是 | 否 | 不同 | 相同 | 相同 | 不同 | 相同 | 相同 | 從參考點到物件框的距離（0.1 m）。m1n 有 near 時不輸出（格式 F2）。 |
| find | `objects[].distance_from_<ref>_m` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 物件與參考物之間的距離，只看兩個框，不看機器人。 |
| find | `objects[].sightings` | 否 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 只有 m3。相機看到的次數，記憶更新時會變（建圖與 explore）。 |
| find | `objects[].verified` | 否 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 只有 m3。本回合是否 verify 過，取決於先前的工具呼叫。 |
| find | `error` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | UNKNOWN_LABEL、NO_REFERENCE_OBJECTS、UNKNOWN_ID_OR_LABEL；relation_check 開啟時另有 NEAR_MISSING。 |
| find | `known_labels` | 否 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 記憶中的類別清單。m3 的記憶會因 explore 或 verify 失敗而改變。 |
| find | `near` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 原樣回傳 LLM 給的 near。 |
| find | `note` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 「no known X within 2.5 m of Y」，或 relation_check 的固定句子。 |
| go_to | `status` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 固定為 "driving"。 |
| go_to | `to` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | LLM 指定的 id。 |
| go_to | `distance_m` | 是 | 是 | 不同 | 不同 | 不同 | 不同 | 不同 | 不同 | 從此刻位置到接近點的直線距離，不受 find_ref 影響。接近點依機器人位置與 costmap 選擇。S1 採用推測目標時是從已移動後的位置量（本測試為 0.0）。 |
| go_to | `error` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | UNKNOWN_ID 與位置無關。NO_APPROACH 與 NOT_REACHABLE 取決於從機器人經 costmap 能否到達；mock 沒有 costmap，所以測試只出現 UNKNOWN_ID。 |
| wait | `drive` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 最多等 20 s（WAIT_TIMEOUT_S），逾時回 active。接近到達（proximity）取決於位置。尚未採用的推測目標回報為 S0 此刻會看到的狀態（R10）。 |
| wait | `target` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 目前目標的 id。尚未採用的推測期間沒有這個欄位，與 S0 沒有目標時相同。 |
| wait | `distance_to_target_m` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | wait 結束當下位置到目標物件框的距離。逾時時車子還在開，值取決於等了多久。 |
| done | `terminal` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 固定為 "DONE"。是否能成功取決於位置（見 distance_m）。 |
| done | `id` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | LLM 指定的 id。 |
| done | `error` | 是 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | NOT_THERE 在此刻距離大於 1.0 m（DONE_RADIUS）時出現。UNKNOWN_ID、NOT_VERIFIED 與位置無關。 |
| done | `distance_m` | 是 | 否 | 不同 | 不同 | 不同 | — | — | — | NOT_THERE 時附上此刻位置到物件框的距離，不受 find_ref 影響。S1 腳本裡車子已到達，不會出現 NOT_THERE。 |
| verify | `id` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 只有 m3。 |
| verify | `verified` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 只有 m3。相機確認的結果取決於視角與畫面；mock 的 looker 一律確認。 |
| verify | `removed_from_memory` | 是 | 是 | — | — | — | — | — | — | 只有 m3，確認失敗時出現；測試的 looker 一律確認，所以不會出現。 |
| verify | `error` | 是 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | TOO_FAR 在此刻距離大於 3 m（VERIFY_RANGE）時出現。UNKNOWN_ID 與位置無關。 |
| verify | `distance_m` | 是 | 否 | 不同 | 不同 | 不同 | — | — | — | TOO_FAR 時附上此刻位置到物件框的距離，不受 find_ref 影響。 |
| explore | `drive` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 只有 m3，由 explorer 產生（`experiments/nav2_agent/run_m3.py`）。測試用固定值的 fake。 |
| explore | `new_objects` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 同上：探索前後各類別的數量差。 |
| explore | `explored_frac` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 同上：已看過的地圖比例。 |
| explore | `explored_gain` | 是 | 是 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 同上。 |
| explore | `error` | 是 | 是 | — | — | — | — | — | — | NOTHING_LEFT_TO_EXPLORE；測試的 fake 不會產生。 |
| ask_user | `terminal` | 否 | 否 | — | — | — | — | — | — | 固定為 "ASKED"；測試腳本沒有用到 ask_user。 |
| ask_user | `user_answer` | 否 | 否 | — | — | — | — | — | — | 只有 chat 前端（`ChatAgent`）：使用者回答的原文。論文實驗沒有這個欄位。 |
| give_up | `terminal` | 否 | 否 | 相同 | 相同 | 相同 | 相同 | 相同 | 相同 | 固定為 "GAVE_UP"。 |
<!-- audit-table:end -->

## find_ref 各設定下的差異

只有 find 受 find_ref 影響。go_to、wait、done、verify 一律用此刻的估計位置。

- **current**（所有輪次到 L1 的預設）：
  - find 執行當下的估計位置就是參考點。
  - S1/S1g 推測移動中、或任何「先動」的情況下，`objects[].distance_m` 與沒有 near 時的 `objects[].id` 順序都會不同。測試在「先動」與「S1」兩欄都是「不同」。
- **instruction**（v2.2 C4）：
  - 參考點是指令到達時讀一次的估計位置，整個回合的每次 find 都用它。
  - 指令之後的移動不會改變 find 的輸出，兩欄都是「相同」。
  - 不同起點仍然會得到不同的 find 結果。
- **committed**（round 15）：
  - 在第一次確認到達之前與 instruction 完全相同。
  - 每次確認到達（SUCCEEDED 或 ARRIVED_BY_PROXIMITY）後，參考點改為那時的估計位置。
  - 所以多步驟指令中，到達之後的 find 會與 instruction 不同。本測試的 find 都在到達之前，所以兩欄是「相同」。到達之後的差異由 `tests/test_find_ref_committed.py` 檢查。
- 每次 find 都在 log 寫 `find_shadow`，記下各種參考點的排序與距離。LLM 只看得到所選設定的那一份。

## S0 與 S1/S1g

- S1 與 S1g 的推測從不出現在 LLM 的上下文（R10）。差異只來自車子真的動了：
  - current 下 find 的距離與順序會變；
  - go_to、done、verify 的距離一律會變。
- 採用推測目標（R4）時，go_to 不重送目標，`distance_m` 從已移動的位置量起。所以如果推測早已到達，值會接近 0。
- 推測還沒被採用時，wait 只回 `{"drive": <S0 此刻會看到的狀態>}`，沒有 `target` 和 `distance_to_target_m`，與 S0 沒有目標時的格式相同。
- S1g 只有在 gate（G1 恰好一個類別、G2 沒有修飾詞、G3 有接近點）通過時才推測，沒通過就與 S0 相同。測試指令「去沙發」通過 gate，所以 S1 與 S1g 的結果相同。

## 工具以外，LLM 看得到的位置資訊

- 每回合第一則 user 訊息（`Agent.observation`）帶有 `robot: {x, y}`，是組 prompt 當下的估計位置，所以也隨位置而變。它不是工具回傳，不在上表中。
- 取得時間與 S0／S1 的關係（已查證，`navagent/agent.py` `_run`）：
  - **多輪模式（multi）**：第一則訊息的 observation 在 `_speculate` 之前組好（第 583 行 observation，第 588 行 `_speculate`，同處有註解 "after the observation: the first prompt holds the start pose, as in S0"），所以這裡的 x、y 是推測式移動開始之前的位置，S0 與 S1／S1g 相同。
  - **single-intent 模式**：`_run` 先呼叫 `_speculate`，再進 `_single_intent`；後者在第 641 行**重新**呼叫 `observation`，那時推測目標已經用 `nav.navigate` 送出。所以 SIS1g 送給 LLM 的 x、y 是推測開始之後才讀的，和 SIS0 不保證相同。差距大小取決於 `navigate` 返回到讀取位置之間車子走了多少；依呼叫順序判斷應該很小，但沒有量過（推論）。
  - 退回多輪時（`_si_fallback`，第 722 行），observation 取的是退回當下的位置，本來就隨位置而變。
- single-intent 模式下，find、go_to、wait、done 由程式呼叫，LLM 看不到結果。只有退回多輪時，第一則訊息的 `single_intent.executed` 會帶出已執行的步驟（類別、near、是否到達），不含距離。

## 對論文分析的影響（推論）

- 比較兩次執行時，上表「隨目前位置 = 是」的欄位不能逐欄比對，除非兩次的位置軌跡相同。這與 CLAUDE.md「牆鐘欄位不能逐欄比對」的教訓同類。
- find_ref=current 的 S0 與 S1 回合，LLM 看到的 find 距離本來就不同。所以 S1 的效果包含「LLM 看到不同距離」這個成分。instruction 與 committed 消除了 find 的部分，但 go_to、wait、done、verify 的距離仍然不同。
