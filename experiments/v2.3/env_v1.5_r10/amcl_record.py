"""Round 10 item E, step 1 (user decision 2026-12-15): record one Nav2 drive of a route for offline AMCL replay. Not part
of any experiment; truth for evaluation only (NTB-6). Read-only towards Nav2 parameters.

Teleport to the task start, AMCL initial pose = truth, clear costmaps, pick the approach pose with the current rule
(ring, as in E1), NavigateToPose; meanwhile `ros2 bag record` (subprocess) records /carter1/scan, /carter1/chassis/odom,
/carter1/tf, /carter1/amcl_pose and /clock, and this script samples the truth pose (simulator) at ~10 Hz into
truth.jsonl (sim_time, x, y, yaw; during the drive also the running AMCL estimate ex, ey, eyaw). Output directory: scratch (bags are not committed).

    /usr/bin/python3 amcl_record.py --io IO --task info-desk --out DIR
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
TOPICS = ["/carter1/scan", "/carter1/chassis/odom", "/carter1/tf", "/carter1/amcl_pose", "/clock"]   # /carter1/odom has no publisher; odometry is also in /carter1/tf
TARGET = {"info-desk": "SM_InformationDesk_A_232", "sofa-from-c2": "SM_Sofa8_330"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io", type=Path, required=True)
    ap.add_argument("--task", choices=sorted(TARGET), required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    from navagent.memory import MemoryObject
    from navagent.ros_backend import RosNav
    from run_m1 import SimIO, make_validator
    task = next(t for t in json.loads((ROOT / "experiments/nav2_agent/tasks_m1.json").read_text())["tasks"]
                if t["id"] == a.task)
    o = next(x for x in json.loads((a.io / "objects.json").read_text())["objects"] if x["id"] == TARGET[a.task])
    nav, sim = RosNav(), SimIO(a.io)
    nav.wait_ready(120)
    v, _ = make_validator(nav)
    s = task["start"]
    sim.reset(s["x"], s["y"], s["yaw_deg"])
    time.sleep(1.0)
    g = sim.gt()
    nav.set_initial_pose(g["x"], g["y"], g["yaw"])
    time.sleep(3.0)
    nav.clear_costmaps()
    time.sleep(2.0)
    a.out.mkdir(parents=True, exist_ok=True)
    bag = a.out / "bag"
    rec = subprocess.Popen(["ros2", "bag", "record", "-o", str(bag), *TOPICS], stdout=subprocess.DEVNULL,
                           stderr=subprocess.STDOUT, start_new_session=True)
    time.sleep(3.0)
    tf = (a.out / "truth.jsonl").open("w")
    for _ in range(10):                              # truth at rest before the goal
        g = sim.gt()
        tf.write(json.dumps({"sim_time": g["sim_time"], "x": g["x"], "y": g["y"], "yaw": g["yaw"]}) + "\n")
        time.sleep(0.1)
    mo = MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth")
    p = v.approach(mo, (s["x"], s["y"]))
    nav.navigate(p)
    t0, state = time.monotonic(), "active"
    while state == "active" and time.monotonic() - t0 < 240:
        state = nav.wait_result(0.1)
        g = sim.gt()
        if g:
            ex, ey, eyaw = nav.pose()   # running AMCL estimate, for the live reference curve
            tf.write(json.dumps({"sim_time": g["sim_time"], "x": g["x"], "y": g["y"], "yaw": g["yaw"],
                                 "ex": ex, "ey": ey, "eyaw": eyaw}) + "\n")
    for _ in range(30):                              # 3 s at rest after arrival
        g = sim.gt()
        tf.write(json.dumps({"sim_time": g["sim_time"], "x": g["x"], "y": g["y"], "yaw": g["yaw"]}) + "\n")
        time.sleep(0.1)
    tf.close()
    os.killpg(rec.pid, signal.SIGINT)
    rec.wait(30)
    meta = {"task": a.task, "start": s, "goal": [p.x, p.y, p.yaw], "result": state, "topics": TOPICS,
            "wall_s": round(time.monotonic() - t0, 1)}
    (a.out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps(meta), flush=True)
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
