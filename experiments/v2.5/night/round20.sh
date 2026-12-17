#!/bin/bash
# Round 20 run order (user, round 20 cont., 2026-12-17):
#   preflight -> a. bank-12 144 (35B) -> b. 4B start, check (b) 48, 4B single intent 54, final test 4B
#   -> c. stop 4B, 35B health, L1 check.
# a must end normally before b (chain condition as before: exit 0 and fewer than two automatic recoveries per
# segment, chain_r19.sh). Any stop in b (including a program error at a dev check): stop the 4B, log, exit; no fix
# and rerun. Starts and stops only the 4B container navagent-4b (approved once); never touches the 35B service, the
# simulator or Nav2 (night_supervisor.sh does its own recoveries).
#   experiments/v2.5/night/round20.sh IO_DIR STATE_DIR END_EST OFFLINE_OUT_DIR
set -u
IO=$1; ST=$2; END=$3; OFF=$4
cd "$(dirname "$0")/../../.."
mkdir -p "$ST" "$OFF"
LOCK=${LOCK:-$HOME/navagent_experiment.lock}
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$ST/chain.log"; }
avail_gb() { awk '/MemAvailable/{print int($2/1048576)}' /proc/meminfo; }
up4b() { docker ps --format '{{.Names}}' | grep -qx navagent-4b; }
stop4b() { if docker ps -a --format '{{.Names}}' | grep -qx navagent-4b; then docker stop navagent-4b >/dev/null && docker rm navagent-4b >/dev/null; log "4B stopped and deleted"; fi; }
lock() { printf '{"what": "round 20: %s", "started": "%s", "expected_end": "%s"}\n' "$1" "$(date -u +%FT%TZ)" "$END" > "$LOCK"; }
fail() { log "ROUND20 STOP: $*"; stop4b; rm -f "$LOCK"; exit 2; }

# 0. full preflight (no ROS, no model request, no motion)
experiments/v2.5/night/preflight_r20.sh "$IO" "$ST/preflight.log" > /dev/null || fail "preflight failed ($ST/preflight.log)"
log "preflight OK"

# a. bank-12 144 (35B)
ROUND=20 CHECK=experiments/v2.5/night/check_r20.py SEGS="bank12" \
  experiments/v2.5/night/chain_r19.sh "$IO" "$ST" "$END"
rc=$?
[ $rc -ne 0 ] && fail "chain bank12 exit $rc"

# 1. 4B start
a=$(avail_gb); log "MemAvailable before 4B: ${a} GB"
[ "$a" -lt 28 ] && { log "ROUND20 STOP: MemAvailable ${a} GB < 28 GB, 4B not started"; exit 4; }
lock "4B start"
experiments/v2.4/takeover/serve_4b.sh > "$ST/serve_4b.out" 2>&1 || fail "serve_4b.sh failed"
( while up4b; do
    m=$(avail_gb); echo "$(date -u +%FT%TZ) ${m}" >> "$ST/mem_4b.log"
    if [ "$m" -lt 8 ]; then
      echo "$(date -u +%FT%TZ) MEM LOW ${m} GB: stopping 4B" | tee -a "$ST/chain.log"
      docker stop navagent-4b >/dev/null; docker rm navagent-4b >/dev/null; touch "$ST/MEM_ABORT"; break
    fi
    sleep 5
  done ) &
ok=0
for i in $(seq 1 240); do
  [ -e "$ST/MEM_ABORT" ] && fail "memory low during 4B load"
  if [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8002/health)" = 200 ]; then ok=1; break; fi
  sleep 5
done
[ $ok = 1 ] || fail "4B /health not 200 after 20 min"
log "4B up (/health 200); MemAvailable $(avail_gb) GB; image $(docker inspect -f '{{.Image}}' navagent-4b)"

# 2. check (b) 48 and 4B single intent 54
ROUND=20 CHECK=experiments/v2.5/night/check_r20.py SEGS="checkb si4b" \
  experiments/v2.5/night/chain_r19.sh "$IO" "$ST" "$END"
rc=$?
[ -e "$ST/MEM_ABORT" ] && fail "memory low during the 4B segments"
[ $rc -ne 0 ] && fail "chain checkb/si4b exit $rc"

# 3. final test set, 4B (once)
lock "final test set, 4B"
log "final test 4B start"
/usr/bin/python3 experiments/v2.5/si_offline.py send --final-test --tasks experiments/tasks/tasks_bank_v25_test.json \
  --objects "$IO/objects.json" --endpoint http://127.0.0.1:8002/v1 --model Qwen/Qwen3.5-4B \
  --out "$OFF/final_4B.jsonl" > "$OFF/final_4B_send.log" 2>&1 < /dev/null || fail "final test 4B exit $?"
log "final test 4B done ($(wc -l < "$OFF/final_4B.jsonl") lines)"

# 4. stop 4B, 35B health, L1 check
stop4b
[ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8001/health)" = 200 ] || fail "35B /health not 200"
log "35B /health 200; MemAvailable $(avail_gb) GB"
lock "L1 check after 4B"
set +u; source /opt/ros/jazzy/setup.bash; set -u
L1=experiments/nav2_agent/runs/r20_L1_end
mkdir -p $L1
/usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" \
  $(/usr/bin/python3 experiments/v2.5/night/check_r20.py --args A 4) \
  --tasks "$PWD/experiments/nav2_agent/tasks_m1.json" --only sofa-behind --out $L1 > $L1/run.log 2>&1 < /dev/null \
  || fail "L1 check runner exit"
grep -q '"success": true' $L1/*/summary.json || fail "L1 check not successful"
log "L1 check (35B, A L4, sofa-behind) success"
rm -f "$LOCK"

log "ROUND20 DONE"
