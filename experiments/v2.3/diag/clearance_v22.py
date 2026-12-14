"""POST-HOC ANALYSIS (user request 2026-12-14 round 3, item 6): minimum body clearance in the 240 v2.2 episodes
(formal round L = 4, 8; block 3 L = 1, 2; block 4 S1g), from the logged truth samples. Truth for evaluation only.

Yaw is not in the v2.2 samples. Main estimate: clearance.swept_poses (heading of motion while moving; at each stop the
yaw is swept from the heading before to the heading after, the last stop ending at the true final yaw). Also kept:
heading only (no sweep), and the circumscribed circle (a yaw-free lower bound, too coarse to be useful here).

    python3 experiments/v2.3/diag/clearance_v22.py IO_DIR/objects.json
"""
import glob
import json
import math
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
import clearance as cl  # noqa: E402
from memory_versions import floor_filter  # noqa: E402

RUNS = {"v2.2 formal (L4,8)": "v22", "block3 (L1,2)": "v22_L12", "block4 (S1g, L4)": "v22_S1g"}


def main(objects_json):
    keep, _ = floor_filter("v2.1")
    objs = cl.body_objects(json.loads(Path(objects_json).read_text())["objects"], keep)
    idx = cl.Index(objs)
    eps = []
    for rnd, sub in RUNS.items():
        for f in sorted(glob.glob(str(ROOT / "experiments/nav2_agent/runs" / sub / "*" / "*" / "*_t*.jsonl"))):
            cell = Path(f).parents[1].name                      # e.g. L4_rep1_S1-v2.2
            L, rep, group = cell.split("_", 2)
            ev = {}
            for line in open(f):
                e = json.loads(line)
                if e["event"] in ("start", "samples", "summary"):
                    ev[e["event"]] = e
            if "summary" not in ev or "samples" not in ev:
                continue
            st0 = ev["start"]["task"]["start"]
            fy = ev["summary"].get("final_gt", {}).get("yaw")
            heads = list(cl.headings(ev["samples"]["samples"], math.radians(st0["yaw_deg"])))
            yaw_err = None if fy is None or not heads else round(math.degrees(abs((heads[-1][3] - fy + math.pi) % (2 * math.pi) - math.pi)), 1)
            m = cl.min_clearance(idx, cl.swept_poses(ev["samples"]["samples"], math.radians(st0["yaw_deg"]), fy))
            mh = cl.min_clearance(idx, heads)
            eps.append({"round": rnd, "L": int(L[1:]), "rep": rep, "group": group, "task": ev["start"]["task"]["id"],
                        "status": ev["summary"]["status"], "success": ev["summary"]["success"],
                        "stuck": (ev["summary"].get("stuck") or {}).get("reason") if ev["summary"].get("stuck") else None,
                        "footprint": m["footprint"], "footprint_heading_only": mh["footprint"],
                        "circle_lower_bound": m["circle_lower_bound"],
                        "final_heading_err_deg": yaw_err})
    by = defaultdict(list)
    for e in eps:
        by[(e["group"], e["task"])].append(e)
    table = {}
    for (g, t), es in sorted(by.items()):
        fc = [e["footprint"]["clearance_m"] for e in es]
        cc = [e["circle_lower_bound"]["clearance_m"] for e in es]
        table[f"{g} | {t}"] = {"n": len(es), "footprint_min": min(fc), "footprint_median": round(st.median(fc), 3),
                               "contact_le0": sum(1 for v in fc if v <= 0), "lt_0.05": sum(1 for v in fc if v < 0.05),
                               "circle_min": min(cc), "circle_le0": sum(1 for v in cc if v <= 0)}
    groups = {}
    for g in sorted({e["group"] for e in eps}):
        es = [e for e in eps if e["group"] == g and e["task"] != "info-desk"]
        fc = [e["footprint"]["clearance_m"] for e in es]
        groups[g] = {"n": len(es), "footprint_median": round(st.median(fc), 3), "footprint_min": min(fc),
                     "contact_le0": sum(1 for v in fc if v <= 0), "lt_0.05": sum(1 for v in fc if v < 0.05),
                     "circle_le0": sum(1 for e in es if e["circle_lower_bound"]["clearance_m"] <= 0)}
    herr = [e["final_heading_err_deg"] for e in eps if e["final_heading_err_deg"] is not None]
    out = {"note": "POST-HOC ANALYSIS. Truth for evaluation only (NTB-6). Footprint yaw = heading of motion (approximation); "
                   "circle = yaw-free lower bound. Boxes are world-axis-aligned bounds (over-size rotated objects).",
           "objects_considered": len(objs), "body_top_m": cl.BODY_TOP_M, "episodes": len(eps),
           "heading_check_final_yaw_err_deg": {"median": st.median(herr), "p90": sorted(herr)[int(0.9 * len(herr))],
                                               "gt_30": sum(1 for v in herr if v > 30), "n": len(herr)},
           "by_group_excl_info_desk": groups, "by_group_task": table, "per_episode": eps}
    dest = HERE / "clearance_v22.json"
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k not in ("per_episode", "by_group_task")}, indent=1, ensure_ascii=False))
    for k, v in table.items():
        print(k, v)


if __name__ == "__main__":
    main(sys.argv[1])
