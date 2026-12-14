"""Summary of the unstick probe (experiments/v2.3/diag/unstick_probe.py; probes only, not an experiment).

Per scenario x arm: arrivals (Nav2 SUCCEEDED or estimated pose within 0.4 m of the goal), median time to arrival,
recoveries, Nav2 errors, and for arm "a" the BackUp outcomes (completed / aborted with error code, fallback used).
Truth (final_true_dist_m) is a diagnosis field only.

    python3 experiments/v2.3/diag/unstick_summary.py PROBE_DIR
"""
import glob
import json
import statistics as st
import sys
from collections import Counter
from pathlib import Path


def main(d):
    rows = [json.loads(Path(f).read_text()) for f in sorted(glob.glob(f"{d}/*.json"))]
    out = {"note": "Probe only (no LLM; not part of any experiment). Truth fields for diagnosis only.", "cells": {}}
    for scen in ("SA", "SC", "BA"):
        for arm in ("current", "a"):
            rs = [r for r in rows if r["scenario"] == scen and r["arm"] == arm]
            if not rs:
                continue
            ok = [r for r in rs if "error" not in r]
            arr = [r["arrived_s"] for r in ok if r["arrived"]]
            steps = [s for r in ok for u in r.get("unstick") or [] for s in u["steps"]]
            trig = sum(1 for r in ok if any(u["steps"] for u in r.get("unstick") or []))
            fb = [r["switch"]["footprint_lethal"] for r in ok if r.get("switch", {}).get("footprint_lethal") is not None]
            out["cells"][f"{scen}/{arm}"] = {
                "n": len(rs), "trigger_failed": len(rs) - len(ok), "arrived": len(arr),
                "arrived_s_median": None if not arr else round(st.median(arr), 1),
                "recoveries": [r["max_recoveries_second"] for r in ok],
                "recoveries_median": None if not ok else st.median([r["max_recoveries_second"] or 0 for r in ok]),
                "nav2_errors": dict(Counter(str((r.get("second_error") or {}).get("code")) for r in ok if r.get("second_error"))),
                "footprint_lethal_at_switch": fb,
                "unstick_triggered": trig,
                "backups": dict(Counter(f"{s['distance_m']} {s['status']} {s['error_code']}" for s in steps)),
                "fallback_used": sum(1 for r in ok for u in r.get("unstick") or [] if len(u["steps"]) > 1),
                "arrived_when_backup_completed": sum(1 for r in ok if r["arrived"] and any(s["completed"] for u in r.get("unstick") or [] for s in u["steps"])),
                "backup_completed_trials": sum(1 for r in ok if any(s["completed"] for u in r.get("unstick") or [] for s in u["steps"])),
            }
    dest = Path(__file__).with_name("unstick_summary.json")
    dest.write_text(json.dumps(out, indent=1) + "\n")
    for k, c in out["cells"].items():
        print(k, json.dumps(c))


if __name__ == "__main__":
    main(sys.argv[1])
