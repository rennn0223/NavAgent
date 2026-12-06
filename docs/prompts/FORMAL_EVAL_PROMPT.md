# 給 Claude Code 的 prompt：正式評測（A／B × k = 3）＋ Replay

使用前提（都要成立）：
- Smoke test 關卡①、②通過，`SMOKE_REPORT.md` 已確定 provider 與 6 個取樣值。
- PR #2（任務 9）、#3（knowledge）、#4（Replay）、#6（LOG-9）已合併，並在合併後的 main 打 tag `bundle-v1`。
- 跑過之後，**不能再依結果修改期望答案**（預先註冊）。

把下面 `<…>` 換成 `SMOKE_REPORT.md` 的值後，在 NavAgent repo 根目錄啟動 Claude Code，貼上整段。

```
請先讀 CLAUDE.md。本任務跑一次正式評測與 Replay。

【授權範圍（覆蓋 CLAUDE.md 中「不得呼叫真實模型服務」一條，僅限本任務）】
- 可以：對已在運行的 <PROVIDER>（<ENDPOINT>）送出 --evaluate 產生的請求，以及唯讀的 metadata 端點。
- 不可以：啟動、停止、重啟、載入或卸載任何模型服務；執行任何 ROS 2 指令；修改任何程式、資源、資料集或測試；重跑評測；因結果調整任何參數。
- 遇到停止條件時，停下來回報。

【A. 凍結版本】
1. git checkout bundle-v1。確認 git status --porcelain 沒有輸出（工作區乾淨）；有輸出就停下回報。
2. python3 -m unittest discover -s tests 全過；python3 -m ros2_agent --check-validation exit code 0。不符就停下回報。
3. python3 -m ros2_agent --provider <PROVIDER> --doctor：configured_model_available 必須是 true（Ollama 另看 /api/ps 已載入）。nvidia-smi 顯示有其他使用者在用 GPU 就停下回報。

【B. 正式評測】
4. 執行（一次，不重跑）：
   S="--temperature <T> --top-p <P> --top-k <K> --min-p <M> --presence-penalty <PP> --repetition-penalty <RP>"
   python3 -m ros2_agent --evaluate --provider <PROVIDER> $S --trials 3 --order-seed 0 \
     --knowledge ros2_agent/resources/ros2_knowledge.md \
     --git-commit "$(git rev-parse HEAD)" \
     --git-dirty "$([ -z "$(git status --porcelain)" ] && echo false || echo true)" \
     > /tmp/eval_report.json
   記下 exit code 與花費時間。
5. 從 /tmp/eval_report.json 讀 run_dir、run_status、formal、audit_incomplete、missing_sampling_parameters。
   停止條件：run_status 不是 COMPLETE、formal 不是 true、或 audit_incomplete > 0。照實回報，不要重跑。

【C. Replay】
6. python3 -m ros2_agent --replay <run_dir> --cases data/evaluation.json --git-commit "$(git rev-parse HEAD)" > /tmp/replay_report.json
   每個 arm 的 status_differs_from_log 應為 0；不是 0 就列出那些題目。

【回報】
寫入 experiments/eval-<今天日期>/EVAL_REPORT.md 並 commit（不要 commit runs/ 或 logs/；把 run_dir 路徑寫在報告裡），內容包含：
- 版本：bundle-v1 commit、provider、模型識別（manifest 的 model_configuration）、6 個取樣值
- run_status、formal、樣本數、花費時間
- 每個 arm：status_counts、decision accuracy（含依預期決策分類）、exact call match、tool sequence match、contract compliance、end-to-end success，全部附分子／分母
- pass^k 與 A／B 成對差異（A 全過而 B 沒有、B 全過而 A 沒有的題數與題目 id）
- Replay 每個 arm：invalid_proposal_rate、false_rejection、semantic_escape、shown_without_validation、blocked_by_validation
- 延遲：model_latency_seconds 的中位數與最大值（每個 arm）；有 usage 時，A 與 B 的平均輸入 token 差
- end_to_end_success 為 false 的題目清單（id、arm、trial、system_status、model_decision）
不要寫結論或建議；只列數字與清單。最後把 EVAL_REPORT.md 全文印出來，然後停下。
```
