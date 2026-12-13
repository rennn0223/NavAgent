#!/usr/bin/env bash
# Resume the stage-4 sweep after an interruption (user request 2026-12-13). Same cells and order as run_s0_s1.sh.
# A cell is done if a run dir started at or after SINCE has the same strategy and L and a summary.json with all
# episodes; a cell whose run dir has no summary.json is resumed with run_m1.py --resume (finished episodes are
# skipped); a cell without a run dir is started fresh. Usage: resume_sweep.sh <io-dir> [SINCE=20261213T1154]
IO=$1; SINCE=${2:-20261213T1154}
cd "$(dirname "$0")/../.."
source /opt/ros/jazzy/setup.bash
set -eo pipefail
R=experiments/nav2_agent/runs
find_run() {  # $1=L $2=strategy -> prints the latest matching run dir (or nothing)
  /usr/bin/python3 - "$R" "$SINCE" "$1" "$2" <<'PY'
import json, sys
from pathlib import Path
runs, since, L, strat = Path(sys.argv[1]), sys.argv[2], float(sys.argv[3]), sys.argv[4]
hit = None
for d in sorted(runs.glob("2026*")):
    if d.name[:len(since)] < since or not (d / "manifest.json").exists():
        continue
    m = json.loads((d / "manifest.json").read_text())
    if m["agent"].get("strategy") == strat and m["agent"]["llm"].get("latency_control", {}).get("target_s") == L:
        hit = d
print(hit or "")
PY
}
cell() {  # $1=L $2=strategy $3=trials
  d=$(find_run "$1" "$2")
  if [ -n "$d" ] && [ -f "$d/summary.json" ]; then echo "== L=$1 $2: done ($d)"; return; fi
  if [ -n "$d" ]; then echo "== L=$1 $2: resume $d"; extra=(--resume "$d"); else echo "== L=$1 $2: start"; extra=(); fi
  /usr/bin/python3 experiments/nav2_agent/run_m1.py --io-dir "$IO" --trials "$3" --target-latency "$1" --strategy "$2" "${extra[@]}" 2>&1 \
    | grep --line-buffered -E "^run|^success|^resume|Error|refuse|changed|cannot"
}
for c in "1 S0" "1 S1" "2 S1" "2 S0" "4 S0" "4 S1" "8 S1" "8 S0"; do set -- $c; cell "$1" "$2" 3; done
cell 4 S1g 1
