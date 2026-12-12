"""M2 mapping tour (SPEC §24): drive a fixed route with Nav2 and record camera frames with the robot's
estimated pose, so different detectors can build object memory from the same frames.

Needs navagent_sim.py running with --camera and --io-dir (and no perception worker consuming frames),
plus Nav2. Run with the system python and host Jazzy sourced:

    /usr/bin/python3 experiments/nav2_agent/tour_m2.py --io-dir <dir>

Output: runs/<tour_id>/frames/*.npz (copied as written by the simulator) and frames.jsonl, one line per
frame: {"file", "sim_time", "est": [x, y, yaw] (AMCL via TF at the frame time), "gt": [x, y, yaw],
"gt_sim_time"}. Only "est" may be used to build memory; "gt" is for evaluating pose error (NTB-6).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from run_m1 import SimIO, git_head  # noqa: E402

from navagent.goals import GoalError, GoalValidator, Pose  # noqa: E402
from navagent.ros_backend import RosNav  # noqa: E402

# Lobby loop (the area of the M1 tasks). At each stop the robot turns to four headings.
ROUTE_VERSION = "lobby-v1"
ROUTE = [(2.5, 0.0), (2.0, 8.0), (-1.0, 8.5), (-5.0, 7.0), (-10.0, 8.0), (-14.0, 9.0), (-10.0, -3.0),
         (-8.0, -10.0), (-3.0, -6.0), (0.5, -7.5), (4.0, -9.0), (4.0, -2.0)]
HEADINGS_DEG = (0, 90, 180, 270)


class Recorder(threading.Thread):
    def __init__(self, io_dir: Path, out: Path, nav: RosNav, sim: SimIO, period_s: float):
        super().__init__(daemon=True)
        self.src, self.out, self.nav, self.sim, self.period = io_dir / "frames", out, nav, sim, period_s
        (out / "frames").mkdir(parents=True, exist_ok=True)
        self.log = (out / "frames.jsonl").open("w")
        self.stop_flag = threading.Event()
        self.last_t = -1e9
        self.n = self.no_pose = 0

    def run(self):
        while not self.stop_flag.is_set():
            files = sorted(f for f in self.src.glob("*.npz") if ".tmp" not in f.name)  # skip files being written
            if files:
                f = files[-1]
                t = float(f.stem)
                if t - self.last_t >= self.period:
                    self._take(f, t)
            time.sleep(0.05)
        self.log.close()

    def _take(self, f: Path, t: float):
        dst = self.out / "frames" / f.name
        try:
            shutil.copyfile(f, dst)
        except OSError:
            return
        est = None
        for _ in range(10):  # TF for this stamp may arrive slightly later
            est = self.nav.pose_at(t)
            if est is not None:
                break
            time.sleep(0.05)
        g = self.sim.gt() or {}
        if est is None:
            self.no_pose += 1
        self.log.write(json.dumps({"file": f.name, "sim_time": t,
                                   "est": [round(v, 4) for v in est] if est else None,
                                   "gt": [round(g[k], 4) for k in ("x", "y", "yaw")] if g else None,
                                   "gt_sim_time": g.get("sim_time")}) + "\n")
        self.log.flush()
        self.last_t = t
        self.n += 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--io-dir", required=True, type=Path)
    ap.add_argument("--period", type=float, default=1.0, help="sim seconds between recorded frames")
    ap.add_argument("--goal-timeout", type=float, default=60.0)
    ap.add_argument("--out", type=Path, default=Path(__file__).with_name("runs"))
    args = ap.parse_args(argv)

    sim = SimIO(args.io_dir)
    nav = RosNav("carter1")
    nav.wait_ready(120)
    val = GoalValidator(nav.grid)
    tour_id = "tour_" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:6]
    out = args.out / tour_id
    out.mkdir(parents=True)
    cam = json.loads((args.io_dir / "camera.json").read_text())
    shutil.copyfile(args.io_dir / "camera.json", out / "camera.json")
    shutil.copyfile(args.io_dir / "objects.json", out / "objects.json")

    x0, y0 = ROUTE[0]
    nav.cancel()
    nav.reset_state()
    sim.reset(x0, y0, 90.0)
    for _ in range(3):
        nav.set_initial_pose(x0, y0, math.radians(90.0))
        time.sleep(1.0)
    nav.clear_costmaps()
    time.sleep(2.0)

    rec = Recorder(args.io_dir, out, nav, sim, args.period)
    rec.start()
    goals, t0 = [], time.monotonic()
    for x, y in ROUTE:
        for h in HEADINGS_DEG:
            yaw = math.radians(h)
            try:
                val.check_point(x, y, yaw)
            except GoalError as e:
                goals.append({"x": x, "y": y, "yaw_deg": h, "result": "INVALID:" + e.code})
                break
            ts = time.monotonic()
            nav.navigate(Pose(x, y, yaw))
            res = nav.wait_result(args.goal_timeout)
            if res == "active":
                nav.cancel()
                res = "timeout"
            goals.append({"x": x, "y": y, "yaw_deg": h, "result": res, "s": round(time.monotonic() - ts, 1)})
            print(json.dumps(goals[-1]), flush=True)
    rec.stop_flag.set()
    rec.join()
    manifest = {"tour_id": tour_id, "git_head": git_head(), "route_version": ROUTE_VERSION, "route": ROUTE,
                "headings_deg": HEADINGS_DEG, "period_s": args.period, "camera": cam, "frames": rec.n,
                "frames_without_pose": rec.no_pose, "wall_s": round(time.monotonic() - t0, 1), "goals": goals}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"tour {tour_id}: {rec.n} frames ({rec.no_pose} without pose) -> {out}", flush=True)
    nav.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
