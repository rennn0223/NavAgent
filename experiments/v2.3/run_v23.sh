#!/bin/bash
# v2.3 formal round (PREDICTIONS_v23.md; run 2026-12-15 on environment v1.7, fingerprint ce917dcd...).
# 3 groups x L in {1,2,4,8} x 3 repeats = 36 cells; per cell two runner calls (tasks_m1 five tasks, tasks_nk four tasks
# N1 N3 N4 K1) -> 324 episodes. Order: Williams rows for L, group rotation k = (rep-1+position) mod 3.
#   experiments/v2.3/run_v23.sh IO_DIR [OUT]     env: REPS="1 2 3", CONTACTS=1 (default), EXPECT_FP (default v1.7),
#   LOCK (lock file with start / expected end / current cell), END_EST.
# Stops on: runner exit != 0, a Python traceback, or a check_run.py failure. Finished cells are skipped; a cell with
# output but no summary.json is moved to <cell>_interrupted_<UTC> and rerun. Never starts or stops the model service or
# the simulator (one recovery of the simulator / Nav2 is formal_supervisor.sh's job).
set -u
IO=$1
OUT=${2:-experiments/nav2_agent/runs/v23}
REPS=${REPS:-"1 2 3"}
export EXPECT_FP=${EXPECT_FP:-ce917dcd14adccbca52b23c5cef4875508ae29a81904c749c8acfbac00349cba} EXPECT_ENV=1.7   # environment v1.7 (CONDITIONS.md)
export CONTACTS=${CONTACTS:-1} EXPECT_APPROACH=path-binned:2   # round 11: contacts on, P2 + retry 2
EXTRA=""
[ "$CONTACTS" = 1 ] && EXTRA="--contacts"
RUNNER=${RUNNER:-experiments/nav2_agent/run_m1.py}   # overridable only for the interruption test
CHECK=${CHECK:-experiments/v2.3/check_run.py}
LOCK=${LOCK:-$HOME/navagent_experiment.lock}
END_EST=${END_EST:-unknown}
cd "$(dirname "$0")/../.."
set +u; [ -z "${NO_ROS:-}" ] && source /opt/ros/jazzy/setup.bash; set -u
GROUPS_LIST=(S0 S1-v2.2 S1g-v2.2)
declare -A ARGS=([S0]="--strategy S0" [S1-v2.2]="--strategy S1 --find-ref instruction"
                 [S1g-v2.2]="--strategy S1g --find-ref instruction")
declare -A LROW=([1]="1 2 8 4" [2]="2 4 1 8" [3]="4 8 2 1")
COMMON="--memory-version v2.1 --reset-mode converge-sim --arrival-poll --toolset m1n --unstick --trials 1 --approach-sort path-binned --approach-retry 2"
M1_ONLY="sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk"
for rep in $REPS; do
  pos=0
  for L in ${LROW[$rep]}; do
    for ((j = 0; j < 3; j++)); do
      g=${GROUPS_LIST[$(((rep - 1 + pos + j) % 3))]}
      for part in m1 nk; do
        d=$OUT/rep${rep}_L${L}_${g}/$part
        if ls $d/*/summary.json >/dev/null 2>&1; then echo "== rep$rep L=$L $g $part: done"; continue; fi
        if [ -d $d ] && [ -n "$(ls -A $d 2>/dev/null)" ]; then   # interrupted cell: keep its partial output aside, rerun it
          mv $d ${d}_interrupted_$(date -u +%Y%m%dT%H%M%SZ); echo "== rep$rep L=$L $g $part: partial output moved aside"
        fi
        mkdir -p $d
        printf '{"started": "%s", "expected_end": "%s", "cell": "rep%s_L%s_%s/%s", "cell_started": "%s", "out": "%s"}\n' \
          "${RUN_STARTED:-unknown}" "$END_EST" $rep $L $g $part "$(date -u +%FT%TZ)" "$OUT" > "$LOCK"
        if [ $part = m1 ]; then TA="--tasks $PWD/experiments/nav2_agent/tasks_m1.json --only $M1_ONLY"
        else TA="--tasks $PWD/experiments/tasks/tasks_nk.json"; fi
        echo "== rep$rep L=$L $g $part: start $(date -u +%FT%TZ)"
        /usr/bin/python3 $RUNNER --io-dir "$IO" $COMMON --target-latency $L $TA \
          ${ARGS[$g]} $EXTRA --out $d > $d/run.log 2>&1
        rc=$?
        if [ $rc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
        if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
        if ! /usr/bin/python3 $CHECK $d/*/ "$g" $L $part; then echo "STOP: check failed ($d)"; exit 2; fi
        tail -1 $d/run.log
      done
    done
    pos=$((pos + 1))
  done
done
echo "V23 DONE $(date -u +%FT%TZ)"
