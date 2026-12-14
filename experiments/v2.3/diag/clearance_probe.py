"""POST-HOC ANALYSIS (item 6): body clearance in the unstick probe (true pose incl. yaw, recorded at 10 Hz), and a
check of the yaw-free estimate used for v2.2 (clearance.swept_poses) against the true-yaw clearance on the same
trajectories. Truth for evaluation only. Probe only, not an experiment.

    python3 experiments/v2.3/diag/clearance_probe.py PROBE_DIR IO_DIR/objects.json
"""
import glob
import json
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "experiments" / "nav2_agent"))
import clearance as cl  # noqa: E402
from memory_versions import floor_filter  # noqa: E402


def main(d, objects_json):
    keep, _ = floor_filter("v2.1")
    idx = cl.Index(cl.body_objects(json.loads(Path(objects_json).read_text())["objects"], keep))
    rows = []
    for f in sorted(glob.glob(f"{d}/*.json")):
        r = json.loads(Path(f).read_text())
        tr = r.get("truth") or []
        if not tr or "switch" not in r:
            continue
        k = r["truth_switch_index"]
        after = [(t, x, y, yaw) for t, x, y, yaw in tr[k:]]
        true_after = cl.min_clearance(idx, after)["footprint"]
        steps = [s for u in r.get("unstick") or [] for s in u["steps"]]
        bu = None
        if steps:
            t0 = steps[0]["sim_t"]
            t1 = max(s["sim_t"] + (s["elapsed_sim_s"] or 0) for s in steps)
            win = [p for p in after if t0 - 0.2 <= p[0] <= t1 + 0.2]
            bu = cl.min_clearance(idx, win)["footprint"] if win else None
        # yaw-free estimate on the whole trial vs true yaw on the whole trial
        whole_true = cl.min_clearance(idx, tr)["footprint"]
        smp = [{"sim_t": t, "x": x, "y": y} for t, x, y, _ in tr]
        whole_est = cl.min_clearance(idx, cl.swept_poses(smp, tr[0][3], tr[-1][3]))["footprint"]
        whole_head = cl.min_clearance(idx, cl.headings(smp, tr[0][3]))["footprint"]
        rows.append({"file": Path(f).name, "scenario": r["scenario"], "arm": r["arm"], "arrived": r.get("arrived"),
                     "min_after_switch": true_after, "min_during_backup": bu,
                     "whole_true": whole_true["clearance_m"], "whole_swept_est": whole_est["clearance_m"],
                     "whole_heading_est": whole_head["clearance_m"]})
    cells = {}
    for scen in ("SA", "SC", "BA"):
        for arm in ("current", "a"):
            rs = [x for x in rows if x["scenario"] == scen and x["arm"] == arm]
            if not rs:
                continue
            ma = [x["min_after_switch"]["clearance_m"] for x in rs]
            mb = [x["min_during_backup"]["clearance_m"] for x in rs if x["min_during_backup"]]
            cells[f"{scen}/{arm}"] = {"n": len(rs), "after_switch_min": min(ma), "after_switch_median": round(st.median(ma), 3),
                                      "after_switch_le0": sum(1 for v in ma if v <= 0), "after_switch_lt0.05": sum(1 for v in ma if v < 0.05),
                                      "backup_n": len(mb), "backup_min": min(mb) if mb else None,
                                      "backup_median": round(st.median(mb), 3) if mb else None,
                                      "backup_le0": sum(1 for v in mb if v <= 0), "backup_lt0.05": sum(1 for v in mb if v < 0.05)}
    err_s = [x["whole_swept_est"] - x["whole_true"] for x in rows]
    err_h = [x["whole_heading_est"] - x["whole_true"] for x in rows]
    q = lambda v: {"median": round(st.median(v), 3), "min": round(min(v), 3), "max": round(max(v), 3),
                   "abs_gt_0.05": sum(1 for e in v if abs(e) > 0.05), "n": len(v)}
    out = {"note": "POST-HOC ANALYSIS; probe only; truth for evaluation only.", "cells": cells,
           "method_check": {"swept_minus_true": q(err_s), "heading_minus_true": q(err_h)}, "trials": rows}
    (HERE / "clearance_probe.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "trials"}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
