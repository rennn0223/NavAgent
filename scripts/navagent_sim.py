"""Headless Isaac Sim for NavAgent v2 (SPEC Part IV): Office scene, carter1 only, ROS 2 bridge on.

Run with Isaac Sim's python, outside conda and without sourcing ROS (the bridge uses its bundled
Jazzy libraries and talks to host Jazzy over DDS):

    env -i HOME=$HOME PATH=/usr/bin:/bin ~/isaacsim-5.1.0/python.sh scripts/navagent_sim.py

carter2/carter3 and their OmniGraphs are deactivated to save memory, and so are carter1's camera
graphs unless --cameras; carter1 keeps clock, TF, odometry, lidars and cmd_vel, so the stock carter_navigation Nav2 params work.
Prints one status line per ~10 s of wall time. Ctrl-C (SIGINT) or SIGTERM stops it cleanly.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import signal
import sys
import time
from pathlib import Path

from isaacsim import SimulationApp  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--scene", default=str(Path(__file__).resolve().parents[1] / "USD" / "NavAgent.usd"))
ap.add_argument("--keep-robots", default="1", help="comma list of carter indices to keep (default: 1)")
ap.add_argument("--cameras", action="store_true",
                help="keep the stock hawk/owl camera graphs (off by default: M1 needs lidar only, cameras cost render time)")
ap.add_argument("--io-dir", default=None,
                help="dir for the runner protocol: writes objects.json and gt_pose.json, serves reset.json")
ap.add_argument("--list-graphs", action="store_true", help="print every OmniGraph path and exit")
args = ap.parse_args()

app = SimulationApp({"headless": True, "anti_aliasing": 0})

import omni.kit.app  # noqa: E402
import omni.timeline  # noqa: E402
import omni.usd  # noqa: E402

omni.kit.app.get_app().get_extension_manager().set_extension_enabled_immediate("isaacsim.ros2.bridge", True)

ctx = omni.usd.get_context()
if not ctx.open_stage(args.scene):
    sys.exit(f"cannot open {args.scene}")
t0 = time.time()
while ctx.get_stage_loading_status()[2]:
    app.update()
    if time.time() - t0 > 900:
        sys.exit("stage did not finish loading")
stage = ctx.get_stage()
print(f"[navagent_sim] stage loaded in {time.time() - t0:.0f} s", flush=True)

keep = {int(i) for i in args.keep_robots.split(",") if i}
robots = [p for p in stage.GetPrimAtPath("/World").GetChildren() if p.GetName().startswith("Nova_Carter_ROS_")]
graphs = [p for p in stage.Traverse() if p.GetTypeName() == "OmniGraph"]
if args.list_graphs:
    for g in graphs:
        print("graph", g.GetPath())
    for r in robots:
        print("robot", r.GetPath())
    app.close()
    sys.exit(0)

dropped = []
for r in robots:
    if int(r.GetName().rsplit("_", 1)[1]) not in keep:
        r.SetActive(False)
        dropped.append(str(r.GetPath()))
cams = 0
if not args.cameras:
    for g in graphs:
        path = str(g.GetPath())
        if g.IsValid() and g.IsActive() and any(k in path for k in ("_hawk/", "_owl/")):
            g.SetActive(False)
            cams += 1
print(f"[navagent_sim] deactivated robots {dropped}, camera graphs {cams}", flush=True)

stop = False


def _stop(*_):
    global stop
    stop = True


signal.signal(signal.SIGINT, _stop)
signal.signal(signal.SIGTERM, _stop)

ROBOT = "/World/Nova_Carter_ROS_1"
io = Path(args.io_dir) if args.io_dir else None


def write_json(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj))
    os.replace(tmp, path)  # readers never see a half-written file


def dump_objects(path: Path) -> int:
    """World XY boxes of labeled office prims: oracle memory and scoring only (SPEC NTB-6)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from navagent.labels import label_of
    from pxr import Usd, UsdGeom
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
    objs = []
    for prim in stage.Traverse():
        path_s = str(prim.GetPath())
        if not path_s.startswith("/World/office/"):
            continue
        label = label_of(prim.GetName())
        if not label or (prim.GetParent() and label_of(prim.GetParent().GetName()) == label):
            continue
        r = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        if r.IsEmpty():
            continue
        lo, hi = r.GetMin(), r.GetMax()
        objs.append({"id": prim.GetName(), "label": label, "prim": path_s,
                     "box": [round(lo[0], 3), round(lo[1], 3), round(hi[0], 3), round(hi[1], 3)],
                     "z": [round(lo[2], 3), round(hi[2], 3)]})
    write_json(path, {"scene": args.scene, "objects": objs})
    return len(objs)


timeline = omni.timeline.get_timeline_interface()
timeline.play()
for _ in range(10):
    app.update()
robot = None
reset_seq = None
if io:
    io.mkdir(parents=True, exist_ok=True)
    for name in ("reset.json", "reset_done.json", "gt_pose.json"):
        (io / name).unlink(missing_ok=True)
    print(f"[navagent_sim] objects: {dump_objects(io / 'objects.json')}", flush=True)
    from isaacsim.core.experimental.prims import Articulation
    robot = Articulation(ROBOT)


def gt_pose():
    pos, quat = robot.get_world_poses()
    p, q = pos.numpy()[0], quat.numpy()[0]
    w, x, y, z = (float(v) for v in q)
    return float(p[0]), float(p[1]), math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def serve_io(frame: int) -> None:
    global reset_seq
    x, y, yaw = gt_pose()
    write_json(io / "gt_pose.json", {"sim_time": timeline.get_current_time(), "x": x, "y": y, "yaw": yaw})
    req = io / "reset.json"
    if not req.exists():
        return
    try:
        r = json.loads(req.read_text())
    except ValueError:
        return
    if r.get("seq") == reset_seq:
        return
    half = math.radians(float(r["yaw_deg"])) / 2
    robot.set_world_poses(positions=[[float(r["x"]), float(r["y"]), 0.0]],
                          orientations=[[math.cos(half), 0.0, 0.0, math.sin(half)]])
    robot.set_velocities(linear_velocities=[[0.0, 0.0, 0.0]], angular_velocities=[[0.0, 0.0, 0.0]])
    for _ in range(30):
        app.update()
    reset_seq = r.get("seq")
    x, y, yaw = gt_pose()
    write_json(io / "reset_done.json", {"seq": reset_seq, "x": x, "y": y, "yaw": yaw})
    print(f"[navagent_sim] reset {reset_seq} -> ({x:.2f}, {y:.2f}, {math.degrees(yaw):.0f} deg)", flush=True)


frames, last = 0, time.time()
n = 0
while not stop and app.is_running():
    app.update()
    frames += 1
    n += 1
    if io and n % 3 == 0:
        serve_io(n)
    if time.time() - last >= 10:
        print(f"[navagent_sim] sim_time={timeline.get_current_time():.1f}s fps={frames / (time.time() - last):.1f}",
              flush=True)
        frames, last = 0, time.time()
timeline.stop()
app.close()
