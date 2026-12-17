# 4B 服務啟動設定（第 20 輪第二部分；使用者核准「只這一次」，2026-12-17；啟動前 commit）

## 啟動指令（原樣，不加參數）

    experiments/v2.4/takeover/serve_4b.sh

`serve_4b.sh`（第 14 輪 commit，本輪不改）的完整內容就是本次的啟動設定：

| 項目 | 值 |
|---|---|
| 容器名稱 | `navagent-4b`（`--restart no`，不會自動重啟） |
| 映像 | `sha256:94aeafe6f68025715a69df5f052e121a1ff11880cb3921d65ed9f13504f4d32e`（`vllm/vllm-openai@sha256:61491ab159c9dfb39994afc38e6994804bd849a2def3430406f630ba375559dc`，與 35B 服務同一映像） |
| 模型 | `Qwen/Qwen3.5-4B` |
| HF revision | `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`（本機快取已有，`HF_HUB_OFFLINE=1`，不下載） |
| 綁定 | `--host 127.0.0.1 --port 8002`（只綁回環位址；`--network host` 下仍只聽 127.0.0.1） |
| vLLM 參數 | `--trust-remote-code --tensor-parallel-size 1 --max-model-len 8192 --disable-flashinfer-autotune --kv-cache-dtype nvfp4 --gpu-memory-utilization 0.15 --kv-cache-memory 3221225472 --max-num-seqs 2 --api-server-count 1 --limit-mm-per-prompt '{"image":4,"video":0}' --quantization fp8 --reasoning-parser qwen3` |
| 環境變數 | `VLLM_USE_RUST_FRONTEND=1`、`HF_HUB_OFFLINE=1` |
| 其他 | `--gpus all --ipc host --shm-size 64m --security-opt label=disable`；掛載 `~/.cache/huggingface` |

35B 服務（`qwen4-vllm`，127.0.0.1:8001）不動。

## 記憶體餘量（啟動前確認）

- 第 14 輪實測（模擬器、Nav2、35B 同時在跑）：啟動前可用 34.2 GB；4B 載入後穩定約 21.4 GB；載入期間最低 18.0 GB。也就是 4B 約占 13 GB，載入時最多多占 16 GB。
- 本輪啟動前（模擬器、Nav2、35B 都在跑）：MemAvailable 34.8 GB（15:35Z，`/proc/meminfo`）。
- 判斷：預期載入期間最低約 18 GB，穩定約 21 GB，足夠。
- 停止規則：
  - 啟動前 MemAvailable < 28 GB：不啟動，回報；
  - 載入或執行期間 MemAvailable < 8 GB：停掉 4B（`docker stop navagent-4b && docker rm navagent-4b`），不動 35B，回報。

## 收尾

跑完（檢查 (b) 48 回合、4B 單次意圖 54 回合、最終測試集 4B）後：`docker stop navagent-4b && docker rm navagent-4b`，確認 35B `/health` 200、MemAvailable 回到啟動前水準，再跑一次 L1 檢查（35B、sofa-behind 一回合）。
