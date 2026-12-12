#!/usr/bin/env bash
# B-3a test server: same image, network, mounts and serving arguments as qwen4-vllm.sh, with the model and the
# model-specific options given here. Usage: bench_vllm.sh <container-name> <model> [extra vllm args...]
# The common arguments below are qwen4-vllm.sh's minus the Qwen4-only ones (model, parsers, indexer option),
# which the caller passes per model. Not restarted automatically (--restart no).
set -euo pipefail
NAME=$1; MODEL=$2; shift 2
IMAGE=${IMAGE:-sha256:94aeafe6f68025715a69df5f052e121a1ff11880cb3921d65ed9f13504f4d32e}
docker run -d --name "$NAME" \
  --gpus all --network host --ipc host --shm-size 64m --security-opt label=disable --restart no \
  -v /home/nvidia/.cache/huggingface:/root/.cache/huggingface \
  -e VLLM_USE_RUST_FRONTEND=1 -e HF_HUB_OFFLINE=1 \
  "$IMAGE" \
  "$MODEL" --host 127.0.0.1 --port 8001 --trust-remote-code \
  --tensor-parallel-size 1 --max-model-len 32768 --disable-flashinfer-autotune --kv-cache-dtype nvfp4 \
  --gpu-memory-utilization 0.45 --kv-cache-memory 12884901888 --max-num-seqs 4 --api-server-count 1 \
  --limit-mm-per-prompt '{"image":4,"video":0}' "$@"
