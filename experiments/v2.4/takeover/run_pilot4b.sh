#!/bin/bash
# 4B simulation pilot (round 15, user approval 2026-12-16; PREDICTIONS_pilot4b.md committed first).
# Environment v1.8, v2.3 agent settings, model Qwen3.5-4B on the 4B service (127.0.0.1:8002), no latency control
# (each reply arrives when 4B answers). Groups S0 and S1g-v2.2; the 9 v2.3 tasks (tasks_m1 five + tasks_nk four);
# 3 repeats -> 54 episodes. Order: rep r runs S0 first if r is odd, S1g first if even; m1 part then nk part.
#   experiments/v2.4/takeover/run_pilot4b.sh IO_DIR [OUT]
# Stops on: runner exit != 0, a traceback, or a check_pilot.py failure. Never starts or stops the model services or
# the simulator.
set -u
IO=$1
OUT=${2:-experiments/nav2_agent/runs/pilot4b}
REPS=${REPS:-"1 2 3"}
export EXPECT_FP=43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936 EXPECT_ENV=1.8   # environment v1.8
export CONTACTS=1 EXPECT_APPROACH=path-binned:2
LOCK=${LOCK:-$HOME/navagent_experiment.lock}
cd "$(dirname "$0")/../../.."
set +u; source /opt/ros/jazzy/setup.bash; set -u
declare -A ARGS=([S0]="--strategy S0" [S1g-v2.2]="--strategy S1g --find-ref instruction")
COMMON="--memory-version v2.1 --reset-mode converge-sim --arrival-poll --toolset m1n --unstick --trials 1 --approach-sort path-binned --approach-retry 2 --contacts"
MODEL="--endpoint http://127.0.0.1:8002/v1 --model Qwen/Qwen3.5-4B --vllm-container navagent-4b"
M1_ONLY="sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk"
for rep in $REPS; do
  if [ $((rep % 2)) = 1 ]; then ORDER="S0 S1g-v2.2"; else ORDER="S1g-v2.2 S0"; fi
  for g in $ORDER; do
    for part in m1 nk; do
      d=$OUT/rep${rep}_${g}/$part
      if ls $d/*/summary.json >/dev/null 2>&1; then echo "== rep$rep $g $part: done"; continue; fi
      if [ -d $d ] && [ -n "$(ls -A $d 2>/dev/null)" ]; then
        mv $d ${d}_interrupted_$(date -u +%Y%m%dT%H%M%SZ); echo "== rep$rep $g $part: partial output moved aside"
      fi
      mkdir -p $d
      printf '{"what": "4B simulation pilot (round 15)", "cell": "rep%s_%s/%s", "cell_started": "%s", "out": "%s"}\n' \
        $rep $g $part "$(date -u +%FT%TZ)" "$OUT" > "$LOCK"
      if [ $part = m1 ]; then TA="--tasks $PWD/experiments/nav2_agent/tasks_m1.json --only $M1_ONLY"
      else TA="--tasks $PWD/experiments/tasks/tasks_nk.json"; fi
      echo "== rep$rep $g $part: start $(date -u +%FT%TZ)"
      /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" $COMMON $MODEL $TA ${ARGS[$g]} --out $d > $d/run.log 2>&1
      rc=$?
      if [ $rc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
      if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
      if ! /usr/bin/python3 experiments/v2.4/takeover/check_pilot.py $d/*/ "$g" $part; then echo "STOP: check failed ($d)"; exit 2; fi
      tail -1 $d/run.log
    done
  done
done
echo "PILOT4B DONE $(date -u +%FT%TZ)"
