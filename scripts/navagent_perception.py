"""Perception worker (SPEC M2): frames from navagent_sim.py -> OWLv2 -> robot-relative observations.

Run with Isaac Sim's python (torch/transformers bundled), next to the simulator:

    env -i HOME=$HOME PATH=/usr/bin:/bin ~/isaacsim-5.1.0/python.sh scripts/navagent_perception.py --io-dir <dir>

Takes the newest frame in <io-dir>/frames (older ones are dropped: latency over completeness), writes one
JSON line per frame to <io-dir>/obs.jsonl: {"sim_time", "detect_s", "dets": [{label, score, box, p_base,
depth_m, width_m}]}. The worker never sees the robot pose; the agent side maps observations with the
estimated pose at ``sim_time``.
"""
from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from navagent.owl_detector import OwlDetector, auto_exposure, lift  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--io-dir", required=True, type=Path)
ap.add_argument("--threshold", type=float, default=0.2,
                help="0.2 (vision-nav used 0.25): darker scene; mapping needs >= 2 sightings anyway")
args = ap.parse_args()

stop = False


def _stop(*_):
    global stop
    stop = True


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)

frames = args.io_dir / "frames"
cam = json.loads((args.io_dir / "camera.json").read_text())
det = OwlDetector(threshold=args.threshold)
(args.io_dir / "perception.json").write_text(json.dumps({"detector": det.manifest(), "camera": cam}))
print(f"[perception] ready on {det.device}", flush=True)
n, t_last = 0, time.time()
with (args.io_dir / "obs.jsonl").open("a") as out:
    while not stop:
        pending = sorted(frames.glob("*[0-9].npz"))
        if not pending:
            time.sleep(0.05)
            continue
        for old in pending[:-1]:
            old.unlink(missing_ok=True)
        f = pending[-1]
        try:
            data = np.load(f)
            rgb, depth, sim_time = data["rgb"], data["depth"], float(data["sim_time"])
        except (OSError, ValueError, KeyError, EOFError):
            time.sleep(0.05)
            continue
        finally:
            f.unlink(missing_ok=True)
        t0 = time.time()
        dets = lift(det.detect(auto_exposure(rgb)), depth, cam)
        out.write(json.dumps({"sim_time": round(sim_time, 3), "detect_s": round(time.time() - t0, 3),
                              "dets": dets}) + "\n")
        out.flush()
        n += 1
        if time.time() - t_last > 30:
            print(f"[perception] {n} frames, last {len(dets)} dets", flush=True)
            t_last = time.time()
