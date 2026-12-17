#!/bin/bash
# v2.4 ablation night supervisor (round 16, user approval 2026-12-16; copy of experiments/v2.3/formal_supervisor.sh). Runs run_v24.sh and recovers (at most TWICE a night; errata E3) from a lost
# simulator or Nav2 (pre-approved): records the time and what the logs show, restarts with the same commands as the
# round 10 / 11 restarts, reruns checks a-f (recovery_checks.py with the v1.8 fingerprint 43d7473e... and v1.8 snapshot), then resumes from the
# interrupted cell (run_v24.sh moves its partial output aside). A third loss stops for a report.
# Errata E3 (round 16): Nav2 counts as lost also when its process exists but it is stalled: nav2_watch.py (one
# long-lived watcher) must see a /carter1/map publisher and read parameters of the main Nav2 nodes; two failing checks
# 15 s apart = stalled. Before restarting a stalled Nav2, its thread states (/proc) and the log tail are saved. Stop rules of the
# predictions (runner exit, traceback, check_run failure) stop without recovery. Never touches the model service.
#   experiments/v2.4/night/night_supervisor.sh IO_DIR OUT_DIR STATE_DIR END_EST
# STATE_DIR (outside the repo) receives supervisor.log, recovery_*.json and saved sim / Nav2 logs.
set -u
IO=$1; OUT=$2; ST=$3; export END_EST=$4
# round 17: nights 2 and 3 (run_v24.sh NIGHT)
export NIGHT=${NIGHT:-1}
# round 19: another runner (RUN_SH, e.g. experiments/v2.5/night/run_r19.sh with SEG) and its done line (DONE_MARK);
# defaults keep the v2.4 behaviour
DONE_MARK=${DONE_MARK:-V24 NIGHT$NIGHT DONE}
WHAT=${WHAT:-v2.4 ablation night $NIGHT}
cd "$(dirname "$0")/../../.."
REPO=$PWD
mkdir -p "$ST"
export RUN_STARTED=$(date -u +%FT%TZ)
NOTICE=$HOME/.navagent_experiment_notice
printf '\n*** NavAgent %s running since %s (expected end %s). Do not stop tmux sessions sim / nav / v24 / r19\n*** or their processes; see ~/navagent_experiment.lock and ~/.codex/AGENTS.md. Contact the owner first.\n\n' \
  "$WHAT" "$RUN_STARTED" "$END_EST" > "$NOTICE"
