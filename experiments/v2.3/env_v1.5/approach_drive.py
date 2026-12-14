"""Step 5 (user decision 2026-12-14 round 7): approach-point re-check after E1 / E2. Nav2 goals only, no LLM, not part of
any experiment; truth for evaluation only (NTB-6). Run after E1 / E2, with Nav2 idle.

For every target (v2.3 formal set: N/K answer objects and S1 guesses from experiments/tasks/tasks_nk.json; for the L1
m1 tasks, the objects any E1 / E2 episode actually sent as its first go_to): teleport to the task start, set the AMCL
initial pose to truth, clear the costmaps, compute the approach pose the agent would use (run_m1.make_validator ->
GoalValidator.approach on the live global costmap), read the global and local costmap values at that pose, send one
NavigateToPose and wait. Reported: Nav2 result, largest number_of_recoveries, nav time, footprint clearance at the end
(truth pose, all floor objects, clearance.py) and to the target, distance to the target box, contact events.

    python3 approach_drive.py --io IO --runs RUNS_DIR [RUNS_DIR ...] --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag")]
TIMEOUT_S = 240.0   # wall clock per goal


def cost_class(v) -> str | None:
    if v is None:
        return None
    return "lethal" if v == 100 else "inscribed" if v == 99 else "inflated" if v >= 1 else "free" if v == 0 else "unknown"


def first_go_tos(run_dirs: list[Path]) -> dict[str, set[str]]:
    """task id -> object ids sent as the first go_to in any episode under run_dirs."""
    out: dict[str, set[str]] = {}
    for rd in run_dirs:
        for f in rd.glob("*/*/*_t*.jsonl"):
            tid, first = None, None
            for line in f.read_text().splitlines():
                if not line.strip():
                    continue
                e = json.loads(line)
                if e.get("event") == "start":
                    tid = e["task"]["id"]
                if first is None and e.get("event") == "turn" and (e.get("call") or {}).get("tool") == "go_to":
                    first = (e["call"].get("args") or {}).get("id")
            if tid and first:
                out.setdefault(tid, set()).add(first)
    return out


def targets(run_dirs: list[Path]) -> list[dict]:
    m1 = {t["id"]: t for t in json.loads((ROOT / "experiments/nav2_agent/tasks_m1.json").read_text())["tasks"]}
    nk = json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())["tasks"]
    rows = []
    for tid, ids in sorted(first_go_tos(run_dirs).items()):
        if tid in m1:
            for oid in sorted(ids):
                rows.append({"task": tid, "start": m1[tid]["start"], "object": oid, "role": "L1 first go_to (E1/E2)"})
    for t in nk:
        for oid in t["answers"]:
            rows.append({"task": t["id"], "start": t["start"], "object": oid, "role": "answer"})
        if t.get("s1_guess") and t["s1_guess"] not in t["answers"]:
            rows.append({"task": t["id"], "start": t["start"], "object": t["s1_guess"], "role": "S1 guess"})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io", type=Path, required=True)
    ap.add_argument("--runs", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--list-only", action="store_true")
    a = ap.parse_args(argv)
    rows = targets(a.runs)
    if a.list_only:
        print(json.dumps(rows, indent=1))
        return 0
    from clearance import clearance
    from navagent.goals import GoalError
    from navagent.memory import MemoryObject
    from navagent.ros_backend import RosNav
    from run_m1 import SimIO, make_validator
    dump = json.loads((a.io / "objects.json").read_text())["objects"]
    objs = {o["id"]: o for o in dump}
    floor = [o for o in dump if o["z"][0] < 0.8 and o["z"][1] > 0.05 and o["label"] not in ("floor", "ceiling")]
    nav, sim = RosNav(), SimIO(a.io)
    nav.wait_ready(120)
    validator, _ = make_validator(nav)
    cf = a.io / "contacts.jsonl"
    res = []
    for r in rows:
        s = r["start"]
        sim.reset(s["x"], s["y"], s["yaw_deg"])
        time.sleep(1.0)
        g = sim.gt()
        nav.set_initial_pose(g["x"], g["y"], g["yaw"])
        time.sleep(3.0)
        nav.clear_costmaps()
        time.sleep(2.0)
        o = objs[r["object"]]
        mo = MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth")
        out = dict(r)
        try:
            p = validator.approach(mo, (s["x"], s["y"]))
        except GoalError as e:
            out.update({"approach": None, "error": e.code})
            res.append(out)
            print(json.dumps(out), flush=True)
            continue
        gcm = nav.costmap()
        gv = gcm.value(*gcm.cell(p.x, p.y)) if gcm else None
        out.update({"approach": [round(p.x, 3), round(p.y, 3), round(p.yaw, 4)],
                    "approach_dist_to_box_m": round(mo.dist(p.x, p.y), 3),
                    "approach_global_cost": gv, "approach_global_class": cost_class(gv)})
        n0 = len(cf.read_text().splitlines()) if cf.exists() else 0
        t0 = time.monotonic()
        nav.navigate(p)
        state = nav.wait_result(TIMEOUT_S)
        if state == "active":
            nav.cancel()
            state = "timeout"
        time.sleep(1.0)
        g = sim.gt()
        fb = nav.goal_feedback()[-1]
        ev = [json.loads(x) for x in (cf.read_text().splitlines()[n0:] if cf.exists() else [])]
        out.update({"result": state, "error": nav.last_error() if state == "failed" else None,
                    "wall_s": round(time.monotonic() - t0, 1), "max_recoveries": fb["max_recoveries"],
                    "nav_time_s": fb["nav_time_last_s"], "end_gt": [round(g["x"], 3), round(g["y"], 3), round(g["yaw"], 4)],
                    "end_dist_to_box_m": round(mo.dist(g["x"], g["y"]), 3),
                    "end_clearance_target_m": round(clearance(g["x"], g["y"], g["yaw"], o["box"]), 3),
                    "end_min_clearance_m": round(min(clearance(g["x"], g["y"], g["yaw"], q["box"]) for q in floor), 3),
                    "contacts": [{k: e[k] for k in ("type", "body", "other", "sim_t")} for e in ev]})
        res.append(out)
        print(json.dumps(out), flush=True)
    a.out.write_text(json.dumps({"label": "approach re-check, not part of any experiment (round 7 step 5)",
                                 "timeout_s": TIMEOUT_S, "rows": res}, indent=1) + "\n")
    sys.stdout.flush()
    import os
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
