#!/bin/bash
# v2.4 ablation night supervisor (round 16, user approval 2026-12-16; copy of experiments/v2.3/formal_supervisor.sh). Runs run_v24.sh and, ONCE, recovers from a lost
# simulator or Nav2 (pre-approved): records the time and what the logs show, restarts with the same commands as the
# round 10 / 11 restarts, reruns checks a-f (recovery_checks.py with the v1.8 fingerprint 43d7473e... and v1.8 snapshot), then resumes from the
# interrupted cell (run_v24.sh moves its partial output aside). A second loss stops for a report. Stop rules of the
# predictions (runner exit, traceback, check_run failure) stop without recovery. Never touches the model service.
#   experiments/v2.4/night/night_supervisor.sh IO_DIR OUT_DIR STATE_DIR END_EST
# STATE_DIR (outside the repo) receives supervisor.log, recovery_*.json and saved sim / Nav2 logs.
set -u
IO=$1; OUT=$2; ST=$3; export END_EST=$4
cd "$(dirname "$0")/../.."
REPO=$PWD
mkdir -p "$ST"
export RUN_STARTED=$(date -u +%FT%TZ)
NOTICE=$HOME/.navagent_experiment_notice
printf '\n*** NavAgent v2.4 ablation night 1 running since %s (expected end %s). Do not stop tmux sessions sim / nav / v24\n*** or their processes; see ~/navagent_experiment.lock and ~/.codex/AGENTS.md. Contact the owner first.\n\n' \
  "$RUN_STARTED" "$END_EST" > "$NOTICE"
export RECOVERY_EXPECT_FP=43d7473e634d522c48e9afdf82c8a0374a793a3c8d377a268010469f05bda936
export RECOVERY_REF_SNAP=$REPO/experiments/v2.3/env_v1.8/check_snap.json
grep -q "# >>> navagent experiment notice" "$HOME/.bashrc" || printf '%s\n' "# >>> navagent experiment notice >>>" \
  "[ -f \$HOME/.navagent_experiment_notice ] && cat \$HOME/.navagent_experiment_notice" "# <<< navagent experiment notice <<<" >> "$HOME/.bashrc"
log() { echo "$(date -u +%FT%TZ) $*" | tee -a "$ST/supervisor.log"; }
sim_up() { pgrep -f "scripts/navagent_sim.py" >/dev/null; }
nav_up() { pgrep -f "component_container_isolated" >/dev/null && pgrep -f "carter1_nav.launch.xml" >/dev/null; }
start_sim() {
  tmux kill-session -t sim 2>/dev/null; sleep 3
  local n0=$(grep -c "sim_time=" "$IO/sim.log" 2>/dev/null || echo 0)
  cp -p "$IO/sim.log" "$ST/sim_before_recovery.log" 2>/dev/null; : > "$IO/sim.log"
  tmux new-session -d -s sim "cd $REPO && env -i HOME=\$HOME PATH=/usr/bin:/bin TERM=xterm ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir $IO --camera 480x640 --contacts 2>&1 | tee $IO/sim.log; exec bash"
  for i in $(seq 1 180); do grep -q "sim_time=" "$IO/sim.log" 2>/dev/null && return 0; sleep 5; done; return 1
}
start_nav() {
  tmux kill-session -t nav 2>/dev/null; sleep 3
  for i in $(seq 1 30); do pgrep -f component_container_isolated >/dev/null || break; sleep 1; done
  cp -p "$IO/nav.log" "$ST/nav_before_recovery.log" 2>/dev/null
  tmux new-session -d -s nav "cd $REPO && env -i HOME=\$HOME PATH=/usr/bin:/bin TERM=xterm bash -c 'source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash && ros2 launch navagent/config/carter1_nav.launch.xml' 2>&1 | tee $IO/nav.log; exec bash"
  for i in $(seq 1 90); do [ "$(grep -c 'Managed nodes are active' $IO/nav.log 2>/dev/null)" -ge 2 ] && return 0; sleep 2; done; return 1
}
finish() { experiments/v2.3/formal_cleanup.sh >/dev/null; log "supervisor exit $1 (notice, bashrc hook and lock removed)"; exit $1; }
RECOV=0
while true; do
  log "run_v24.sh start (recoveries so far: $RECOV)"
  setsid experiments/v2.4/night/run_v24.sh "$IO" "$OUT" >> "$ST/run_v24.log" 2>&1 &
  CH=$!
  lost=""
  while kill -0 $CH 2>/dev/null; do
    sleep 15
    if ! sim_up || ! nav_up; then
      sleep 15
      if ! sim_up || ! nav_up; then lost="sim=$(sim_up && echo up || echo down) nav=$(nav_up && echo up || echo down)"
        log "infrastructure lost ($lost); stopping run_v24.sh (pgid $CH)"; kill -TERM -- -$CH 2>/dev/null; sleep 10; kill -KILL -- -$CH 2>/dev/null; break; fi
    fi
  done
  wait $CH; rc=$?
  if [ -z "$lost" ] && grep -q "^V24 NIGHT1 DONE" "$ST/run_v24.log"; then log "V24 NIGHT1 DONE"; finish 0; fi
  if [ -z "$lost" ] && sim_up && nav_up; then log "run_v24.sh stopped by a rule (rc $rc): $(grep '^STOP' $ST/run_v24.log | tail -1)"; finish 2; fi
  [ -z "$lost" ] && lost="sim=$(sim_up && echo up || echo down) nav=$(nav_up && echo up || echo down)"
  if [ $RECOV -ge 1 ]; then log "second infrastructure loss ($lost): stopping, no restart"; finish 3; fi
  RECOV=1; T=$(date -u +%FT%TZ)
  cell=$(cat "$HOME/navagent_experiment.lock" 2>/dev/null)
  {
    echo "{\"recovery\": 1, \"detected\": \"$T\", \"state\": \"$lost\", \"cell_at_loss\": $( [ -n "$cell" ] && echo "$cell" || echo null ),"
    echo " \"sim_log_tail_errors\": $(grep -iE 'error|fatal|killed|segmentation|signal' $IO/sim.log 2>/dev/null | tail -5 | python3 -c 'import json,sys;print(json.dumps([l.strip()[:200] for l in sys.stdin]))'),"
    echo " \"nav_log_tail_errors\": $(grep -iE 'died|fatal|killed|signal' $IO/nav.log 2>/dev/null | tail -5 | python3 -c 'import json,sys;print(json.dumps([l.strip()[:200] for l in sys.stdin]))')}"
  } > "$ST/recovery_1.json"
  log "recovery 1: $lost; saved $ST/recovery_1.json"
  if ! sim_up; then start_sim || { log "simulator restart failed"; finish 4; }; log "simulator restarted"; fi
  start_nav || { log "Nav2 restart failed"; finish 4; }; log "Nav2 restarted"
  sleep 20
  if ! /usr/bin/python3 experiments/v2.3/recovery_checks.py "$IO" "$ST/recovery_checks" >> "$ST/supervisor.log" 2>&1; then
    log "checks a-f after recovery ABNORMAL: stopping"; finish 5; fi
  log "checks a-f after recovery OK (fingerprint 43d7473e...)"
  export NAVAGENT_RUN_NOTE="{\"recovery\": 1, \"detected\": \"$T\", \"state\": \"$lost\", \"restarted\": \"$(date -u +%FT%TZ)\", \"checks_a_f\": \"ok\"}"
done
