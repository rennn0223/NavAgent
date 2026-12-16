#!/usr/bin/env bash
# Round 14 (user decision 2026-12-16, item 2): second vLLM container for Qwen3.5-4B beside qwen4-vllm (which is not
# touched). Bound to 127.0.0.1:8002 only. Same image and common arguments as experiments/serving/bench_vllm.sh (B-3a),
# except: port 8002; --gpu-memory-utilization / --kv-cache-memory sized for running next to the 35B service;
# --max-model-len 8192 and --max-num-seqs 2 (Gate 1 and replay send one request at a time, prompts < 3k tokens).
# Model-specific arguments as in B-3a (CONDITIONS.md "Model serving"): --quantization fp8, --reasoning-parser qwen3.
# Not restarted automatically (--restart no). Stop and delete with: docker stop navagent-4b && docker rm navagent-4b
set -euo pipefail
NAME=${NAME:-navagent-4b}
IMAGE=${IMAGE:-sha256:94aeafe6f68025715a69df5f052e121a1ff11880cb3921d65ed9f13504f4d32e}
MODEL=Qwen/Qwen3.5-4B
REVISION=851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a
docker run -d --name "$NAME" \
  --gpus all --network host --ipc host --shm-size 64m --security-opt label=disable --restart no \
  -v /home/nvidia/.cache/huggingface:/root/.cache/huggingface \
  -e VLLM_USE_RUST_FRONTEND=1 -e HF_HUB_OFFLINE=1 \
  "$IMAGE" \
  "$MODEL" --revision "$REVISION" --host 127.0.0.1 --port 8002 --trust-remote-code \
  --tensor-parallel-size 1 --max-model-len 8192 --disable-flashinfer-autotune --kv-cache-dtype nvfp4 \
  --gpu-memory-utilization ${GPU_UTIL:-0.15} --kv-cache-memory ${KV_BYTES:-3221225472} --max-num-seqs 2 --api-server-count 1 \
  --limit-mm-per-prompt '{"image":4,"video":0}' --quantization fp8 --reasoning-parser qwen3
