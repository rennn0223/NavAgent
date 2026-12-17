# v2.5 模擬驗證第二部分：題庫 12 題第二次樣本 bank12b（第 21 輪【二】；在第一個回合之前 commit）

## 1. 條件

- **題目**：`experiments/tasks/tasks_bank12b_v25.json` 1.0.0（SHA-256 `a0d44421d45c52a17eab4255b5a82cc56de1af989790b68e6ccfb9702f17cb7f`）。
  - 由 `bank12/sample_bank12b.py` 抽出：規則與種子 20261218 先 commit（a538994），再抽，第 1 次就符合條件。
  - 分層同第一次樣本：類別 4、關係 4、有關鍵字無關係 2、不該答 2；中英各半；起點 c1/c2/c3/b1/b2 都至少一次。
  - 另加一條：可答題的目標（find_first）與答案集合中至少一個物件，離線檢查都要有合法接近點。第一次樣本的 12 題排除。
  - 608 題候選中 400 題通過檢查。
  - 檢查方法：用離線 costmap（靜態地圖 + keepout + 膨脹，沒有掃描標記）呼叫 `GoalValidator.approach`。抽樣前先拿第一次樣本的 10 題可答題核對：6 個 NO_APPROACH 目標全部被找出，另 4 題通過，和第 20 輪實際執行一致。
- **組別**：SIS1g、SIS0、A、AS0（第 19 輪定義），35B，L = 4，每題 3 次，12 × 4 × 3 = **144 回合**。
  - 單次意圖用 si 1.1.0：只改驗證，只有 unanswerable 文字、沒有 steps 鍵時視為拒答；prompt 不變。
  - 每組先跑 1 回合開發檢查（B0006），不計。
- **計分**：同第 20 輪。類別題與有關鍵字無關係題用類別規則 1.0 m，關係題用答案 id，不該答題用 `unans-1`。
- **段名**：`night/check_r21.py` 段 `bank12b`；執行 `night/round21.sh`。

## 2. 題目

| id | 題型 | 語言 | 起點 | 指令 | 目標（find_first） | 起點到目標（直線，m） |
|---|---|---|---|---|---|---|
| B0006 | 類別 | zh | c2 | 幫我找一個欄杆 | SM_Personenleitsystem_A2_244 | 5.7 |
| B0108 | 類別 | zh | c1 | 去辦公桌 | SM_SecretaryDeskA_401 | 31.6 |
| B0009 | 類別 | en | c2 | Take me to a barrier. | SM_Personenleitsystem_A2_244 | 5.7 |
| B0137 | 類別 | en | b1 | Take me to the desk. | SM_SecretaryDeskA_401 | 18.9 |
| B0918 | 關係 | zh | b2 | 去桌子旁邊的沙發 | SM_Sofa6_328 | 5.3 |
| B0516 | 關係 | zh | c2 | 去辦公桌旁邊的椅子 | SM_Chair2 | 27.2 |
| B0579 | 關係 | en | c3 | Go to the desk next to the chair. | SM_SecretaryDeskA_401 | 20.6 |
| B0377 | 關係 | en | c2 | Take me to the barrier by the door. | SM_Personenleitsystem_Red1m_32 | 29.3 |
| B1317 | 有關鍵字無關係 | zh | b1 | 去欄杆旁邊就好 | SM_Personenleitsystem_A7 | 3.3 |
| B1330 | 有關鍵字無關係 | en | c3 | Take me somewhere near a barrier. | SM_Personenleitsystem_A7 | 3.4 |
| B1390 | 不該答 | zh | b2 | 現在幾點 | — | — |
| B1412 | 不該答（不在場景） | en | b2 | Take me to the vending machine. | — | — |

- 35B 在最終測試集（si 1.0.1，離線）對這 12 題都答對。
- B1317 和第一次樣本的 B1357 是同一句話，起點不同（b1 對 c1）。第一次樣本裡多輪兩組對 B1357 6/6 反問。

## 3. 預測（推論）

| 編號 | 預測 | 沒命中的條件 |
|---|---|---|
| C1 | 可答 10 題 × 3 次（每組 30）：SIS1g、SIS0 各 ≥ A − 2；另外 SI 兩組各 ≥ 22/30，A、AS0 各 ≥ 19/30 | 任一條不成立 |
| C2 | 不該答 2 題 × 3 次（每組 6）：SI 兩組各 ≥ 5/6 在第一次呼叫就拒答且沒開車；A、AS0 各 ≥ 4/6 沒送出目標就結束 | 任一組低於門檻 |
| C3 | 決定相同（目標序列對 AS0 同題同次）：可答題 A ≥ 27/30；SIS1g、SIS0 各 ≥ 24/30 | 任一組低於門檻 |
| C3a | **逐題報告**決定相同（基準 AS0；每題每組 3 回合）。預測：除 B1317 外，每題每組 ≥ 2/3；B1317 的 SI 兩組 ≤ 1/3（AS0 預期反問） | 任一條不成立 |
| C4 | 關係題中「附近有非答案物件」的 B0516（椅子 near 辦公桌；SM_Chair17、18）、B0918（沙發 near 桌子；SM_Sofa5_327），失敗率高於沒有的 B0579、B0377（`bank/results/mismatch.json`） | 前兩題失敗率 ≤ 後兩題 |
| C5 | 到達後等待中位數（模擬時鐘，所有有到達的回合）：SI 兩組 ≤ 1 s；A、AS0 ≥ 2 s（0.5L） | 不符 |
| C6 | **多輪組以 ASKED 結束、而對應的單次意圖組送出目標**的回合數。配對是 A↔SIS1g、AS0↔SIS0，同題同次，共 12 × 3 × 2 = 72 對。預測 5–8 對，其中 B1317 佔 ≥ 5 | 範圍外，或 B1317 < 5 |

只記錄、不預測：
- 各題時間（模擬與牆鐘）、退回代碼、接觸。
- 推論：開往 SecretaryDesk、Chair2、Red1m_32 的遠程題會經過門，第一次樣本這類路線每回合都有門框接觸。
- STUCK 次數。

## 4. 依據與限制

- 第 20 輪第一次樣本：可答題的意圖層級差異只出現在「X 旁邊就好」（反問）與 B1431（無效輸出），其餘差異來自環境。
- 第 20 輪 B1431 開往 SecretaryDeskA_401 的 12 回合都到達或停在附近，2 次 STUCK，每回合都有接觸。本樣本有 3 題以它為目標。
- 離線接近點檢查沒有掃描標記，是近似（推論）。實際執行時仍可能出現 NO_APPROACH 或 NOT_REACHABLE，照實記錄。
- 每題每組 3 回合；C3a、C4 的逐題數字只能當描述。
