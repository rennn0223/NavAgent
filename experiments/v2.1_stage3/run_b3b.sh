#!/usr/bin/env bash
# B-3b on the DGX (user decision 2026-12-13): three models on L1 (oracle), 3 trials each, sim-time target latency
# drawn from each model's own B-3a distribution (seed 0). Qwen4 uses the running qwen4-vllm; 4B and 27B use test
# containers (bench_vllm.sh, same arguments as B-3a); qwen4-vllm is restored exactly as before, warmed up and
# checked with one L1 task. Usage: run_b3b.sh <io-dir>
set -uo pipefail
IO=${1:?io-dir}
REPO=$(cd "$(dirname "$0")/../.." && pwd); cd "$REPO"
DIST=experiments/v2.1_stage2/b3a_latency_dist.json
PY="/usr/bin/python3"
ros() { bash -c "source /opt/ros/jazzy/setup.bash && $*"; }
wait_model() { for i in $(seq 1 120); do curl -s -m 3 127.0.0.1:8001/v1/models | grep -q "$1" && return 0; sleep 10; done; echo "server for $1 not up"; return 1; }
run() {  # <served model> <dist key>
  ros "$PY experiments/nav2_agent/run_m1.py --io-dir $IO --trials 3 --model $1 --target-latency-dist $DIST --target-latency-model $2 --target-latency-seed 0" 2>&1 | grep -E "^run |^success|health|SystemExit|Error"
}
echo "== qwen4 (qwen4-vllm, running)"; run Qwen/Qwen4-35B-A3B-FP8 qwen4
docker stop qwen4-vllm >/dev/null
for spec in "b3b-q35-4b Qwen/Qwen3.5-4B q35_4b --quantization fp8 --reasoning-parser qwen3" \
            "b3b-q35-27b Qwen/Qwen3.5-27B-FP8 q35_27b --reasoning-parser qwen3"; do
  set -- $spec; NAME=$1; MODEL=$2; KEY=$3; shift 3
  echo "== $KEY ($NAME)"
  experiments/serving/bench_vllm.sh "$NAME" "$MODEL" "$@" >/dev/null
  if wait_model "$MODEL"; then
    $PY experiments/serving/warmup.py --model "$MODEL"
    docker logs "$NAME" 2>&1 | grep -E "Model loading took|block_size|KV cache" | head -4 > "$IO/vllm_$KEY.txt"
    run "$MODEL" "$KEY"
  fi
  docker rm -f "$NAME" >/dev/null
done
echo "== restore qwen4-vllm"; docker start qwen4-vllm >/dev/null
wait_model Qwen/Qwen4-35B-A3B-FP8 && $PY experiments/serving/warmup.py --model Qwen/Qwen4-35B-A3B-FP8
ros "$PY experiments/nav2_agent/run_m1.py --io-dir $IO --trials 1 --only sofa-behind" 2>&1 | grep -E "^run |^success"
