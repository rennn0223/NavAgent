"""info-desk look-back (user request 2026-12-13; logs and code only). Stdlib.

Per info-desk episode: strategy, L, goals (spec/LLM, pose), arrival kind, final ground-truth and estimated pose,
AMCL error, distance of the goal pose / final estimated pose / final true pose to the desk box, approach direction
(bearing from the desk centre to the goal pose and to the final true pose), retarget.

    python3 experiments/v2.1_stage4/info_desk.py IO/objects.json RUN ...
"""
import json
import math
import sys
from pathlib import Path


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    objs = {o["id"]: o for o in json.loads(Path(argv[0]).read_text())["objects"]}
    rows = []
    for r in map(Path, argv[1:]):
        m = json.loads((r / "manifest.json").read_text())
        strat = m["agent"].get("strategy", "S0")
        L = m["agent"]["llm"].get("latency_control", {}).get("target_s")
        for f in sorted(r.glob("info-desk_t*.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            s = ev[-1]
            if s.get("event") != "summary":
                continue
            desk = objs[s["chosen_id"]]
            x0, y0, x1, y1 = desk["box"]
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2

            def dbox(x, y):
                return round(math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)), 3)

            def bearing(x, y):
                return round(math.degrees(math.atan2(y - cy, x - cx)))
            goals = [e for e in ev if e["event"] in ("goal", "spec_goal")]
            gp = goals[-1]["pose"]
            fg, fe = s["final_gt"], s["final_est"]
            rows.append({"run": r.name, "strategy": strat, "L": L, "trial": f.stem[-2:], "success": s["success"],
                         "goals": [(e["event"], e["pose"]["x"], e["pose"]["y"]) for e in goals],
                         "retarget": any(e["event"] == "retarget" for e in ev),
                         "arrival": [a["how"] for a in s["arrivals"]],
                         "goal_to_box": dbox(gp["x"], gp["y"]), "goal_bearing_deg": bearing(gp["x"], gp["y"]),
                         "final_est": (fe["x"], fe["y"]), "final_est_to_box": dbox(fe["x"], fe["y"]),
                         "final_est_to_goal": round(math.hypot(fe["x"] - gp["x"], fe["y"] - gp["y"]), 3),
                         "final_gt": (fg["x"], fg["y"]), "final_gt_to_box": s["final_dist_m"],
                         "final_bearing_deg": bearing(fg["x"], fg["y"]), "amcl_err_m": s["est_err_m"],
                         "final_yaw_gt_deg": round(math.degrees(fg["yaw"]))})
    print(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
