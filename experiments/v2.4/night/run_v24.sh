#!/bin/bash
# v2.4 ablation, night 1 (round 16, user approval 2026-12-16; PROPOSAL_ablation.md §3, PREDICTIONS_v24.md).
# Stages 0-8 and 8g (check_v24.py STAGES) x the 9 v2.3 tasks (tasks_m1 five + tasks_nk four) x 4 repeats, L = 4,
# environment v1.8, 35B only -> 360 episodes. Each repeat runs every stage once (m1 part then nk part); the stage order
# of repeat r is the base order cyclically shifted by SHIFT[r] (0, 5, 2, 7: every stage takes a different position).
#   experiments/v2.4/night/run_v24.sh IO_DIR [OUT]     env: REPS="1 2 3 4", STAGES_ONLY (dev check), DEV=1, LOCK, END_EST
# NIGHT=2 (round 17, user approval 2026-12-17): anchor A + 7 leave-one-out groups x the same 9 tasks x 4 -> 288.
# NIGHT=3: night-2 groups + stage 0 x tasks_supp_v24.json (8 tasks, part supp) x 3 -> 216, plus the old-rule control
# Ainstr (M1, M3; part ctl) once per repeat -> 6; 222 in total. Same per-cell rules, checks and retries as night 1.
# Stops on: runner exit != 0 (except one startup-connection retry, startup_retry.py; errata E2), a Python traceback,
# or a check_v24.py failure. Finished cells are skipped; a cell with
# output but no summary.json is moved aside and rerun. Never starts or stops the model service or the simulator
# (one recovery of the simulator / Nav2 is night_supervisor.sh's job).
set -u
IO=$1
NIGHT=${NIGHT:-1}
OUT=${2:-experiments/nav2_agent/runs/v24_night$NIGHT}
case $NIGHT in
  1) BASE=(0 1 2 3 4 5 6 7 8 8g); DREPS="1 2 3 4"; declare -A SHIFT=([1]=0 [2]=5 [3]=2 [4]=7) ;;
  2) BASE=(A xfloor xnear xP2 xretry xunstick xpoll xref); DREPS="1 2 3 4"; declare -A SHIFT=([1]=0 [2]=5 [3]=2 [4]=7) ;;
  3) BASE=(A xfloor xnear xP2 xretry xunstick xpoll xref 0 Ainstr); DREPS="1 2 3"; declare -A SHIFT=([1]=0 [2]=3 [3]=6) ;;
  *) echo "STOP: unknown NIGHT $NIGHT"; exit 2 ;;
esac
REPS=${REPS:-$DREPS}
export EXPECT_FP=43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936
RUNNER=${RUNNER:-experiments/nav2_agent/run_m1.py}
CHECK=experiments/v2.4/night/check_v24.py
RETRY=${RETRY:-experiments/v2.4/night/startup_retry.py}
RETRY_STATE=${RETRY_STATE:-$OUT/startup_retries.json}
LOCK=${LOCK:-$HOME/navagent_experiment.lock}
END_EST=${END_EST:-unknown}
DEVFLAG=""; [ "${DEV:-0}" = 1 ] && DEVFLAG="--dev"
cd "$(dirname "$0")/../../.."
set +u; [ -z "${NO_ROS:-}" ] && source /opt/ros/jazzy/setup.bash; set -u
COMMON="--reset-mode converge-sim --contacts --trials 1 --target-latency 4"
M1_ONLY=${M1_ONLY:-"sofa-behind,reception-from-c2,sofa-from-c2,sofa-from-c3,info-desk"}
NK_ONLY=${NK_ONLY:-""}
SUPP_ONLY=${SUPP_ONLY:-""}
CTL_ONLY=${CTL_ONLY:-"M1,M3"}
parts() {   # parts of group $1 on this night
  if [ $NIGHT != 3 ]; then echo "m1 nk"; elif [ $1 = Ainstr ]; then echo ctl; else echo supp; fi
}
order() {   # stage order of repeat $1
  local s=${SHIFT[$1]:-0} n=${#BASE[@]} i
  for ((i = 0; i < n; i++)); do echo -n "${BASE[$(((i + s) % n))]} "; done
}
for rep in $REPS; do
  for st in $(order $rep); do
    if [ -n "${STAGES_ONLY:-}" ] && [[ " $STAGES_ONLY " != *" $st "* ]]; then continue; fi
    for part in $(parts $st); do
      d=$OUT/rep${rep}_stage${st}/$part
      if ls $d/*/summary.json >/dev/null 2>&1; then echo "== rep$rep stage$st $part: done"; continue; fi
      if [ -d $d ] && [ -n "$(ls -A $d 2>/dev/null)" ]; then
        mv $d ${d}_interrupted_$(date -u +%Y%m%dT%H%M%SZ); echo "== rep$rep stage$st $part: partial output moved aside"
      fi
      mkdir -p $d
      printf '{"what": "v2.4 ablation night '"$NIGHT"'", "started": "%s", "expected_end": "%s", "cell": "rep%s_stage%s/%s", "cell_started": "%s", "out": "%s"}\n' \
        "${RUN_STARTED:-unknown}" "$END_EST" $rep $st $part "$(date -u +%FT%TZ)" "$OUT" > "$LOCK"
      case $part in
        m1) TA="--tasks $PWD/experiments/nav2_agent/tasks_m1.json --only $M1_ONLY" ;;
        nk) TA="--tasks $PWD/experiments/tasks/tasks_nk.json"; [ -n "$NK_ONLY" ] && TA="$TA --only $NK_ONLY" ;;
        supp) TA="--tasks $PWD/experiments/tasks/tasks_supp_v24.json"; [ -n "$SUPP_ONLY" ] && TA="$TA --only $SUPP_ONLY" ;;
        ctl) TA="--tasks $PWD/experiments/tasks/tasks_supp_v24.json --only $CTL_ONLY" ;;
      esac
      echo "== rep$rep stage$st $part: start $(date -u +%FT%TZ)"
      NOTE0=${NAVAGENT_RUN_NOTE:-}
      while true; do
        /usr/bin/python3 $RUNNER --io-dir "$IO" $COMMON $(/usr/bin/python3 $CHECK --args $st) $TA --out $d > $d/run.log 2>&1
        rc=$?
        [ $rc -eq 0 ] && break
        # startup-connection retry (round 16, errata E2): once per cell, at most 3 per night, only for a wait_ready
        # timeout before the first episode with the simulator, Nav2 and the v1.8 fingerprint still in place
        dec=$(/usr/bin/python3 $RETRY decide $d "$RETRY_STATE" rep${rep}_stage${st}/$part)
        drc=$?
        echo "$dec" | grep -v "^NOTE " | sed "s/^/STARTUP_RETRY /"
        if [ $drc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
        failed=${d}_startup_failed_$(date -u +%Y%m%dT%H%M%SZ); mv $d $failed; mkdir -p $d
        export NAVAGENT_RUN_NOTE="$(echo "$dec" | grep "^NOTE " | cut -c6-)"
        echo "== rep$rep stage$st $part: startup retry (failed output in $failed) $(date -u +%FT%TZ)"
      done
      if [ -n "$NOTE0" ]; then export NAVAGENT_RUN_NOTE="$NOTE0"; else unset NAVAGENT_RUN_NOTE; fi
      if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
      if ! /usr/bin/python3 $CHECK $d/*/ "$st" $part $DEVFLAG; then echo "STOP: check failed ($d)"; exit 2; fi
      tail -1 $d/run.log
    done
  done
done
echo "V24 NIGHT$NIGHT DONE $(date -u +%FT%TZ)"
