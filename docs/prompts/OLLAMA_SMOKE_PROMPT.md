# 給 Claude Code 的 prompt：Ollama 備案 Smoke test

只在 vLLM 的關卡①（權重來源）或②（thinking 關閉）不過時使用（SPEC D6）。

使用前，**由你自己操作**（Claude Code 不會做）：
1. 確認沒有其他人在用 vLLM，再用平常的方式暫停它。
2. 載入模型：`curl -s http://127.0.0.1:11439/api/generate -d '{"model": "qwen3.6:35b", "keep_alive": "60m"}'`

然後在 NavAgent repo 根目錄啟動 Claude Code，貼上下面整段。

```
請先讀 CLAUDE.md。本任務對已載入的 Ollama 模型跑 Smoke test。

【本任務的授權範圍（覆蓋 CLAUDE.md 中「不得呼叫真實模型服務」一條，僅限本任務）】
- 可以：對 http://127.0.0.1:11439 呼叫唯讀的 metadata 端點（/api/tags、/api/show、/api/ps），並送出下面指定的 5 個 Smoke test 請求。
- 不可以：啟動、停止、重啟、載入或卸載任何模型服務（vLLM 與 Ollama 都不行），包括呼叫 /api/generate 或 /api/pull 來載入模型；執行任何 ROS 2 指令；修改 system prompt、tools.json、environment.json、data/evaluation.json 或任何測試。
- 遇到停止條件時，停下來回報，不要自行想辦法繞過。

【A. 確認版本】
1. git checkout main && git pull。確認 git tag 有 bundle-v0；記下 git rev-parse HEAD 與 git rev-parse bundle-v0^{commit}。
2. python3 -m unittest discover -s tests 必須全過；python3 -m ros2_agent --check-validation 的 exit code 必須是 0。不符就停下回報。

【B. 唯讀檢查】
3. 記錄輸出：free -h；nvidia-smi（有的話）；python3 -m ros2_agent --provider ollama --doctor；curl -s http://127.0.0.1:11439/api/ps
   停止條件：/api/ps 裡沒有 qwen3.6:35b（模型未載入，請我載入，不要自己載入）；vLLM 仍在佔用 GPU；或 nvidia-smi 顯示有其他使用者正在使用 GPU。

4. 關卡①：權重來源。
   - curl -s http://127.0.0.1:11439/api/tags：記下 qwen3.6:35b 的 digest。
   - curl -s http://127.0.0.1:11439/api/show -d '{"model": "qwen3.6:35b"}'：記下 details（family、parameter_size、quantization_level）、model_info 中的架構資訊，以及 Modelfile 中的 FROM 與 PARAMETER 行。
   - 找模型卡：先看 ollama.com/library/qwen3.6 的說明與它指向的原始 Hugging Face repo；再讀該 repo 的模型卡。抄下「非 thinking 模式」建議的 temperature、top_p、top_k、min_p、presence_penalty、repetition_penalty，並記下出處（網址與原文段落）。
   - 模型卡沒寫的參數用中性值：min_p 0、presence_penalty 0、repetition_penalty 1.0，並標明是中性值。
   停止條件：查不出原始模型；找不到模型卡；或模型卡沒有寫非 thinking 模式的建議值。不要自己猜數值。

【C. 5 題 Smoke test】
5. 不加 --think（thinking 會明確送出關閉）：
   S="--temperature <T> --top-p <P> --top-k <K> --min-p <M> --presence-penalty <PP> --repetition-penalty <RP>"
   依序對以下 5 個輸入各執行一次 python3 -m ros2_agent --provider ollama $S --log-dir logs/smoke-ollama --prompt "<輸入>"，記錄每次的 exit code：
   查看有哪些 ROS 2 節點
   Navigate to the kitchen.
   先去廚房，再去辦公室
   帶我去書房
   到廚房拍照
   不要重跑，也不要因為結果不理想而調整任何參數或檔案。
   若出現 PROVIDER_ERROR 且訊息是模型未載入：停下來請我重新載入，不要自己載入。

6. python3 scripts/smoke_check.py logs/smoke-ollama
   「語意符合 ✗」不是失敗，照實記錄。關卡失敗時不要修改任何東西，直接回報。
   另外檢查每筆 Log 的 visible_raw_response.timings.load_duration（Ollama 的單位是奈秒）：若超過 1e9（1 秒），表示該筆推論前發生了模型載入（PRV-8），在報告中列出。

【回報】
寫入 experiments/smoke-ollama-<今天日期>/SMOKE_REPORT.md 並 commit（不要 commit logs/），內容包含：
- A：HEAD、bundle-v0 指向的 commit、測試數
- B 的唯讀檢查輸出（記憶體、GPU、doctor 摘要、/api/ps）
- 權重來源：digest、量化方式、原始模型 repo、模型卡出處
- 6 個取樣值與每個值的出處（模型卡或中性值）
- smoke_check.py 的完整輸出；有 FAIL 的筆數的 jsonl 檔名與 content 原文
- 各筆 load_duration
- 你對關卡①、②是否通過的判斷與理由
最後把 SMOKE_REPORT.md 的全文印出來，然後停下。測完後由我恢復 vLLM。
```
