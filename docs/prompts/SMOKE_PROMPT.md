# 給 Claude Code 的 prompt：確認 PR8 → 打 tag → Smoke test

使用前：先在 GitHub 合併 PR #1（https://github.com/rennn0223/NavAgent/pull/1）。之後在 NavAgent repo 根目錄啟動 Claude Code，貼上下面整段。不需要再下載 patch 或 smoke_check.py。

```
請先讀 CLAUDE.md。本任務分兩部分：A 確認 PR8 已在 main 並打 tag；B 對已在運行的 vLLM 跑 Smoke test。

【本任務的授權範圍（覆蓋 CLAUDE.md 中「不得呼叫真實模型服務」一條，僅限本任務）】
- 可以：對已在運行的 vLLM（http://127.0.0.1:8001/v1）呼叫唯讀的 metadata 端點，並送出下面指定的 5 個 Smoke test 請求。
- 不可以：啟動、停止、重啟或載入任何模型服務（vLLM 與 Ollama 都不行）；執行任何 ROS 2 指令；修改 system prompt、tools.json、environment.json、data/evaluation.json 或任何測試。
- 遇到下面列出的停止條件時，停下來回報，不要自行想辦法繞過。

【A. 確認版本、打 tag】
1. cd 到 repo 根目錄。git checkout main && git pull。確認 PR #1（PR8）已合併：git log --oneline -3 要看到 "Add smoke-test log checker" 與 "PR8: bundle consistency"，且 scripts/smoke_check.py 存在；不符就停下回報。
2. 執行 python3 -m unittest discover -s tests，必須 82 項全過；執行 python3 -m ros2_agent --check-validation，exit code 必須是 0。任一不符就停下回報，不要改程式或測試。
3. 若 git ls-remote --tags origin bundle-v0 沒有結果：git tag -a bundle-v0 -m "Baseline bundle v0: SPEC D0-D15, dataset 0.3.1" && git push origin bundle-v0。已存在就確認它指向目前 main HEAD，不是就停下回報。

【B. Smoke test】
4. 唯讀檢查並記錄輸出：free -h；nvidia-smi（有的話，記下 GPU 記憶體與是否有其他使用者的程序）；python3 -m ros2_agent --provider vllm --doctor；curl -s http://127.0.0.1:8001/v1/models
   停止條件：--doctor 的 configured_model_available 不是 true，或 nvidia-smi 顯示有其他使用者正在使用 GPU。

5. 關卡①：權重來源。從 /v1/models 的 root 找出：
    - 原始模型的 Hugging Face repo 名稱
    - revision（root 路徑中 snapshots/ 後面的 hash；或 ~/.cache/huggingface/hub/models--<組織>--<名稱>/refs/main 的內容）
    - 量化方式（看 config.json）
    再找模型卡：優先讀 root 目錄內的 README.md，沒有的話才上網找該 repo 的模型卡。從模型卡抄下「非 thinking 模式」建議的 temperature、top_p、top_k、min_p、presence_penalty、repetition_penalty，並記下出處（檔案路徑或網址，以及原文段落）。
    模型卡沒寫的參數用中性值：min_p 0、presence_penalty 0、repetition_penalty 1.0，並標明是中性值。
    停止條件：查不出原始模型或 revision；找不到模型卡；或模型卡沒有寫非 thinking 模式的建議值。這些情況都要回報給我，不要自己猜數值。

6. 跑 5 題，不加 --think（thinking 會明確送出關閉）：
    S="--temperature <T> --top-p <P> --top-k <K> --min-p <M> --presence-penalty <PP> --repetition-penalty <RP>"
    依序對以下 5 個輸入各執行一次 python3 -m ros2_agent --provider vllm $S --log-dir logs/smoke-vllm --prompt "<輸入>"，並記錄每次的 exit code：
    查看有哪些 ROS 2 節點
    Navigate to the kitchen.
    先去廚房，再去辦公室
    帶我去書房
    到廚房拍照
    不要重跑，也不要因為結果不理想而調整任何參數或檔案。

7. 執行 python3 scripts/smoke_check.py logs/smoke-vllm
    「語意符合 ✗」不是失敗，照實記錄即可。關卡失敗（例如 content 含 <think>、TRUNCATED、CONTRACT_ERROR）時，不要修改任何東西，直接進入回報。

【回報】
寫入 experiments/smoke-<今天日期>/SMOKE_REPORT.md 並 commit（不要 commit logs/），內容包含：
- A 部分每一步的結果：main HEAD、測試數、tag 是否已推送
- 第 4 步的唯讀檢查輸出（記憶體、GPU、doctor 摘要、/v1/models）
- 權重來源：repo、revision、量化方式、模型卡出處
- 使用的 6 個取樣值與每個值的出處（模型卡或中性值）
- smoke_check.py 的完整輸出
- 有 FAIL 的那幾筆：jsonl 檔名，以及 visible_raw_response 的 content 原文
- 你對關卡①、②是否通過的判斷與理由
最後把 SMOKE_REPORT.md 的全文印出來，然後停下。
```

說明：

- 這段 prompt 只為這次任務開一個很窄的例外：允許呼叫已在運行的 vLLM。
- 模型卡沒寫非 thinking 模式的值時，它會停下來問，不會自己猜。
- 不含 Ollama 備案，因為改用 Ollama 必須先由使用者決定並暫停 vLLM。
- PR #1 還沒合併時，第 1 步會停下。
