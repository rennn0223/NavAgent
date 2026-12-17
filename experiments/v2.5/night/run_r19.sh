#!/bin/bash
# Round-19 night, one segment (user approval 2026-12-17; cells and checks: check_r19.py). Same per-cell rules as
# run_v24.sh: finished cells are skipped; a cell with output but no summary.json is moved aside and rerun; one
# startup-connection retry per cell (startup_retry.py, errata E2); stops on runner exit != 0, a Python traceback, or
# a check failure. Never starts or stops the model service, the simulator or Nav2 (night_supervisor.sh's job).
#   experiments/v2.5/night/run_r19.sh IO_DIR OUT     env: SEG (supp11 | ref | si9 | real), DEV=1, LOCK, END_EST
# Round 20: CHECK (cell/check module, default check_r19.py) and ROUND (lock text and done mark, default 19).
set -u
IO=$1
OUT=$2
SEG=${SEG:?SEG}
export EXPECT_FP=43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936
RUNNER=${RUNNER:-experiments/nav2_agent/run_m1.py}
CHECK=${CHECK:-experiments/v2.5/night/check_r19.py}
ROUND=${ROUND:-19}
RETRY=${RETRY:-experiments/v2.4/night/startup_retry.py}
RETRY_STATE=${RETRY_STATE:-$OUT/startup_retries.json}
LOCK=${LOCK:-$HOME/navagent_experiment.lock}
END_EST=${END_EST:-unknown}
DEVFLAG=""; [ "${DEV:-0}" = 1 ] && DEVFLAG="--dev"
cd "$(dirname "$0")/../../.."
set +u; [ -z "${NO_ROS:-}" ] && source /opt/ros/jazzy/setup.bash; set -u
/usr/bin/python3 $CHECK --cells $SEG $DEVFLAG > "$OUT.cells" 2>&1 || { mkdir -p "$OUT"; echo "STOP: cell list"; exit 2; }
mkdir -p "$OUT"; mv "$OUT.cells" "$OUT/cells.txt"
while read -r name group L part tasks only n; do
  d=$OUT/$name
  if ls $d/*/summary.json >/dev/null 2>&1; then echo "== $name: done"; continue; fi
  if [ -d $d ] && [ -n "$(ls -A $d 2>/dev/null)" ]; then
    mv $d ${d}_interrupted_$(date -u +%Y%m%dT%H%M%SZ); echo "== $name: partial output moved aside"
  fi
  mkdir -p $d
  printf '{"what": "round %s night, segment %s", "started": "%s", "expected_end": "%s", "cell": "%s", "cell_started": "%s", "out": "%s"}\n' \
    "$ROUND" "$SEG" "${RUN_STARTED:-unknown}" "$END_EST" "$name" "$(date -u +%FT%TZ)" "$OUT" > "$LOCK"
  TA="--tasks $PWD/$tasks"; [ "$only" != "-" ] && TA="$TA --only $only"
  echo "== $name: start $(date -u +%FT%TZ)"
  NOTE0=${NAVAGENT_RUN_NOTE:-}
  while true; do
    /usr/bin/python3 $RUNNER --io-dir "$IO" $(/usr/bin/python3 $CHECK --args $group $L < /dev/null) $TA --out $d > $d/run.log 2>&1 < /dev/null
    rc=$?
    [ $rc -eq 0 ] && break
    dec=$(/usr/bin/python3 $RETRY decide $d "$RETRY_STATE" "$name" < /dev/null)
    drc=$?
    echo "$dec" | grep -v "^NOTE " | sed "s/^/STARTUP_RETRY /"
    if [ $drc -ne 0 ]; then echo "STOP: runner exit $rc ($d)"; exit 2; fi
    failed=${d}_startup_failed_$(date -u +%Y%m%dT%H%M%SZ); mv $d $failed; mkdir -p $d
    export NAVAGENT_RUN_NOTE="$(echo "$dec" | grep "^NOTE " | cut -c6-)"
    echo "== $name: startup retry (failed output in $failed) $(date -u +%FT%TZ)"
  done
  if [ -n "$NOTE0" ]; then export NAVAGENT_RUN_NOTE="$NOTE0"; else unset NAVAGENT_RUN_NOTE; fi
  if grep -q "^Traceback" $d/run.log; then echo "STOP: traceback in $d/run.log"; exit 2; fi
  if ! /usr/bin/python3 $CHECK $d/*/ $group $L $part $n $DEVFLAG < /dev/null; then echo "STOP: check failed ($d)"; exit 2; fi
  tail -1 $d/run.log
done < "$OUT/cells.txt"
echo "R$ROUND $SEG DONE $(date -u +%FT%TZ)"
