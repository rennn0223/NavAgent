"""Approach check for the draft task set (DRAFT.md section 4; user decision 2026-12-13: run after the stage-4
L1 sweep and S1g smoke test, never alongside it). Needs the Nav2 stack up and idle; moves nothing.

For every draft task and every answer object, and for S1's guessed object:
  - the approach pose the agent itself would use: GoalValidator.approach(obj, start) on the live global costmap
    (same validator as run_m1, environment v1.3), right after clearing the costmaps as an episode reset does;
  - whether that pose is inside the success radius of the object (1.0 m, tasks_m1 defaults);
  - the Nav2 planner path length from the start (ComputePathToPose, use_start=True).
An answer is usable if it has a pose, within the radius, with a planner path.

    source /opt/ros/jazzy/setup.bash && /usr/bin/python3 experiments/tasks/approach_check.py --io-dir IO
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))

STARTS = {"c1": (-3.0, -6.0), "c2": (2.5, 0.0), "c3": (-2.0, 5.0)}
RADIUS = 1.0
# DRAFT.md tables (N1-N4, K1): instruction, start, answers, S1's guess
TASKS = [
    ("N1", "去茶几旁邊的沙發", "c2", ["SM_Sofa6_328", "SM_Sofa7_329"], "SM_Sofa8_330"),
    ("N2", "Take me to the plant next to the coffee table.", "c3", ["SM_Plant10"], "SM_TableWorkSecurity7"),
    ("N3", "Take me to the sofa by the coffee table.", "c3", ["SM_Sofa6_328", "SM_Sofa7_329"], "SM_TableWorkSecurity7"),
    ("N4", "去圍欄旁邊的盆栽", "c1", ["SM_Plant7_463", "SM_Plant8"], "SM_Personenleitsystem_A_238"),
    ("K1", "去圍欄旁邊的盆栽", "c2", ["SM_Plant7_463", "SM_Plant8"], "SM_Plant7_463"),
]


def plen(p):
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("approach_check.json"))
    a = ap.parse_args(argv)

    from rclpy.action import ActionClient
    from geometry_msgs.msg import PoseStamped
    from nav2_msgs.action import ComputePathToPose
    from navagent.goals import GoalError
    from navagent.memory import MemoryObject
    from navagent.ros_backend import RosNav
    from run_m1 import make_validator

    dump = json.loads((a.io_dir / "objects.json").read_text())
    objs = {o["id"]: MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]}
    z = {o["id"]: o["z"] for o in dump["objects"]}
    vis = json.loads((ROOT / "experiments" / "visibility" / "visibility.json").read_text())["objects"]

    nav = RosNav("carter1")
    nav.wait_ready(120)
    nav.clear_costmaps()
    time.sleep(2.0)                                   # as the fixed episode reset
    validator, _ = make_validator(nav)
    ac = ActionClient(nav.node, ComputePathToPose, f"/{nav.ns}/compute_path_to_pose")
    if not ac.wait_for_server(timeout_sec=10):
        raise SystemExit("no compute_path_to_pose")

    def msg(x, y, yaw):
        m = PoseStamped()
        m.header.frame_id = "map"
        m.pose.position.x, m.pose.position.y = float(x), float(y)
        m.pose.orientation.z, m.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        return m

    def plan(s, g):
        goal = ComputePathToPose.Goal()
        goal.start, goal.goal, goal.use_start = msg(*s), msg(*g), True
        fut = ac.send_goal_async(goal)
        t0 = time.time()
        while not fut.done() and time.time() - t0 < 10:
            time.sleep(0.01)
        h = fut.result()
        if h is None or not h.accepted:
            return None
        rf = h.get_result_async()
        while not rf.done() and time.time() - t0 < 20:
            time.sleep(0.01)
        r = rf.result()
        return round(plen([(p.pose.position.x, p.pose.position.y) for p in r.result.path.poses]), 2) \
            if r is not None and r.result.path.poses else None

    def check(oid, start):
        o = objs[oid]
        row = {"id": oid, "label": o.label, "visible": vis.get(oid, {}).get("visible"),
               "reason": vis.get(oid, {}).get("reason"), "z": z[oid]}
        try:
            p = validator.approach(o, start)
        except GoalError as e:
            return {**row, "pose": None, "error": e.code, "usable": False}
        d = round(o.dist(p.x, p.y), 2)
        L = plan((*start, 0.0), (p.x, p.y, p.yaw))
        return {**row, "pose": [p.x, p.y, p.yaw], "dist_to_box_m": d, "within_radius": d <= RADIUS,
                "path_m": L, "usable": d <= RADIUS and L is not None}

    res = []
    for tid, text, s, answers, guess in TASKS:
        st = STARTS[s]
        res.append({"task": tid, "instruction": text, "start": s, "answers": [check(i, st) for i in answers],
                    "guess": check(guess, st), "any_answer_usable": None})
        res[-1]["any_answer_usable"] = any(r["usable"] for r in res[-1]["answers"])
        print(json.dumps(res[-1], ensure_ascii=False), flush=True)
    a.out.write_text(json.dumps({"radius_m": RADIUS, "starts": STARTS, "tasks": res}, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
