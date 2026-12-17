#!/bin/bash
# Round 21 run (user approval 2026-12-18): preflight -> bank12b 144 (35B, si 1.1.0; dev checks first, chain rules
# as before: exit 0 and fewer than two automatic recoveries, chain_r19.sh). No model service is started or stopped;
# the simulator and Nav2 are only touched by night_supervisor.sh's own recoveries.
#   experiments/v2.5/night/round21.sh IO_DIR STATE_DIR END_EST
set -u
IO=$1; ST=$2; END=$3
cd "$(dirname "$0")/../../.."
mkdir -p "$ST"
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$ST/chain.log"; }
experiments/v2.5/night/preflight_r21.sh "$IO" "$ST/preflight.log" > /dev/null \
  || { log "ROUND21 STOP: preflight failed ($ST/preflight.log)"; exit 2; }
log "preflight OK"
ROUND=21 CHECK=experiments/v2.5/night/check_r21.py SEGS="bank12b" \
  experiments/v2.5/night/chain_r19.sh "$IO" "$ST" "$END"
rc=$?
[ $rc -ne 0 ] && { log "ROUND21 STOP: chain bank12b exit $rc"; exit 2; }
log "ROUND21 DONE"
