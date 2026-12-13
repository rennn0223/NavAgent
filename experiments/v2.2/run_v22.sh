#!/bin/bash
# v2.2 formal sweep (PREDICTIONS_v2.2.md, user approval 2026-12-14). One run dir per (L, rep, group),
# 5 tasks x 1 trial each. Order rotated by repetition; L = 4 s reps 1-3, then L = 8 s reps 1-3.
# Stops on: runner exit != 0 (infrastructure / health), a Python traceback, or a check failure in
# check_run.py (unfinished episode, LLM_ERROR / CONTRACT_ERROR, served-model mismatch, dirty tree, wrong flags).
# R1 / R2 are only recorded (analysis afterwards). Never starts or stops the model service.
set -u
IO=$1
OUT=${2:-experiments/nav2_agent/runs/v22}
cd "$(dirname "$0")/../.."
set +u; source /opt/ros/jazzy/setup.bash; set -u     # ROS setup uses unset variables
declare -A ARGS=([S0]="--strategy S0" [S1-old]="--strategy S1" [S1-v2.2]="--strategy S1 --find-ref instruction")
ORDER=("S0 S1-old S1-v2.2" "S1-old S1-v2.2 S0" "S1-v2.2 S0 S1-old")
for L in 4 8; do
  for rep in 1 2 3; do
    for g in ${ORDER[$((rep-1))]}; do
      d=$OUT/L${L}_rep${rep}_${g}
      if ls $d/*/summary.json >/dev/null 2>&1; then echo "== L=$L rep$rep $g: done"; continue; fi
      mkdir -p $d
      echo "== L=$L rep$rep $g: start $(date -u +%FT%TZ)"
      /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" --trials 1 --target-latency $L \
        --memory-version v2.1 --reset-mode converge --arrival-poll ${ARGS[$g]} --out $d > $d/run.log 2>&1
      rc=$?
      if [ $rc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
      if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
      if ! /usr/bin/python3 experiments/v2.2/check_run.py $d/*/ "$g" $L; then echo "STOP: check failed ($d)"; exit 2; fi
      tail -1 $d/run.log
    done
  done
done
echo "SWEEP DONE $(date -u +%FT%TZ)"
