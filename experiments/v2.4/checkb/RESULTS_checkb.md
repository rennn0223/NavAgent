# 檢查 (b)：詞表、新題目與離線驗證（第 16 輪）

使用者第 16 輪決定：檢查只做 (b)，(a) 不做。今晚不影響正式輪，只做到離線驗證；不開車、不啟動 4B。

## 1. 新凍結的關係題（在實作之前凍結）

`experiments/tasks/tasks_rel_v24.json` 1.0.0，SHA-256 `ac62055cdac60da30cc98d42e8a4ae7dea80d174597d2633d049de7c35e74446`（ac18c48，比檢查的實作早）。產生方式見 `build_rel.py`；答案用 N/K 規則（可見的目標類別物件，與可見的參考物件外框距離 ≤ 1.5 m，oracle 記憶 v2.1）。

| 題 | 指令 | 目標 ← 參考 | 起點 | 答案 | 沒有 near 時第一名 |
|---|---|---|---|---|---|
| Q1 | 帶我去接待櫃台附近的欄杆 | barrier ← reception desk | c2 | A1_241、A7、A_238 | A2_244（非答案） |
| Q2 | Take me to the door near the information desk. | door ← information desk | c1 | BP_DoorGlassDecor_377 | BP_ToiletDoor_511 |
| Q3 | 去靠近門口的服務台 | information desk ← door | c3 | InformationDesk_A_232 | InformationDesk_B_235 |
| Q4 | Go to the barrier beside the potted plants. | barrier ← plant | c3 | A2_244、A3、A4、A5、A8、A9 | A7 |
| Q5 | 我想坐在盆栽旁的沙發上 | sofa ← plant | c1 | Sofa4、5、6、8、11、12 | Sofa9 |
| Q6 | Find the table close to the sofas. | table ← sofa | c3 | TableC6 | TableRound_corner4 |

- 6 個（目標，參考）組合都沒出現在 N/K、開發集 M3、Gate 1 relations_v2。
- 每題離線檢查過：沒有 near 時第一名不是答案，有 near 時第一名是答案。
- 還沒做純導航探測（等核准）。

## 2. 詞表（只取自開發集與 Gate 1 的關係指令）

`navagent/rules.py` 的 `RELATION_WORDS_ZH`、`RELATION_WORDS_EN`；`tests/test_relation_check.py` 檢查每個詞都出現在這些來源中，且每句來源都被偵測到。

| 詞 | 來源指令 |
|---|---|
| 旁邊 | l2-plant-by-reception「去接待櫃台旁邊的盆栽」；l2-plant-by-sofa「帶我去沙發旁邊的植物」；r2-chair-by-desk-zh「去辦公桌旁邊的椅子」；r2-plant-by-door「去門旁邊的植物」；r2-chair-by-infodesk「去服務台旁邊的椅子」；r2-sofa-by-barrier-zh「帶我去紅色圍欄旁邊的沙發」 |
| 旁的 | r2-desk-by-shelf「帶我到書架旁的辦公桌」 |
| 附近 | r2-sofa-by-reception「我想坐在接待櫃台附近的沙發上」 |
| next to | l2-sofa-by-barrier「Go to a sofa next to the red rope barrier.」；r2-chair-by-desk「Take me to the chair next to the desk.」；r2-shelf-by-door「Go to the shelf next to the door.」 |
| near | r2-plant-by-reception-en「Go to the plant near the reception desk.」；r2-desk-by-plant「Go to the desk near the plant.」 |
| beside | r2-cabinet-by-infodesk「Find the cabinet beside the information desk.」 |
| by the | r2-box-by-shelf「Take me to the box by the shelf.」 |
- 中文用子字串比對，英文用整字比對（和閘門 G2 同一個函式）。
- 刻意不用閘門 G2 的整份詞表：其中的「那邊」等指示詞會讓 sofa-behind 被擋（PROPOSAL_checks.md）。
- **對新題目的涵蓋（只是比對結果，不據此改詞表）**：Q1、Q2、Q4、Q5 有偵測到；**Q3「靠近」、Q6 "close to" 不在詞表中，檢查不會觸發**。這兩題是故意用來量詞表外的關係詞。

## 3. 實作（預設關閉）

- 選項 `Agent(relation_check=True)`／runner `--relation-check`。只允許有 near 的工具組（m1n、m3），m1 會報錯。
- 觸發條件：指令含詞表中的詞，而且 find 沒帶 near。
- 觸發時不執行 find，回固定訊息 `{"error": "NEAR_MISSING", "note": "The instruction places the target next to another object. Call find again with near set to that object."}`。
- 同一回合只擋一次：之後的 find 照常執行，即使仍然沒帶 near。
- 每次攔截記一筆 `relation_check` 事件；manifest 只在開啟時多一個 `relation_check` 欄位（詞表、訊息、上限）。
- 關閉時的行為、log 與 manifest 都和現在相同（測試）。system prompt 不變。
- **開啟就是條件改動**：LLM 看到的工具結果會變。

## 4. 離線驗證（`offline_checkb.py` → `offline_checkb.json`）

**資料**：第 14 輪一致性測試。v2.3 正式輪的 1393 個決策點，由 4B 與 35B 各重答一次，再加上正式輪 35B 自己的呼叫。這裡只看第一輪的呼叫。

| | 4B | 35B 重答 | 35B 正式輪 |
|---|---|---|---|
| 關係題第一輪（N/K，144） | find 沒帶 near **35**，**攔到 35**；有 near 109，誤擋 0 | 有 near 144，誤擋 0 | 有 near 144，誤擋 0 |
| 非關係指令第一輪（主要 4 題 + info-desk，180） | 誤擋 **0**（find 148；6 個無效回覆） | 誤擋 0 | 誤擋 0 |

- **37 次和 35 次的差**：第 14 輪的 37 次是「第一輪 find 的目標和 35B 不同」。其中 35 次是漏掉 near；另外 2 次（N1）有帶 near，但寫成 "coffee table"（記憶裡沒有這個標籤），不是漏掉關係，檢查不會也不該攔。所以攔截率是 **35/35 次漏掉 near**，換成第 14 輪的分母是 35/37。
- 套用到全部 1393 個決策點，數字也一樣：35B 誤擋 0，非關係指令誤擋 0。
- **限制（推論）**：攔到之後 4B 會不會改帶正確的 near，離線無法知道。要量這點，需要在模擬器上實測（另外核准）。