export RECOVERY_EXPECT_FP=43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936
export RECOVERY_REF_SNAP=$REPO/experiments/v2.3/env_v1.8/check_snap.json
grep -q "# >>> navagent experiment notice" "$HOME/.bashrc" || printf '%s\n' "# >>> navagent experiment notice >>>" \
  "[ -f \$HOME/.navagent_experiment_notice ] && cat \$HOME/.navagent_experiment_notice" "# <<< navagent experiment notice <<<" >> "$HOME/.bashrc"
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$ST/supervisor.log"; }
MAX_RECOV=${MAX_RECOV:-2}
WATCH_FILE=$ST/nav2_alive.jsonl
sim_up() { pgrep -f "scripts/navagent_sim.py" >/dev/null; }
nav_proc() { pgrep -f "component_container_isolated" >/dev/null && pgrep -f "carter1_nav.launch.xml" >/dev/null; }
start_watch() {
  setsid bash -c "source /opt/ros/jazzy/setup.bash && exec /usr/bin/python3 experiments/v2.4/night/nav2_watch.py watch $WATCH_FILE" \
    >> "$ST/nav2_watch.log" 2>&1 &
  WPID=$!
}
# 0 = alive; 1 = watcher says not alive; 2 = no fresh watcher line (watcher restarted, counted as alive)
nav_alive() {
  nav_proc || return 1
  /usr/bin/python3 experiments/v2.4/night/nav2_watch.py status "$WATCH_FILE" 40; local s=$?
  if [ $s -eq 2 ]; then
    kill -0 $WPID 2>/dev/null || { log "nav2 watcher not running: restarted"; start_watch; }
    return 0
  fi
  return $s
}
nav_up() { nav_alive; }
cell_now() { cat "$HOME/navagent_experiment.lock" 2>/dev/null | tr -d '\n'; }
liveness_event() {   # $1 = what; one JSON line per failed check / stall (errata E3, item 5)
  printf '{"t": "%s", "event": "%s", "sim": "%s", "nav_process": "%s", "last_watch": %s, "cell": %s}\n' \
    "$(date -u +%FT%TZ)" "$1" "$(sim_up && echo up || echo down)" "$(nav_proc && echo up || echo down)" \
    "$(tail -1 "$WATCH_FILE" 2>/dev/null || echo null)" "$(c=$(cell_now); [ -n "$c" ] && echo "$c" || echo null)" \
    >> "$ST/liveness_events.jsonl"
}
save_stall_evidence() {   # $1 = directory; read only: /proc thread states and Nav2 log tail
  mkdir -p "$1"
  for p in $(pgrep -f component_container_isolated); do
    for t in /proc/$p/task/*; do
      printf "%s %s %s %s\n" "$(basename $t)" "$(cat $t/comm 2>/dev/null)" "$(cat $t/wchan 2>/dev/null)" "$(awk '{print $3, $14, $15}' $t/stat 2>/dev/null)"
    done > "$1/threads_$p.txt"
  done
  tail -n 300 "$IO/nav.log" > "$1/nav_log_tail.txt" 2>/dev/null
}
start_sim() {
  tmux kill-session -t sim 2>/dev/null; sleep 3
  cp -p "$IO/sim.log" "$ST/sim_before_recovery_$RECOV.log" 2>/dev/null; : > "$IO/sim.log"
  tmux new-session -d -s sim "cd $REPO && env -i HOME=\$HOME PATH=/usr/bin:/bin TERM=xterm ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir $IO --camera 480x640 --contacts 2>&1 | tee $IO/sim.log; exec bash"
  for i in $(seq 1 180); do grep -q "sim_time=" "$IO/sim.log" 2>/dev/null && return 0; sleep 5; done; return 1
}
start_nav() {
  tmux kill-session -t nav 2>/dev/null; sleep 3
  for i in $(seq 1 30); do pgrep -f component_container_isolated >/dev/null || break; sleep 1; done
  cp -p "$IO/nav.log" "$ST/nav_before_recovery_$RECOV.log" 2>/dev/null
  tmux new-session -d -s nav "cd $REPO && env -i HOME=\$HOME PATH=/usr/bin:/bin TERM=xterm bash -c 'source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash && ros2 launch navagent/config/carter1_nav.launch.xml' 2>&1 | tee $IO/nav.log; exec bash"
  for i in $(seq 1 90); do [ "$(grep -c 'Managed nodes are active' $IO/nav.log 2>/dev/null)" -ge 2 ] && return 0; sleep 2; done; return 1
}
finish() { kill $WPID 2>/dev/null; experiments/v2.3/formal_cleanup.sh >/dev/null; log "supervisor exit $1 (notice, bashrc hook and lock removed)"; exit $1; }
start_watch
RECOV=0
while true; do
  log "run_v24.sh start (recoveries so far: $RECOV)"
  setsid ${RUN_SH:-experiments/v2.4/night/run_v24.sh} "$IO" "$OUT" >> "$ST/run_v24.log" 2>&1 &
  CH=$!
  lost=""
  while kill -0 $CH 2>/dev/null; do
    sleep 15
    if ! sim_up || ! nav_up; then
      liveness_event "check_failed"
      sleep 15
      if ! sim_up || ! nav_up; then lost="sim=$(sim_up && echo up || echo down) nav=$(nav_proc && echo stalled || echo down)"
        liveness_event "lost"
        log "infrastructure lost ($lost); stopping run_v24.sh (pgid $CH)"; kill -TERM -- -$CH 2>/dev/null; sleep 10; kill -KILL -- -$CH 2>/dev/null; break
      else
        liveness_event "check_recovered"
      fi
    fi
  done
  wait $CH; rc=$?
  if [ -z "$lost" ] && grep -q "^$DONE_MARK" "$ST/run_v24.log"; then log "$DONE_MARK"; finish 0; fi
  if [ -z "$lost" ] && sim_up && nav_up; then log "run_v24.sh stopped by a rule (rc $rc): $(grep '^STOP' $ST/run_v24.log | tail -1)"; finish 2; fi
  [ -z "$lost" ] && lost="sim=$(sim_up && echo up || echo down) nav=$(nav_proc && echo stalled || echo down)"
  if [ $RECOV -ge $MAX_RECOV ]; then log "infrastructure loss number $((RECOV + 1)) ($lost): stopping, no restart"; finish 3; fi
  RECOV=$((RECOV + 1)); T=$(date -u +%FT%TZ)
  cell=$(cell_now)
  nav_proc && save_stall_evidence "$ST/stall_$RECOV"
  {
    echo "{\"recovery\": $RECOV, \"detected\": \"$T\", \"state\": \"$lost\", \"cell_at_loss\": $( [ -n "$cell" ] && echo "$cell" || echo null ),"
    echo " \"sim_log_tail_errors\": $(grep -iE 'error|fatal|killed|segmentation|signal' $IO/sim.log 2>/dev/null | tail -5 | python3 -c 'import json,sys;print(json.dumps([l.strip()[:200] for l in sys.stdin]))'),"
    echo " \"nav_log_tail_errors\": $(grep -iE 'died|fatal|killed|signal' $IO/nav.log 2>/dev/null | tail -5 | python3 -c 'import json,sys;print(json.dumps([l.strip()[:200] for l in sys.stdin]))')}"
  } > "$ST/recovery_$RECOV.json"
  log "recovery $RECOV: $lost; saved $ST/recovery_$RECOV.json"
  if ! sim_up; then start_sim || { log "simulator restart failed"; finish 4; }; log "simulator restarted"; fi
  start_nav || { log "Nav2 restart failed"; finish 4; }; log "Nav2 restarted"
  sleep 20
  if ! /usr/bin/python3 experiments/v2.3/recovery_checks.py "$IO" "$ST/recovery_checks_$RECOV" >> "$ST/supervisor.log" 2>&1; then
    log "checks a-f after recovery ABNORMAL: stopping"; finish 5; fi
  log "checks a-f after recovery OK (fingerprint 43d7473e...)"
  export NAVAGENT_RUN_NOTE="{\"recovery\": $RECOV, \"detected\": \"$T\", \"state\": \"$lost\", \"restarted\": \"$(date -u +%FT%TZ)\", \"checks_a_f\": \"ok\"}"
done
