#!/usr/bin/env bash
# L1 x {S0,S1} x L in {1,2,4,8} s, 3 trials, Qwen4, sim-time latency (ABBA order), then the S1g smoke test
# (L = 4 s, 1 trial). experiments/v2.1_stage4/PREDICTIONS.md. Usage: run_s0_s1.sh <io-dir>
IO=$1
cd "$(dirname "$0")/../.."
source /opt/ros/jazzy/setup.bash   # before set -u: the ROS setup reads unset variables
set -eo pipefail
run() { /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" --trials "$3" --target-latency "$1" --strategy "$2" 2>&1 \
        | grep -E "^run|^success|Error|refuse|changed" ; }
for cell in "1 S0" "1 S1" "2 S1" "2 S0" "4 S0" "4 S1" "8 S1" "8 S0"; do
  set -- $cell; echo "== L=$1 $2"; run "$1" "$2" 3
done
echo "== smoke S1g L=4"; run 4 S1g 1
