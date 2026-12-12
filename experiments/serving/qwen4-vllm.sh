#!/usr/bin/env bash
# Launch configuration of the serving container `qwen4-vllm`, recorded from `docker inspect` on 2026-12-13 before
# B-3a stopped it. Restoring after B-3a = run this script unchanged (then one L1 check task).
#   image:   vllm/vllm-openai:nightly = sha256:94aeafe6f68025715a69df5f052e121a1ff11880cb3921d65ed9f13504f4d32e
#            (VLLM_IMAGE_TAG nightly-b94097132064dde40977bb3fd8d4dc211c30f623, vLLM 0.35.0rc1.dev807+gb94097132)
#   weights: Qwen/Qwen4-35B-A3B-FP8, HF revision 96ea0a8503cae69ab63ba4710bce595e50d2998e (offline cache)
# The image is referenced by id, so a later `docker pull` of the nightly tag cannot change the restore.
set -euo pipefail
IMAGE=${IMAGE:-sha256:94aeafe6f68025715a69df5f052e121a1ff11880cb3921d65ed9f13504f4d32e}
docker run -d --name qwen4-vllm \
  --gpus all --network host --ipc host --shm-size 64m --security-opt label=disable \
  --restart unless-stopped \
  -v /home/nvidia/.cache/huggingface:/root/.cache/huggingface \
  -e VLLM_USE_RUST_FRONTEND=1 -e HF_HUB_OFFLINE=1 \
  "$IMAGE" \
  Qwen/Qwen4-35B-A3B-FP8 --host 127.0.0.1 --port 8001 --trust-remote-code --enable-prefix-caching \
  --tensor-parallel-size 1 --max-model-len 32768 --disable-flashinfer-autotune --kv-cache-dtype nvfp4 \
  --attention-config.indexer_kv_dtype fp8 --gpu-memory-utilization 0.45 --kv-cache-memory 12884901888 \
  --reasoning-parser qwen4 --max-num-seqs 4 --api-server-count 1 \
  --limit-mm-per-prompt '{"image":4,"video":0}' --enable-auto-tool-choice --tool-call-parser qwen4
