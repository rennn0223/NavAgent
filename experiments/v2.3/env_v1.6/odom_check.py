#!/usr/bin/env python3
"""v1.6 check (round 11): does controller_server (DWB) read the robot's current velocity?

DWB's StandardTrajectoryGenerator starts every candidate trajectory from the current velocity and changes it by at
most acc_lim_x * dt per step. With no odometry (v1.5 and earlier: /carter1/odom had no publisher) the start velocity
is 0, so the first step of the chosen trajectory moves at most 2.5 m/s^2 * dt. This listener records, for each
/carter1/evaluation message while the robot drives, the first-step speed of the best trajectory and the odometry
speed on /carter1/chassis/odom. Read-only: it subscribes, publishes nothing.
"""
import argparse
import json
import math
import time
from pathlib import Path


def first_step(traj) -> tuple[float, float] | None:
    """(speed, dt) of the first pose step of a dwb_msgs/Trajectory2D-like object; None if under two poses."""
    if len(traj.poses) < 2 or len(traj.time_offsets) < 2:
        return None
    t = [o.sec + o.nanosec * 1e-9 for o in traj.time_offsets[:2]]
    dt = t[1] - t[0]
    if dt <= 0:
        return None
    p0, p1 = traj.poses[0], traj.poses[1]
    return math.hypot(p1.x - p0.x, p1.y - p0.y) / dt, dt


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seconds", type=float, default=120.0)
    a = ap.parse_args(argv)
    import rclpy
    from dwb_msgs.msg import LocalPlanEvaluation
    from nav_msgs.msg import Odometry
    rclpy.init()
    node = rclpy.create_node("odom_check_v16")
    odom = {"v": None}
    rows = []
    node.create_subscription(Odometry, "/carter1/chassis/odom",
                             lambda m: odom.update(v=m.twist.twist.linear.x), 10)

    def on_eval(m):
        if not m.twists or odom["v"] is None:
            return
        fs = first_step(m.twists[m.best_index].traj)
        if fs:
            rows.append({"odom_vx": round(odom["v"], 3), "first_step_speed": round(fs[0], 3), "dt": round(fs[1], 4),
                         "cmd_vx": round(m.twists[m.best_index].traj.velocity.x, 3)})
    node.create_subscription(LocalPlanEvaluation, "/carter1/evaluation", on_eval, 10)
    t0 = time.monotonic()
    while time.monotonic() - t0 < a.seconds:
        rclpy.spin_once(node, timeout_sec=0.1)
    moving = [r for r in rows if r["odom_vx"] > 0.3]
    zero_bound = [round(2.5 * r["dt"], 3) for r in moving]
    out = {"n_eval": len(rows), "n_moving": len(moving),
           "median_odom_vx_moving": sorted(r["odom_vx"] for r in moving)[len(moving) // 2] if moving else None,
           "median_first_step_speed_moving": sorted(r["first_step_speed"] for r in moving)[len(moving) // 2] if moving else None,
           "median_zero_start_bound": sorted(zero_bound)[len(zero_bound) // 2] if zero_bound else None,
           "share_above_zero_start_bound": round(sum(r["first_step_speed"] > 2.5 * r["dt"] + 1e-3 for r in moving)
                                                 / len(moving), 3) if moving else None,
           "samples": rows[::10]}
    a.out.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "samples"}), flush=True)
    import os
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
