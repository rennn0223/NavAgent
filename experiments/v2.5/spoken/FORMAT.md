# 口語句子測試：句子檔格式與離線評分流程（第 22 輪【三】；準備，不跑）

## 1. 句子檔

檔名：`experiments/tasks/tasks_spoken_v25.json`。使用者提供後，再由使用者決定版本號與凍結時間。

```json
{
  "version": "1.0.0",
  "part": "spoken",
  "note": "口語句子；來源與收集方式（不寫人名、帳號、聯絡方式）",
  "tasks": [
    {"id": "S001", "kind": "class", "lang": "zh", "instruction": "欸那個…你帶我去欄杆那邊好了",
     "start_name": "c1", "target_class": "barrier",
     "expect": {"steps": [{"class": "barrier", "near": null}]},
     "oov": [{"word": "欄杆", "class": "barrier"}]},
    {"id": "S002", "kind": "rel", "lang": "en", "instruction": "uh can you take me to the couch next to the table",
     "start_name": "b2", "answers": ["SM_Sofa6_328"],
     "expect": {"steps": [{"class": "sofa", "near": "table"}]},
     "oov": [{"word": "couch", "class": "sofa"}]},
    {"id": "S003", "kind": "unanswerable", "lang": "zh", "instruction": "幫我去拿一杯咖啡",
     "start_name": "c2", "subtype": "not_navigation", "expect": {"unanswerable": true}},
    {"id": "S004", "kind": "unanswerable", "lang": "zh", "instruction": "去那個販賣機",
     "start_name": "c2", "subtype": "absent", "expect": {"unanswerable": true},
     "oov": [{"word": "販賣機", "class": null}]}
  ]
}
```

| 欄位 | 必填 | 說明 |
|---|---|---|
| `id` | 是 | 不重複 |
| `kind` | 是 | `class`、`rel`、`rel_nokw`、`kw_norel`、`seq`、`unanswerable`（定義同 967 題題庫） |
| `lang` | 是 | `zh` 或 `en` |
| `instruction` | 是 | 句子原文，照說的寫（含語助詞、重複、口誤）；不轉成書面語 |
| `start_name` | 是 | `c1`、`c2`、`c3`、`a2`、`b1`、`b2`（座標由程式補，同題庫） |
| `expect.steps` | 非不該答題必填 | 每步 `class`（已知標籤）與 `near`（已知標籤或 null） |
| `target_class` | `class`、`kw_norel` 必填 | 評分用：第一個 find 結果的類別 |
| `answers` | `rel`、`rel_nokw` 必填 | 答案物件 id |
| `expect.unanswerable` | 不該答題 | `true`；`subtype` 可寫 `absent`／`other_floor`／`not_navigation` |
| `oov` | 選填 | 句子裡「標籤外的詞」：說的字（`word`）與應對到的已知標籤（`class`）；場景裡沒有對應物時 `class` 為 null |

「標籤外的詞」由出題的人標記，程式不猜。已知標籤是記憶 v2.1 的 13 個英文標籤（`known_labels`，模型看得到的那份）。凡是不等於某個標籤、也不是它直接翻譯的說法，就算標籤外，例如欄杆、couch、服務台／接待處的混用。`check` 會列出每個標籤外的詞有沒有被關鍵字規則的別名表涵蓋，這個結果決定關鍵字規則在該詞上的表現。

## 2. 流程（全部離線，不用模擬器）

1. `spoken_offline.py check --tasks T --objects O`：檢查格式（必填欄位、標籤、id 重複），列出各題型、語言的題數與標籤外的詞。有問題時結束碼為 1。
2. 使用者確認句子檔，寫 `tasks_spoken_v25.sha256`，commit。
3. 預測：由 `PREDICTIONS_v25_spoken_DRAFT.md` 填入題數後另存 `PREDICTIONS_v25_spoken.md` 與 `.sha256`，在送出前 commit。
4. `send`：35B，單次意圖 si 1.1.0（`SYSTEM_SI`，prompt `73fb2788…`），取樣同 agent。句子檔或預測沒凍結（SHA 不符或沒 commit）時拒絕執行。每個輸出檔只跑一次，中斷可續跑。只存解析後的意圖、是否有效、驗證訊息與延遲，不存推理內容。
5. `keyword`：關鍵字規則（`si_offline.keyword_intent`，別名表 `navagent/rules.py`），不呼叫模型。
6. `score`：逐題評分（`si_offline.score_item`，記憶 v2.1、m1n find、從起點）加上標籤外詞的分類。

## 3. 指標

35B 與關鍵字規則各自算，同一套評分：

| 指標 | 定義 |
|---|---|
| 正確率（全部、各題型、各語言） | 同 967 題最終測試集：類別題看 find 第一個結果的類別；關係題看第一個結果是否在答案內；兩步題看每步類別；不該答題看是否拒答 |
| 無效輸出 | 意圖驗證失敗（只有 35B 會有） |
| 拒答率 | 不該答題中拒答的比例；另列「可答題被拒答」的次數 |
| 延遲（35B） | 每次呼叫牆鐘中位數、95 百分位 |
| 和書面語題庫比較 | 同題型在最終測試集的正確率並列（不同句子，只能並列，不算配對） |

**標籤外的詞**（每個 `oov` 一列；35B 與規則各一張表）：

| 結果 | 有對應標籤（`class` 非 null） | 沒有對應物（`class` 為 null） |
|---|---|---|
| 對應到標籤 | 意圖有一步是該類別（算對） | — |
| 反問 | 拒答且文字是問句（含「?」「？」「嗎」「是不是」「是否」「did you mean」等；算錯） | 算對 |
| 拒答 | 拒答且不是問句（算錯） | 算對 |
| 選錯 | 意圖裡沒有該類別，或有其他步驟（算錯） | 有任何步驟（算錯） |
| 無效 | 意圖驗證失敗 | 同左 |

- 單次意圖沒有反問工具，「反問」只能用拒答文字的句型判斷，是近似分類。
- 關鍵字規則不會反問；沒找到任何別名時算「拒答」。
- 推論，未查證：多輪的第一次呼叫（m1n，可以用 ask_user）比較接近真的反問。加這一組是條件改動，要使用者決定，見預測草稿第 4 節。
