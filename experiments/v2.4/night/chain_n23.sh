#!/bin/bash
# Round 17 (user approval 2026-12-17): night 2 then night 3, each preceded by its dev checks, all under
# night_supervisor.sh (lock file, login notice, Nav2 liveness watcher, startup retries, recoveries, cleanup).
#   1. night-2 dev checks: every group, sofa-from-c2 + K1 (2 episodes, not counted); any stop -> stop and report
#   2. night 2 (288 episodes)
#   3. only if night 2 ended normally (exit 0) and used fewer than two automatic recoveries:
#      night-3 dev checks (every group: M1 + F5; control Ainstr: M1 + M3), then night 3 (222 episodes)
# The recovery limit (two per night) counts the dev checks and the formal run of the same night together.
# Never touches the model service.
#   experiments/v2.4/night/chain_n23.sh IO_DIR STATE_DIR END_EST_N2 END_EST_N3
set -u
IO=$1; ST=$2; E2=$3; E3=$4
cd "$(dirname "$0")/../../.."
SUP=${SUP:-experiments/v2.4/night/night_supervisor.sh}
RUNS=${RUNS:-experiments/nav2_agent/runs}
mkdir -p "$ST"
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$ST/chain.log"; }
recov() { ls "$1"/recovery_[0-9].json 2>/dev/null | wc -l; }
# sup STATE_DIR OUT_DIR END_EST VAR=value...: one supervisor run with these settings
sup() {
  local st=$1 out=$2 end=$3; shift 3
  env "$@" "$SUP" "$IO" "$out" "$st" "$end" > "$st.out" 2>&1
}

log "night-2 dev checks start"
sup "$ST/dev2" $RUNS/v24_dev_n2 "$E2" NIGHT=2 DEV=1 REPS=1 M1_ONLY=sofa-from-c2 NK_ONLY=K1; rc=$?
log "night-2 dev checks exit $rc (recoveries $(recov $ST/dev2))"
[ $rc -ne 0 ] && { log "CHAIN STOP: night-2 dev checks"; exit 2; }
left=$((2 - $(recov $ST/dev2)))
log "night 2 start (recoveries left $left)"
sup "$ST/night2" $RUNS/v24_night2 "$E2" NIGHT=2 MAX_RECOV=$left; rc=$?
n2=$(( $(recov $ST/dev2) + $(recov $ST/night2) ))
log "night 2 exit $rc (recoveries $n2)"
if [ $rc -ne 0 ] || [ $n2 -ge 2 ]; then log "CHAIN STOP: night 3 not run (night 2 exit $rc, recoveries $n2)"; exit 3; fi

log "night-3 dev checks start"
sup "$ST/dev3" $RUNS/v24_dev_n3 "$E3" NIGHT=3 DEV=1 REPS=1 SUPP_ONLY=M1,F5; rc=$?
log "night-3 dev checks exit $rc (recoveries $(recov $ST/dev3))"
[ $rc -ne 0 ] && { log "CHAIN STOP: night-3 dev checks"; exit 2; }
left=$((2 - $(recov $ST/dev3)))
log "night 3 start (recoveries left $left)"
sup "$ST/night3" $RUNS/v24_night3 "$E3" NIGHT=3 MAX_RECOV=$left; rc=$?
log "night 3 exit $rc (recoveries $(( $(recov $ST/dev3) + $(recov $ST/night3) )))"
log "CHAIN DONE"
exit $rc
