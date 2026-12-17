#!/bin/bash
# Round 19 (user approval 2026-12-17): segments supp11 -> ref -> si9 -> real, each preceded by its dev checks (one
# episode per group, not counted), all under night_supervisor.sh (lock file, login notice, Nav2 liveness watcher,
# startup retries, at most two automatic recoveries per segment, dev checks and formal run counted together).
# A segment starts only if the previous one ended normally (exit 0) with fewer than two automatic recoveries
# (user: 串接條件同第二、三晚). Any stop -> stop and report. Never touches the model service.
#   experiments/v2.5/night/chain_r19.sh IO_DIR STATE_DIR END_EST     env: SEGS (default "supp11 ref si9 real")
set -u
IO=$1; ST=$2; END=$3
cd "$(dirname "$0")/../../.."
SUP=${SUP:-experiments/v2.4/night/night_supervisor.sh}
RUNS=${RUNS:-experiments/nav2_agent/runs}
SEGS=${SEGS:-"supp11 ref si9 real"}
mkdir -p "$ST"
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$ST/chain.log"; }
recov() { ls "$1"/recovery_[0-9].json 2>/dev/null | wc -l; }
sup() {   # sup STATE_DIR OUT_DIR VAR=value...
  local st=$1 out=$2; shift 2
  env RUN_SH=experiments/v2.5/night/run_r19.sh "$@" "$SUP" "$IO" "$out" "$st" "$END" > "$st.out" 2>&1
}
for seg in $SEGS; do
  log "$seg dev checks start"
  sup "$ST/dev_$seg" $RUNS/r19_dev_$seg SEG=$seg DEV=1 DONE_MARK="R19 $seg DONE" WHAT="round 19 $seg dev checks"; rc=$?
  r=$(recov $ST/dev_$seg)
  log "$seg dev checks exit $rc (recoveries $r)"
  [ $rc -ne 0 ] && { log "CHAIN STOP: $seg dev checks"; exit 2; }
  log "$seg start (recoveries left $((2 - r)))"
  sup "$ST/$seg" $RUNS/r19_$seg SEG=$seg MAX_RECOV=$((2 - r)) DONE_MARK="R19 $seg DONE" WHAT="round 19 $seg"; rc=$?
  n=$(( r + $(recov $ST/$seg) ))
  log "$seg exit $rc (recoveries $n)"
  if [ $rc -ne 0 ] || [ $n -ge 2 ]; then log "CHAIN STOP after $seg (exit $rc, recoveries $n)"; exit 3; fi
done
log "CHAIN DONE"
