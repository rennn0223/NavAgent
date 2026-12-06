# NavAgent 進度

更新：2026-12-03。規範以 `SPEC.md` 為準；決策見 SPEC §19（D0～D15）。

## 已完成

| 項目 | 位置 |
|---|---|
| 規範 v1.0、D0～D15 | `SPEC.md` |
| PR1～PR7：狀態模型、嚴格解析、先寫後顯示、終端過濾、取樣與 thinking 明確送出、白名單 context、評測 run | main `deb4c65` |
| PR8：D15 別名移到 Fixture、B2～B4、N1～N3、N5；資料集 v0.3.1；`scripts/smoke_check.py` | PR #1，main `854be4a` |

## 進行中

| 項目 | 狀態 | 位置 |
|---|---|---|
| `bundle-v0` tag | 待打在 `854be4a`（Smoke test prompt 第 3 步） | — |
| Smoke test（關卡①權重來源、②thinking 關閉） | 待使用者在本地執行 | `experiments/smoke-<日期>/SMOKE_REPORT.md` |
| 任務 9：`after_timeout`、互動標頭、2000 字元上限、用法錯誤 exit 64 | PR 已開，Smoke test 後合併 | PR #2 |
| `ros2_knowledge.md`（arm B）草稿；檔頭註解載入時去除 | 草稿 PR，待審核內容 | PR #3 |
| Replay（EXP-2）：`--replay RUN_DIR` | PR 已開，Smoke test 後合併 | PR #4 |
| LOG-9 遮罩：金鑰與憑證樣式 | PR 已開，Smoke test 後合併 | PR #6 |

## 之後

1. 若關卡①或②不過：改用 Ollama `qwen3.6:35b`（D6；需使用者暫停 vLLM）。
2. 正式評測：首個 provider 上 A／B × k = 3，`formal: true`。跑過真實模型後，不再依結果修改期望答案。
3. Replay 量測 RQ3：非法提案率、誤攔率、語意逃逸率。
4. 依 SPEC 附錄 B 的分類做失敗分析，一次只驗證一個介入（P2 清單見 SPEC §20）。

## 已知限制

- `provider=openai` 會送出 vLLM 專用欄位，真正的 OpenAI API 會回 400（P2）。
- 兩個預覽指令已對照 Jazzy 原始碼查核，語法成立（`docs/COMMAND_CHECK.md`）。未來若要實際執行：`tf2_echo` 沒有次數限制、會持續輸出；`_action/status` 在無發布者時需明寫型別或加逾時。
- 期望答案與人工判定由同一人做；主觀題建議抽樣請第二人複審。

## 審查紀錄

- `docs/reviews/SPEC_REVIEW.md`：對原始長規格的審查（2026-12-01）
- `CODE_REVIEW.md`：對 `20dd314` 的程式審查與 PR1～PR7 計畫（2026-12-02）
- `docs/reviews/PR_REVIEW.md`：對 PR1～PR7 的審查，含任務 8、9 指令（2026-12-02）
- `docs/reviews/ROS2_AGENT_CODE_REVIEW.md`：更早的原始碼審查稿
