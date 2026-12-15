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
ap.add_argument("--camera", default=None, metavar="HxW",
                help="add a front RGB-D camera (e.g. 480x640) and write frames to <io-dir>/frames (M2)")
ap.add_argument("--hfov-deg", type=float, default=90.0)
ap.add_argument("--frame-period", type=float, default=0.5, help="sim seconds between written frames")
ap.add_argument("--dome-intensity", type=float, default=1000.0,
                help="extra dome light when --camera (vision-nav default; the stock office is too dark)")
ap.add_argument("--list-graphs", action="store_true", help="print every OmniGraph path and exit")
ap.add_argument("--contacts", action="store_true",
                help="report contacts of the robot's rigid bodies to <io-dir>/contacts.jsonl and write a collider census "
                     "(experiments/nav2_agent/contacts.py; prepared 2026-12-14 round 4, off by default, evaluation only)")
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


CAMERA = ROBOT + "/chassis_link/navagent_cam"
CAM_XYZ = (0.30, 0.0, 0.55)  # on chassis_link, same mount as vision-nav
cam_sensor = None
if args.camera:
    from pxr import Gf, UsdGeom, UsdLux
    ch, cw = (int(v) for v in args.camera.lower().split("x"))
    cam = UsdGeom.Camera.Define(stage, CAMERA)
    h_ap = 20.955
    cam.CreateHorizontalApertureAttr(h_ap)
    cam.CreateVerticalApertureAttr(h_ap * ch / cw)
    cam.CreateFocalLengthAttr(h_ap / (2 * math.tan(math.radians(args.hfov_deg) / 2)))
    cam.CreateClippingRangeAttr(Gf.Vec2f(0.05, 100.0))
    # USD cameras look down -Z with +Y up; robot frame is +X forward, +Z up.
    m = Gf.Matrix4d((0, -1, 0, 0), (0, 0, 1, 0), (-1, 0, 0, 0), (CAM_XYZ[0], CAM_XYZ[1], CAM_XYZ[2], 1))
    xf = UsdGeom.Xformable(cam.GetPrim())
    xf.ClearXformOpOrder()
    xf.AddTransformOp().Set(m)
    if args.dome_intensity > 0:
        UsdLux.DomeLight.Define(stage, "/World/navagent_dome").CreateIntensityAttr(args.dome_intensity)
    # Extrinsics in the robot root frame (= base_link): a one-off calibration, not a per-frame pose.
    xc = UsdGeom.XformCache()
    rel = xc.GetLocalToWorldTransform(stage.GetPrimAtPath(CAMERA)) * \
        xc.GetLocalToWorldTransform(stage.GetPrimAtPath(ROBOT)).GetInverse()
    t = rel.ExtractTranslation()
    fx = (cw / 2) / math.tan(math.radians(args.hfov_deg) / 2)
    cam_info = {"height": ch, "width": cw, "fx": fx, "fy": fx, "cx": cw / 2, "cy": ch / 2,
                "hfov_deg": args.hfov_deg, "mount_xyz_base_link": [round(t[0], 4), round(t[1], 4), round(t[2], 4)],
                "optical_axes": "x right, y down, z forward (depth = distance to image plane)",
                "dome_intensity": args.dome_intensity}

contact_bodies: list[str] = []
if args.contacts and io:
    # Contact report (user decision 2026-12-14 round 4, item 7), applied before play so PhysX registers it. Every rigid
    # body of carter1 except the wheels/casters (they touch the floor all the time) gets PhysxContactReportAPI
    # (threshold 0). Checked after the round 6 restart: census line and one deliberate contact.
    from pxr import PhysxSchema, Usd, UsdPhysics
    for _p in Usd.PrimRange(stage.GetPrimAtPath(ROBOT)):
        if _p.HasAPI(UsdPhysics.RigidBodyAPI) and not any(k in _p.GetName().lower() for k in ("wheel", "caster")):
            PhysxSchema.PhysxContactReportAPI.Apply(_p).CreateThresholdAttr().Set(0.0)
            contact_bodies.append(str(_p.GetPath()))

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
    if args.camera:
        import numpy as np
        from isaacsim.sensors.experimental.rtx import CameraSensor
        cam_sensor = CameraSensor(CAMERA, resolution=(ch, cw), annotators=["rgb", "distance_to_image_plane"])
        (io / "frames").mkdir(exist_ok=True)
        for old in (io / "frames").glob("*"):
            old.unlink()
        write_json(io / "camera.json", cam_info)
        for _ in range(10):
            app.update()
last_frame_t = -1e9


def write_frame() -> None:
    """RGB + depth for the perception worker; keeps at most 3 unconsumed frames (drops the oldest)."""
    global last_frame_t
    t = timeline.get_current_time()
    if t - last_frame_t < args.frame_period:
        return
    last_frame_t = t
    rgb, _ = cam_sensor.get_data("rgb")
    depth, _ = cam_sensor.get_data("distance_to_image_plane")
    rgb = np.ascontiguousarray(rgb.numpy()[..., :3])
    depth = np.ascontiguousarray(depth.numpy()).reshape(rgb.shape[:2]).astype(np.float16)
    fdir = io / "frames"
    tmp = fdir / f"{t:012.3f}.tmp.npz"
    np.savez(tmp, rgb=rgb, depth=depth, sim_time=np.float64(t))
    os.replace(tmp, fdir / f"{t:012.3f}.npz")
    pending = sorted(fdir.glob("*[0-9].npz"))
    for old in pending[:-3]:
        old.unlink(missing_ok=True)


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


