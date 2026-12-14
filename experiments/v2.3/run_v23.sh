#!/bin/bash
# v2.3 formal round (PROPOSAL_v2.3 §f; design approved 2026-12-14 round 4, the formal run itself still on hold).
# 3 groups x L in {1,2,4,8} x 3 repeats = 36 cells; per cell two runner calls (tasks_m1 five tasks, tasks_nk five tasks)
# -> 360 episodes. Order: §f table (Williams rows for L, group rotation k = (rep-1+position) mod 3).
#   experiments/v2.3/run_v23.sh IO_DIR [OUT]     env: REPS="1 2 3" (subset for a split night), CONTACTS=1 (only after
#   the approved simulator restart with navagent_sim.py --contacts), EXPECT_FP=<nav2 running-params fingerprint>.
# Stops on: runner exit != 0, a Python traceback, or a check_run.py failure. Finished cells are skipped (resume by
# re-running). Never starts or stops the model service or the simulator.
set -u
IO=$1
OUT=${2:-experiments/nav2_agent/runs/v23}
REPS=${REPS:-"1 2 3"}
export EXPECT_FP=${EXPECT_FP:-8767e3a0560923c0f31822c420a89c9a9fda583669e427470b1ff063191af586} EXPECT_ENV=1.5   # environment v1.5 (CONDITIONS.md)
EXTRA=""
[ "${CONTACTS:-0}" = 1 ] && EXTRA="--contacts"
cd "$(dirname "$0")/../.."
set +u; source /opt/ros/jazzy/setup.bash; set -u
GROUPS_LIST=(S0 S1-v2.2 S1g-v2.2)
declare -A ARGS=([S0]="--strategy S0" [S1-v2.2]="--strategy S1 --find-ref instruction"
                 [S1g-v2.2]="--strategy S1g --find-ref instruction")
declare -A LROW=([1]="1 2 8 4" [2]="2 4 1 8" [3]="4 8 2 1")
COMMON="--memory-version v2.1 --reset-mode converge-sim --arrival-poll --toolset m1n --unstick --trials 1"
M1_ONLY="sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk"
for rep in $REPS; do
  pos=0
  for L in ${LROW[$rep]}; do
    for ((j = 0; j < 3; j++)); do
      g=${GROUPS_LIST[$(((rep - 1 + pos + j) % 3))]}
      for part in m1 nk; do
        d=$OUT/rep${rep}_L${L}_${g}/$part
        if ls $d/*/summary.json >/dev/null 2>&1; then echo "== rep$rep L=$L $g $part: done"; continue; fi
        mkdir -p $d
        if [ $part = m1 ]; then TA="--tasks $PWD/experiments/nav2_agent/tasks_m1.json --only $M1_ONLY"
        else TA="--tasks $PWD/experiments/tasks/tasks_nk.json"; fi
        echo "== rep$rep L=$L $g $part: start $(date -u +%FT%TZ)"
        /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" $COMMON --target-latency $L $TA \
          ${ARGS[$g]} $EXTRA --out $d > $d/run.log 2>&1
        rc=$?
        if [ $rc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
        if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
        if ! /usr/bin/python3 experiments/v2.3/check_run.py $d/*/ "$g" $L $part; then echo "STOP: check failed ($d)"; exit 2; fi
        tail -1 $d/run.log
      done
    done
    pos=$((pos + 1))
  done
done
echo "V23 DONE $(date -u +%FT%TZ)"
