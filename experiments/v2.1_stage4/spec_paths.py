"""Path-based speculation metrics (S1_RULES.md section 4), computed after the runs with Nav2 ComputePathToPose
(use_start=True; the robot is not moved). Needs the Nav2 stack up.

Per episode with at least one goal:
  final  = the pose of the last `goal` event (the target the LLM ended up driving to)
  P0     = Nav2 path length from the episode start pose to final
  P1     = Nav2 path length from the robot pose when the LLM's first go_to was executed to final
  used   = clip((P0 - P1) / spec_dist, 0, 1)      (S1 only; spec_dist from analyze_s0_s1.py)
  extra  = driven distance (odometry samples) - P0  (all strategies; S0 gives the baseline)

    source /opt/ros/jazzy/setup.bash && /usr/bin/python3 experiments/v2.1_stage4/spec_paths.py RUN ... --out paths.json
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


def plen(p):
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)

    from rclpy.action import ActionClient
    from geometry_msgs.msg import PoseStamped
    from nav2_msgs.action import ComputePathToPose
    from navagent.ros_backend import RosNav

    nav = RosNav()
    nav.wait_ready()
    ac = ActionClient(nav.node, ComputePathToPose, f"/{nav.ns}/compute_path_to_pose")
    if not ac.wait_for_server(timeout_sec=10):
        raise SystemExit("no compute_path_to_pose")

    def msg(x, y, yaw):
        m = PoseStamped()
        m.header.frame_id = "map"
        m.pose.position.x, m.pose.position.y = float(x), float(y)
        m.pose.orientation.z, m.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        return m

    cache = {}

    def plan(s, g):
        key = tuple(round(v, 2) for v in (*s, *g))
        if key in cache:
            return cache[key]
        goal = ComputePathToPose.Goal()
        goal.start, goal.goal, goal.use_start = msg(*s), msg(*g), True
        fut = ac.send_goal_async(goal)
        t0 = time.time()
        while not fut.done() and time.time() - t0 < 10:
            time.sleep(0.01)
        h = fut.result()
        out = None
        if h is not None and h.accepted:
            rf = h.get_result_async()
            while not rf.done() and time.time() - t0 < 20:
                time.sleep(0.01)
            r = rf.result()
            if r is not None and r.result.path.poses:
                out = round(plen([(p.pose.position.x, p.pose.position.y) for p in r.result.path.poses]), 2)
        cache[key] = out
        return out

    res = {}
    for run in a.runs:
        rows = {}
        for f in sorted(run.glob("*_t*.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines()]
            goals = [e for e in ev if e["event"] == "goal"]
            smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
            if not goals or not smp:
                continue
            rs = next(e for e in ev if e["event"] == "start")["reset"]
            start = (rs["x"], rs["y"], math.radians(next(e for e in ev if e["event"] == "start")["task"]["start"]["yaw_deg"]))
            fp = goals[-1]["pose"]
            final = (fp["x"], fp["y"], fp["yaw"])
            t1 = goals[0]["at"]
            s1 = min(smp, key=lambda s: abs(s["tw"] - t1))
            p1_pose = (s1["x"], s1["y"], 0.0)
            P0, P1 = plan(start, final), plan(p1_pose, final)
            drive = sum(math.dist((x["x"], x["y"]), (y["x"], y["y"])) for x, y in zip(smp, smp[1:]))
            rows[f.stem] = {"P0_m": P0, "P1_m": P1, "drive_m": round(drive, 2),
                            "extra_m": None if P0 is None else round(drive - P0, 2),
                            "progress_before_first_go_to_m": None if None in (P0, P1) else round(P0 - P1, 2)}
        res[run.name] = rows
        print(run.name, len(rows), flush=True)
    a.out.write_text(json.dumps(res, indent=1) + "\n")
    nav.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
