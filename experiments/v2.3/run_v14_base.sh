#!/bin/bash
# Environment v1.4 baselines (user decision 2026-12-14 round 5, step 3). One run dir per (L, rep, group); 5 tasks x 1 trial.
#   MODE=E1: the v2.2 conditions (m1 toolset, --arrival-poll, converge reset, no unstick), S0 / S1-v2.2 x L 4, 8 x 3 reps = 60 ep.
#   MODE=E2: v2.3 conditions (m1n 0.3.0 + F2, --unstick, converge-sim), S0 / S1-v2.2 x L 4 x 2 reps = 20 ep (only after
#            Gate 1 v2 passed).
# Order: L ascending; group order rotates by repetition (rep1 S0 S1, rep2 S1 S0, rep3 S0 S1).
#   experiments/v2.3/run_v14_base.sh IO_DIR    env: MODE (required), EXPECT_FP (default: v1.5 fingerprint), CONTACTS=1, OUT
# Stops on runner exit != 0, a Python traceback or a check failure; one retry of a cell is done by hand after reporting.
# Never starts or stops the model service or the simulator.
set -u
IO=$1
MODE=${MODE:?MODE=E1 or E2}
EXPECT_FP=${EXPECT_FP:-8767e3a0560923c0f31822c420a89c9a9fda583669e427470b1ff063191af586}   # environment v1.5 (CONDITIONS.md)
export EXPECT_FP EXPECT_ENV=1.5 CONTACTS=${CONTACTS:-1}
OUT=${OUT:-experiments/nav2_agent/runs/v15_$MODE}   # environment v1.5 (round 7); v1.4 fallback: OUT=.../v14_$MODE
EXTRA=""
[ "$CONTACTS" = 1 ] && EXTRA="--contacts"
cd "$(dirname "$0")/../.."
set +u; source /opt/ros/jazzy/setup.bash; set -u
GROUPS_LIST=(S0 S1-v2.2)
declare -A ARGS=([S0]="--strategy S0" [S1-v2.2]="--strategy S1 --find-ref instruction")
if [ "$MODE" = E1 ]; then LS="4 8"; REPS="1 2 3"; COMMON="--memory-version v2.1 --reset-mode converge --arrival-poll --trials 1"
else LS="4"; REPS="1 2"; COMMON="--memory-version v2.1 --reset-mode converge-sim --arrival-poll --toolset m1n --unstick --trials 1 --tasks $PWD/experiments/nav2_agent/tasks_m1.json --only sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk"; fi
for L in $LS; do
  for rep in $REPS; do
    for k in 0 1; do
      g=${GROUPS_LIST[$(((rep - 1 + k) % 2))]}
      d=$OUT/L${L}_rep${rep}_${g}
      if ls $d/*/summary.json >/dev/null 2>&1; then echo "== $MODE L=$L rep$rep $g: done"; continue; fi
      mkdir -p $d
      echo "== $MODE L=$L rep$rep $g: start $(date -u +%FT%TZ)"
      /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" $COMMON --target-latency $L ${ARGS[$g]} $EXTRA \
        --out $d > $d/run.log 2>&1
      rc=$?
      if [ $rc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
      if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
      if [ "$MODE" = E1 ]; then CHK="experiments/v2.2/check_run.py $d/*/ $g $L"
      else CHK="experiments/v2.3/check_run.py $d/*/ $g $L m1"; fi
      if ! /usr/bin/python3 $CHK; then echo "STOP: check failed ($d)"; exit 2; fi
      tail -1 $d/run.log
    done
  done
done
echo "$MODE DONE $(date -u +%FT%TZ)"
