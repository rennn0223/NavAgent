#!/bin/bash
# E3: v2.3 baseline under the final conditions (user decision 2026-12-15 round 11, step 2). Predictions:
# experiments/v2.3/env_v1.7/PREDICTIONS_E3.md, committed and hashed before the first episode.
#   Environment v1.7 (fingerprint ce917dcd...), m1n 0.3.0 + F2, --unstick, --reset-mode converge-sim, --arrival-poll,
#   --approach-sort path-binned --approach-retry 2, memory v2.1, --contacts, the 5 m1 tasks (4 main + info-desk).
#   S0, S1-v2.2, S1g-v2.2 x L = 4 x 3 repetitions = 9 cells x 5 tasks = 45 episodes. No N/K tasks.
# Order: repetitions 1..3; group order rotates by repetition (rep1 S0 S1 S1g, rep2 S1 S1g S0, rep3 S1g S0 S1).
# One directory per cell. Stops on runner exit != 0, a Python traceback or a check_run.py failure; finished cells
# are skipped (resume by re-running); at most one retry of a cell, by hand, after reporting.
# Never starts or stops the model service, the simulator or Nav2.
#   experiments/v2.3/env_v1.7/run_e3.sh IO_DIR [OUT]
set -u
IO=$1
OUT=${2:-experiments/nav2_agent/runs/v17_E3}
export EXPECT_FP=${EXPECT_FP:-ce917dcd14adccbca52b23c5cef4875508ae29a81904c749c8acfbac00349cba} EXPECT_ENV=1.7 \
       CONTACTS=1 EXPECT_APPROACH=path-binned:2   # environment v1.7 (CONDITIONS.md)
cd "$(dirname "$0")/../../.."
set +u; source /opt/ros/jazzy/setup.bash; set -u
GROUPS_LIST=(S0 S1-v2.2 S1g-v2.2)
declare -A ARGS=([S0]="--strategy S0" [S1-v2.2]="--strategy S1 --find-ref instruction"
                 [S1g-v2.2]="--strategy S1g --find-ref instruction")
L=4
COMMON="--memory-version v2.1 --reset-mode converge-sim --arrival-poll --toolset m1n --unstick --trials 1 --contacts
 --approach-sort path-binned --approach-retry 2
 --tasks $PWD/experiments/nav2_agent/tasks_m1.json --only sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk"
for rep in 1 2 3; do
  for ((j = 0; j < 3; j++)); do
    g=${GROUPS_LIST[$(((rep - 1 + j) % 3))]}
    d=$OUT/L${L}_rep${rep}_${g}
    if ls $d/*/summary.json >/dev/null 2>&1; then echo "== E3 rep$rep $g: done"; continue; fi
    mkdir -p $d
    echo "== E3 rep$rep $g: start $(date -u +%FT%TZ)"
    /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" $COMMON --target-latency $L ${ARGS[$g]} \
      --out $d > $d/run.log 2>&1
    rc=$?
    if [ $rc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
    if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
    if ! /usr/bin/python3 experiments/v2.3/check_run.py $d/*/ "$g" $L m1; then echo "STOP: check failed ($d)"; exit 2; fi
    tail -1 $d/run.log
  done
done
echo "E3 DONE $(date -u +%FT%TZ)"
