#!/usr/bin/env bash
# Start (or restart) the headless simulation stack in tmux sessions: sim, nav, and optionally perc.
#   scripts/navagent_stack.sh <io-dir> [--perception | --perception-vlm] [extra navagent_sim.py args...]
# Waits until Nav2 accepts goals (prints STACK_READY) or gives up after 10 minutes.
set -u
IO=${1:?io-dir}; shift
PERC=0; PERC_ARGS=""
if [ "${1:-}" = "--perception" ]; then PERC=1; shift; fi
if [ "${1:-}" = "--perception-vlm" ]; then PERC=1; PERC_ARGS="--detector vlm"; shift; fi
SIM_ARGS="$*"
REPO=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$IO"
for s in perc nav sim; do tmux kill-session -t $s 2>/dev/null; done
pkill -f navagent_sim.py 2>/dev/null; pkill -f navagent_perception.py 2>/dev/null; sleep 3
rm -rf "$IO"/frames "$IO"/obs.jsonl "$IO"/gt_pose.json "$IO"/reset*.json

tmux new-session -d -s sim "cd $REPO && env -i HOME=\$HOME PATH=/usr/bin:/bin TERM=xterm \
  ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py --io-dir $IO $SIM_ARGS 2>&1 | tee $IO/sim.log"
for i in $(seq 1 120); do [ -f "$IO/gt_pose.json" ] && break; sleep 5; done
[ -f "$IO/gt_pose.json" ] || { echo "sim did not start"; exit 1; }

tmux new-session -d -s nav "cd $REPO && env -i HOME=\$HOME PATH=/usr/bin:/bin TERM=xterm bash -c \
  'source /opt/ros/jazzy/setup.bash && source ~/IsaacSim-ros_workspaces/jazzy_ws/install/setup.bash && \
   ros2 launch navagent/config/carter1_nav.launch.xml' 2>&1 | tee $IO/nav.log"
if [ $PERC = 1 ]; then
  tmux new-session -d -s perc "cd $REPO && env -i HOME=\$HOME PATH=/usr/bin:/bin TERM=xterm \
    ~/isaacsim-5.1.0/python.sh scripts/navagent_perception.py --io-dir $IO $PERC_ARGS 2>&1 | tee $IO/perc.log"
fi
for i in $(seq 1 60); do
  grep -q "Managed nodes are active" "$IO/nav.log" 2>/dev/null && { echo STACK_READY; exit 0; }
  sleep 10
done
echo "nav2 not ready"; exit 1
