"""Record lidar scans along the info-desk route (2026-12-13 decision 4: map vs scene at the elevator lobby).

Diagnostic only, no LLM: teleport carter1 to the info-desk start, send the Nav2 goal the v1.2 oracle runs used,
and log every ~0.5 s (wall): the scan (front_3d_lidar frame), the simulator truth pose, the AMCL estimate.
Truth is used here for analysis only (NTB-6); nothing goes back to the agent. Output: <out>/scans.jsonl

    source /opt/ros/jazzy/setup.bash
    /usr/bin/python3 experiments/v2.1_stage2/scan_record.py --io-dir <dir> --out <dir> [--trials 2]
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
from navagent.goals import Pose  # noqa: E402
from navagent.ros_backend import RosNav, _yaw  # noqa: E402
from rclpy.time import Time  # noqa: E402
from run_m1 import SimIO  # noqa: E402

START = (-3.0, -6.0, 180.0)                    # tasks_m1.json info-desk start
GOAL = Pose(-8.05, -11.05, -1.9849)            # approach pose of SM_InformationDesk_A_232 in run 20261212T180114Z_3d70ad97


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--trials", type=int, default=2)
    ap.add_argument("--timeout", type=float, default=240.0)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    sim, nav = SimIO(a.io_dir), RosNav("carter1")
    nav.wait_ready(60)
    t = nav.tf.lookup_transform("base_link", "front_3d_lidar", Time(), timeout=__import__("rclpy").duration.Duration(seconds=5))
    lidar = {"x": t.transform.translation.x, "y": t.transform.translation.y, "yaw": _yaw(t.transform.rotation)}
    with (a.out / "scans.jsonl").open("w") as fh:
        fh.write(json.dumps({"lidar_in_base_link": lidar, "start": START, "goal": GOAL.__dict__}) + "\n")
        for trial in range(a.trials):
            nav.cancel(); time.sleep(1.0); nav.reset_state()
            sim.reset(*START)
            for _ in range(3):
                nav.set_initial_pose(START[0], START[1], math.radians(START[2])); time.sleep(1.0)
            nav.clear_costmaps(); time.sleep(2.0)
            nav.navigate(GOAL)
            t0, last = time.monotonic(), None
            while time.monotonic() - t0 < a.timeout and nav.nav_state() == "active":
                sc = nav.scan
                if sc is not None and sc[0] != last:
                    last = sc[0]
                    g, est = sim.gt() or {}, nav._try_pose()
                    fh.write(json.dumps({"trial": trial, "tw": round(time.time(), 3), "sim_t": g.get("sim_time"),
                                         "truth": [g.get("x"), g.get("y"), g.get("yaw")],
                                         "est": None if est is None else [round(v, 4) for v in est],
                                         "angle_min": sc[2], "angle_inc": sc[3], "range_max": sc[5],
                                         "ranges": [round(r, 3) if math.isfinite(r) else None for r in sc[1]]}) + "\n")
                time.sleep(0.5)
            print(f"trial {trial}: {nav.nav_state()} after {time.monotonic() - t0:.0f} s", flush=True)
    nav.cancel()
    nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