contact_sub = None
if args.contacts and io:
    # found/lost events appended to contacts.jsonl with the summed impulse; census: which objects.json prims have a
    # collider at or below them (experiments/nav2_agent/contacts.py).
    from omni.physx import get_physx_simulation_interface
    from omni.physx.bindings._physx import ContactEventType
    from pxr import PhysicsSchemaTools, Usd, UsdPhysics
    contact_file = io / "contacts.jsonl"
    contact_file.unlink(missing_ok=True)

    # Round 10 (user decision 2026-12-15, logging only, environment stays v1.5): CONTACT_PERSIST events carry the
    # impulse that FOUND does not (every FOUND of rounds 6/7 had impulse 0). Per contact pair (body, other) the
    # largest per-step impulse (sum over points) and the smallest separation over FOUND..LOST are kept and written as
    # one {"type": "pair"} line when the pair is lost. found/lost lines are unchanged.
    contact_pairs: dict = {}

    def _on_contacts(headers, data):
        lines = []
        t = round(timeline.get_current_time(), 3)
        for h in headers:
            a0, a1 = str(PhysicsSchemaTools.intToSdfPath(h.actor0)), str(PhysicsSchemaTools.intToSdfPath(h.actor1))
            body, other = (a0, a1) if a0.startswith(ROBOT) else (a1, a0)
            pts = [data[i] for i in range(h.contact_data_offset, h.contact_data_offset + h.num_contact_data)]
            imp = sum(math.sqrt(d.impulse[0] ** 2 + d.impulse[1] ** 2 + d.impulse[2] ** 2) for d in pts)
            sep = min((d.separation for d in pts), default=None)
            key = (body, other)
            if h.type == ContactEventType.CONTACT_FOUND:
                contact_pairs[key] = {"t_found": t, "max_impulse": imp, "min_separation": sep, "persist_steps": 0}
            elif h.type == ContactEventType.CONTACT_PERSIST:
                pr = contact_pairs.setdefault(key, {"t_found": None, "max_impulse": 0.0, "min_separation": None,
                                                    "persist_steps": 0})
                pr["persist_steps"] += 1
                pr["max_impulse"] = max(pr["max_impulse"], imp)
                if sep is not None:
                    pr["min_separation"] = sep if pr["min_separation"] is None else min(pr["min_separation"], sep)
                continue
            if h.type not in (ContactEventType.CONTACT_FOUND, ContactEventType.CONTACT_LOST):
                continue
            lines.append(json.dumps({"sim_t": t,
                                     "type": "found" if h.type == ContactEventType.CONTACT_FOUND else "lost",
                                     "body": body, "other": other, "impulse": round(imp, 5), "points": len(pts),
                                     "min_separation": round(min((d.separation for d in pts), default=0.0), 4)}))
            if h.type == ContactEventType.CONTACT_LOST and key in contact_pairs:
                pr = contact_pairs.pop(key)
                lines.append(json.dumps({"sim_t": t, "type": "pair", "body": body, "other": other,
                                         "t_found": pr["t_found"], "t_lost": t, "max_impulse": round(pr["max_impulse"], 6),
                                         "min_separation": None if pr["min_separation"] is None
                                         else round(pr["min_separation"], 4),
                                         "persist_steps": pr["persist_steps"]}))
        if lines:
            with contact_file.open("a") as f:
                f.write("\n".join(lines) + "\n")

    contact_sub = get_physx_simulation_interface().subscribe_contact_report_events(_on_contacts)
    # The office props are instanceable references whose collider (PhysicsCollisionAPI on the prop's mesh) lives in
    # the instance prototype: a plain Usd.PrimRange does not enter it and gave 0/1097 (round 5). Traverse instance
    # proxies (round 6, item 1). A collider whose physics:collisionEnabled is false does not count.
    census = {"robot_bodies_reporting": contact_bodies, "traversal": "instance_proxies", "objects": {}}

    def _has_collider(prim) -> bool:
        for q in Usd.PrimRange(prim, Usd.TraverseInstanceProxies()):
            if q.HasAPI(UsdPhysics.CollisionAPI):
                en = UsdPhysics.CollisionAPI(q).GetCollisionEnabledAttr().Get()
                if en is None or en:
                    return True
        return False

    if (io / "objects.json").exists():
        for o in json.loads((io / "objects.json").read_text())["objects"]:
            prim = stage.GetPrimAtPath(o["prim"])
            census["objects"][o["id"]] = bool(prim.IsValid()) and _has_collider(prim)
    write_json(io / "contacts_census.json", census)
    print(f"[navagent_sim] contact report on {len(contact_bodies)} bodies; objects with collider "
          f"{sum(census['objects'].values())}/{len(census['objects'])}", flush=True)

frames, last = 0, time.time()
n = 0
while not stop and app.is_running():
    app.update()
    frames += 1
    n += 1
    if io and n % 3 == 0:
        serve_io(n)
    if cam_sensor is not None:
        write_frame()
    if time.time() - last >= 10:
        print(f"[navagent_sim] sim_time={timeline.get_current_time():.1f}s fps={frames / (time.time() - last):.1f}",
              flush=True)
        frames, last = 0, time.time()
timeline.stop()
app.close()
