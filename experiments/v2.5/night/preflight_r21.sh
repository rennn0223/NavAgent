#!/bin/bash
# Round 21 full preflight (as round 20; user request 2026-12-18): every (task file, group flags, L, --only) of
# segment bank12b (formal and dev cells) loaded by run_m1.py --preflight: no ROS, no model request, no motion.
# Exit 0 only if every combination passes.
#   experiments/v2.5/night/preflight_r21.sh IO_DIR LOG
set -u
IO=$1; LOG=$2
cd "$(dirname "$0")/../../.."
CHECK=experiments/v2.5/night/check_r21.py
: > "$LOG"
fail=0
combos=$( { /usr/bin/python3 $CHECK --cells bank12b; /usr/bin/python3 $CHECK --cells bank12b --dev; } \
          | awk '{print $2, $3, $5, $6}' | sort -u)
while read -r group L tasks only; do
  TA="--tasks $PWD/$tasks"; [ "$only" != "-" ] && TA="$TA --only $only"
  out=$(/usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" --preflight \
        $(/usr/bin/python3 $CHECK --args $group $L) $TA 2>&1 < /dev/null)
  rc=$?
  last=$(echo "$out" | tail -1)
  echo "$group L$L $tasks only=$only rc=$rc $last" | tee -a "$LOG"
  echo "$out" | grep '"ok": false' >> "$LOG"
  [ $rc -ne 0 ] && fail=1
done <<< "$combos"
echo "PREFLIGHT $([ $fail = 0 ] && echo OK || echo FAILED)" | tee -a "$LOG"
exit $fail
