"""Round 6 post-restart checks c and d (user decision 2026-12-14 round 6). Not part of any experiment; truth is used
for evaluation only. Run with /usr/bin/python3 after sourcing /opt/ros/jazzy/setup.bash.

c  contact: teleport carter1 so the footprint front edge is 0.40 m from wall SM_Wall_6m44, then drive straight at
   0.1 m/s on /carter1/cmd_vel (bypassing the smoother and collision_monitor, which would stop it) until the simulator
   logs a contact "found" event or 12 s (wall clock) pass; then zero velocity. Reports the event, the reporting body,
   and the footprint clearance (experiments/v2.3/diag/clearance.py, truth pose) at the event.
d  rear marking: teleport carter1 1.30 m (base_link) from the box of plant SM_Plant12, backing onto it (yaw 0), set
   the AMCL initial pose to truth, clear the costmaps, wait, and count lethal local-costmap cells inside the plant box
   (+0.10 m) that are not within 0.10 m of an occupied static-map cell; then the same position facing it (yaw 180).
   Local-costmap cells are taken to the robot frame with odom->base_link, the plant box with the true pose.

    python3 post_restart_checks.py --io <IO> {c,d} --out <json>
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag")]

WALL, WALL_POSE = "SM_Wall_6m44", (-11.35, -24.0, 180.0)
PLANT, PLANT_POS = "SM_Plant12", (-3.854, 10.98)
DRIVE_V, DRIVE_S = 0.1, 12.0
MARGIN = 0.10


def check_c(nav, sim, objs, io: Path) -> dict:
    from geometry_msgs.msg import Twist
    from clearance import clearance
    pub = nav.node.create_publisher(Twist, f"/{nav.ns}/cmd_vel", 10)
    sim.reset(*WALL_POSE)
    time.sleep(2.0)
    cf = io / "contacts.jsonl"
    n0 = len(cf.read_text().splitlines()) if cf.exists() else 0
    wall = next(o for o in objs if o["id"] == WALL)
    floor_objs = [o for o in objs if o["z"][0] < 0.8 and o["z"][1] > 0.05 and o["label"] not in ("floor", "ceiling")]
    poses, ev, t0 = [], None, time.monotonic()
    tw = Twist()
    tw.linear.x = DRIVE_V
    while time.monotonic() - t0 < DRIVE_S:
        pub.publish(tw)
        g = sim.gt()
        if g:
            poses.append(g)
        lines = cf.read_text().splitlines()[n0:] if cf.exists() else []
        found = [json.loads(s) for s in lines if '"found"' in s]
        if found:
            ev = found
            break
        time.sleep(0.1)
    for _ in range(10):
        pub.publish(Twist())
        time.sleep(0.1)
    time.sleep(1.0)
    lines = cf.read_text().splitlines()[n0:] if cf.exists() else []
    events = [json.loads(s) for s in lines]
    out = {"wall": WALL, "start_pose": WALL_POSE, "drive_mps": DRIVE_V, "events": events[:20], "n_events": len(events)}
    if ev:
        e = ev[0]
        g = min(poses, key=lambda p: abs(p["sim_time"] - e["sim_t"]))
        out["at_event"] = {"gt": g, "dt_gt_event_s": round(g["sim_time"] - e["sim_t"], 3),
                           "body": e["body"], "other": e["other"],
                           "footprint_clearance_to_wall_m": round(clearance(g["x"], g["y"], g["yaw"], wall["box"]), 3),
                           "min_footprint_clearance_m": round(min(clearance(g["x"], g["y"], g["yaw"], o["box"])
                                                                  for o in floor_objs), 3)}
    g = sim.gt()
    out["end_gt"] = g
    out["end_clearance_to_wall_m"] = round(clearance(g["x"], g["y"], g["yaw"], wall["box"]), 3)
    return out


def _local_cells(nav):
    """Lethal local-costmap cells in base_link (x forward), from the latest message and odom->base_link."""
    from rclpy.time import Time
    m = nav._local_msg
    t = nav.tf.lookup_transform("odom", "base_link", Time())
    q, tr = t.transform.rotation, t.transform.translation
    th = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
    i = m.info
    cells = []
    for k, v in enumerate(m.data):
        if v < 99:
            continue
        wx = i.origin.position.x + (k % i.width + 0.5) * i.resolution - tr.x
        wy = i.origin.position.y + (k // i.width + 0.5) * i.resolution - tr.y
        cells.append((wx * math.cos(th) + wy * math.sin(th), -wx * math.sin(th) + wy * math.cos(th)))
    return cells, m.header.stamp.sec + m.header.stamp.nanosec * 1e-9


def _robot_tf(nav):
    from rclpy.time import Time
    t = nav.tf.lookup_transform("odom", "base_link", Time())
    q, tr = t.transform.rotation, t.transform.translation
    return tr.x, tr.y, math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def _voxel_cols(nav, vg):
    """Voxel-layer (front_3d_lidar_layer, /carter1/scan only) columns with a marked voxel, in base_link.
    nav2 voxel grid: per column uint32, marked bits in the high 16, unknown bits in the low 16 (observed: 0x0400FFFF
    = marked at z index 10 over an otherwise unknown column; 0xFBFF = z index 10 known free)."""
    ox, oy, th = _robot_tf(nav)
    out = []
    for k, v in enumerate(vg.data):
        if v >> 16:
            wx = vg.origin.x + (k % vg.size_x + 0.5) * vg.resolutions.x - ox
            wy = vg.origin.y + (k // vg.size_x + 0.5) * vg.resolutions.y - oy
            out.append((wx * math.cos(th) + wy * math.sin(th), -wx * math.sin(th) + wy * math.cos(th)))
    return out


def check_d(nav, sim, objs) -> dict:
    from nav2_msgs.msg import VoxelGrid
    vgm = {}
    nav.node.create_subscription(VoxelGrid, f"/{nav.ns}/local_costmap/voxel_grid", lambda m: vgm.__setitem__("m", m), 1)
    plant = next(o for o in objs if o["id"] == PLANT)
    b = plant["box"]
    grid = nav.grid
    occ = []
    for k, v in enumerate(grid.data):
        if v < 65:
            continue
        x, y = grid.ox + (k % grid.w + 0.5) * grid.res, grid.oy + (k // grid.w + 0.5) * grid.res
        if b[0] - 1 < x < b[2] + 1 and b[1] - 1 < y < b[3] + 1:
            occ.append((x, y))
    res = {"plant": PLANT, "box": b, "z": plant["z"], "robot_xy": PLANT_POS, "static_map_cells_in_box": sum(
        1 for x, y in occ if b[0] <= x <= b[2] and b[1] <= y <= b[3]), "poses": []}
    for yaw_deg, name in ((0.0, "backing"), (180.0, "facing")):
        sim.reset(PLANT_POS[0], PLANT_POS[1], yaw_deg)
        time.sleep(1.0)
        g = sim.gt()
        nav.set_initial_pose(g["x"], g["y"], g["yaw"])
        time.sleep(3.0)
        nav.clear_costmaps()
        time.sleep(6.0)
        g = sim.gt()
        c, s = math.cos(g["yaw"]), math.sin(g["yaw"])

        def to_world(px, py):
            return g["x"] + px * c - py * s, g["y"] + px * s + py * c
        cells, stamp = _local_cells(nav)
        inbox, scan_only = 0, 0
        for px, py in cells:
            wx, wy = to_world(px, py)
            if b[0] - MARGIN <= wx <= b[2] + MARGIN and b[1] - MARGIN <= wy <= b[3] + MARGIN:
                inbox += 1
                if all(math.hypot(wx - ox, wy - oy) > MARGIN for ox, oy in occ):
                    scan_only += 1
        inside = lambda wx, wy: b[0] - MARGIN <= wx <= b[2] + MARGIN and b[1] - MARGIN <= wy <= b[3] + MARGIN
        vox = [to_world(px, py) for px, py in _voxel_cols(nav, vgm["m"])] if "m" in vgm else []
        vox_in = sum(1 for wx, wy in vox if inside(wx, wy))
        vox_in_ns = sum(1 for wx, wy in vox if inside(wx, wy) and all(math.hypot(wx - ox, wy - oy) > MARGIN for ox, oy in occ))
        sc = nav.scan   # (stamp, ranges, angle_min, inc, rmin, rmax); scan frame assumed ~ base_link heading
        hits = []
        if sc:
            for k, r in enumerate(sc[1]):
                if math.isfinite(r) and sc[4] <= r <= sc[5]:
                    an = sc[2] + k * sc[3]
                    if inside(*to_world(r * math.cos(an), r * math.sin(an))):
                        hits.append(an)
        side = "rear" if name == "backing" else "front"
        res["poses"].append({"name": name, "yaw_deg": yaw_deg, "gt": g, "plant_side": side,
                             "lethal_cells_in_box": inbox,
                             "lethal_cells_in_box_not_static": scan_only, "costmap_stamp": stamp,
                             "voxel_marked_cols_in_box": vox_in, "voxel_marked_cols_in_box_not_static": vox_in_ns,
                             "voxel_marked_cols_total": len(vox), "voxel_msg": "m" in vgm,
                             "scan_beams_ending_in_box": len(hits),
                             "scan_beam_angles_deg": [round(math.degrees(min(hits)), 1), round(math.degrees(max(hits)), 1)] if hits else None})
    return res


# Round 7 checks e / f: costmap patches around objects, world frame (truth pose), local and global costmap values.
SNAP_TARGETS = {   # object id -> robot pose (x, y, yaw_deg): 1.0 m (base_link) from the box, facing it
    "SM_Sofa6_328": (-2.5, -7.63, 270.0), "SM_Sofa4_326": (2.67, -9.54, 0.0), "SM_Wall_2m5_347": (2.51, -10.69, 270.0),
    "SM_Plant12": (-3.854, 10.98, 0.0)}   # plant (e): backing onto it, as in check d
PATCH_M = 1.0


def _patch(msg, tf_xyth, gt, box):
    """{(i, j): value} on a 0.05 m world grid over box +- PATCH_M. tf_xyth: costmap frame -> base_link pose (None =
    the costmap is in the map frame and taken as world)."""
    i = msg.info
    out = {}
    if tf_xyth is not None:
        ox, oy, th = tf_xyth
        c, s = math.cos(gt["yaw"]), math.sin(gt["yaw"])
    for k, v in enumerate(msg.data):
        cx = i.origin.position.x + (k % i.width + 0.5) * i.resolution
        cy = i.origin.position.y + (k // i.width + 0.5) * i.resolution
        if tf_xyth is not None:
            dx, dy = cx - ox, cy - oy
            px, py = dx * math.cos(th) + dy * math.sin(th), -dx * math.sin(th) + dy * math.cos(th)
            cx, cy = gt["x"] + px * c - py * s, gt["y"] + px * s + py * c
        if box[0] - PATCH_M <= cx <= box[2] + PATCH_M and box[1] - PATCH_M <= cy <= box[3] + PATCH_M:
            out[f"{round(cx / 0.05)},{round(cy / 0.05)}"] = int(v)
    return out


def snap(nav, sim, objs) -> dict:
    res = {}
    for oid, (x, y, yd) in SNAP_TARGETS.items():
        box = next(o for o in objs if o["id"] == oid)["box"]
        sim.reset(x, y, yd)
        time.sleep(1.0)
        g = sim.gt()
        nav.set_initial_pose(g["x"], g["y"], g["yaw"])
        time.sleep(3.0)
        nav.clear_costmaps()
        time.sleep(6.0)
        g = sim.gt()
        res[oid] = {"box": box, "pose": [x, y, yd], "gt": g, "amcl": nav._try_pose(),
                    "local": _patch(nav._local_msg, _robot_tf(nav), g, box),
                    "global": _patch(nav._costmap_msg, None, g, box)}
    return res


def summarize_patch(p: dict) -> dict:
    """OccupancyGrid values: 100 lethal, 99 inscribed, 1..98 inflated, 0 free, -1 unknown."""
    v = list(p.values())
    return {"cells": len(v), "lethal": sum(x == 100 for x in v), "inscribed": sum(x == 99 for x in v),
            "inflated": sum(1 <= x <= 98 for x in v), "free": sum(x == 0 for x in v)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io", type=Path, required=True)
    ap.add_argument("check", choices=("c", "d", "snap"))
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    from navagent.ros_backend import RosNav
    from run_m1 import SimIO
    nav, sim = RosNav(), SimIO(a.io)
    nav.wait_ready(60)
    objs = json.loads((a.io / "objects.json").read_text())["objects"]
    out = {"c": lambda: check_c(nav, sim, objs, a.io), "d": lambda: check_d(nav, sim, objs),
           "snap": lambda: snap(nav, sim, objs)}[a.check]()
    a.out.write_text(json.dumps(out, indent=1, default=str) + "\n")
    if a.check == "snap":
        print(json.dumps({k: {m: summarize_patch(v[m]) for m in ("local", "global")} for k, v in out.items()}, indent=1))
    else:
        print(json.dumps(out, indent=1, default=str)[:3000])
    import os
    sys.stdout.flush()
    os._exit(0)   # skip rclpy executor teardown (it aborted with a core dump after checks c / d)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
