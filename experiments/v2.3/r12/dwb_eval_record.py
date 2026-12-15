"""Round 12 decision 1 (2026-12-15): record DWB's /<ns>/evaluation (dwb_msgs/LocalPlanEvaluation; published because the
running controller already has publish_evaluation and debug_trajectory_details true) and the controller's command,
to find why the robot holds zero velocity 0.10-0.13 m from a goal. Read-only subscriber; no parameter is touched.

    /usr/bin/python3 dwb_eval_record.py OUT.jsonl [--ns carter1]

One line per evaluation (wall time `tw`): number of trajectories, best index, best velocity and per-critic scores,
and the best-scoring trajectory with forward speed > 0.01 m/s (if any) with its per-critic scores.
"""
from __future__ import annotations

import argparse
import json
import time


def summarise(msg) -> dict:
    def traj(i):
        t = msg.twists[i]
        return {"vx": round(t.traj.velocity.x, 4), "wz": round(t.traj.velocity.theta, 4), "total": round(t.total, 4),
                "scores": {s.name: [round(s.raw_score, 4), s.scale] for s in t.scores}}
    out = {"tw": round(time.time(), 3), "n": len(msg.twists), "best": msg.best_index}
    if not msg.twists:
        return out
    out["best_traj"] = traj(msg.best_index)
    fwd = [i for i, t in enumerate(msg.twists) if t.traj.velocity.x > 0.01 and t.total >= 0]
    if fwd:
        out["best_fwd"] = traj(min(fwd, key=lambda i: msg.twists[i].total))
    rot = [i for i, t in enumerate(msg.twists) if abs(t.traj.velocity.x) <= 0.01 and abs(t.traj.velocity.theta) > 0.01
           and t.total >= 0]
    if rot:
        out["best_rot"] = traj(min(rot, key=lambda i: msg.twists[i].total))
    out["n_negative"] = sum(t.total < 0 for t in msg.twists)
    return out


def main(argv=None) -> int:
    import rclpy
    from dwb_msgs.msg import LocalPlanEvaluation
    from geometry_msgs.msg import Twist
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--ns", default="carter1")
    a = ap.parse_args(argv)
    rclpy.init()
    node = rclpy.create_node("navagent_dwb_eval_record")
    f = open(a.out, "a", buffering=1)
    node.create_subscription(LocalPlanEvaluation, f"/{a.ns}/evaluation", lambda m: f.write(json.dumps(summarise(m)) + "\n"), 10)

    def cmd(m):
        f.write(json.dumps({"tw": round(time.time(), 3), "cmd": [round(m.linear.x, 4), round(m.angular.z, 4)]}) + "\n")
    node.create_subscription(Twist, f"/{a.ns}/cmd_vel_nav", cmd, 10)    # geometry_msgs/Twist on this setup
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
