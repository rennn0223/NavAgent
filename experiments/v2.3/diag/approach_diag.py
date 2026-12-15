"""Round 8 read-only diagnosis (user approval 2026-12-15): approach-pose candidates on a RECONSTRUCTED global costmap.
事後分析. No live system is queried; inputs are the map, the keepout mask, objects.json (truth, evaluation only) and
the static-replay 360 deg clouds recorded in round 5 (scratch directory, not in the repo).

Reconstruction (inference: approximates, does not reproduce, Nav2's global costmap at decision time):
  lethal = static map occupied + keepout [+ scan marks: points of one recorded 360 deg cloud in the scan height band,
  projected with the true pose, within the global obstacle range 10 m];
  inflation as nav2_costmap_2d InflationLayer: inscribed radius of the padded footprint (global padding 0.25 ->
  0.39 m), radius 1.0 m, cost_scaling_factor 0.3; costs converted to the OccupancyGrid scale as the costmap publisher
  does (254 -> 100, 253 -> 99, 1..252 -> 1..98).
Candidate rule: navagent.goals.GoalValidator.approach, replicated here only to list every candidate (ring, path, cost).

    NAVAGENT_SCRATCH=... /usr/bin/python3 approach_diag.py --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
from navagent import goals as G  # noqa: E402
from navagent.goals import GoalValidator  # noqa: E402
from navagent.memory import MemoryObject  # noqa: E402
from navagent.occupancy import Grid  # noqa: E402

MAP = ROOT / "navagent/config/maps/office_v1.3.yaml"
KEEPOUT = ROOT / "navagent/config/maps/keepout_v1.1.yaml"
INSCRIBED, INFL_R, K = 0.39, 1.0, 0.3
LIDAR_BACK = 0.232            # m, front_3d_lidar behind base_link (as in static_replay/match.py)
BAND = (-0.4, 1.5)            # lidar-frame z band used by pointcloud_to_laserscan (static_replay/match.py)


def occ_to_grid(lethal: np.ndarray, ref: Grid) -> Grid:
    from scipy.ndimage import distance_transform_edt
    d = distance_transform_edt(~lethal) * ref.res
    cost = np.zeros(lethal.shape, dtype=np.int32)
    cost[d <= INSCRIBED] = 253
    m = (d > INSCRIBED) & (d <= INFL_R)
    cost[m] = np.floor(252 * np.exp(-K * (d[m] - INSCRIBED))).astype(np.int32)
    cost[lethal] = 254
    occ = np.where(cost == 254, 100, np.where(cost == 253, 99, np.where(cost == 0, 0, 1 + (97 * (cost - 1)) // 251)))
    return Grid(ref.w, ref.h, ref.res, (ref.ox, ref.oy), occ.flatten().tolist())


def lethal_base(grid: Grid) -> np.ndarray:
    a = np.array(grid.data, dtype=np.int32).reshape(grid.h, grid.w)
    return a >= 65


def scan_marks(cloud_npz: Path, gt: dict, ref: Grid, rmax: float = 10.0) -> np.ndarray:
    z = np.load(cloud_npz)
    m = np.zeros((ref.h, ref.w), dtype=bool)
    th = gt["yaw"]
    lx, ly = gt["x"] - LIDAR_BACK * math.cos(th), gt["y"] - LIDAR_BACK * math.sin(th)
    for k in z.files:
        p = z[k]
        r = np.hypot(p[:, 0], p[:, 1])
        s = (p[:, 2] >= BAND[0]) & (p[:, 2] <= BAND[1]) & (r > 0.3) & (r <= rmax)
        wx = lx + p[s, 0] * math.cos(th) - p[s, 1] * math.sin(th)
        wy = ly + p[s, 0] * math.sin(th) + p[s, 1] * math.cos(th)
        i = ((wx - ref.ox) / ref.res).astype(int)
        j = ((wy - ref.oy) / ref.res).astype(int)
        ok = (i >= 0) & (i < ref.w) & (j >= 0) & (j < ref.h)
        m[j[ok], i[ok]] = True
    return m


def candidates(v: GoalValidator, cm: Grid, obj: MemoryObject, robot_xy, exclude=()) -> list[dict]:
    """Mirror of GoalValidator.approach (navagent/goals.py) returning every candidate, best first; 'rejected'
    entries carry the reason (cost) for cells in the standoff ring that pass the static checks."""
    g = v.grid
    lo, hi = G.STANDOFF
    xmin, ymin, xmax, ymax = obj.box
    cx, cy = obj.center
    c0 = g.cell(xmin - hi, ymin - hi) or (0, 0)
    c1 = g.cell(xmax + hi, ymax + hi) or (g.w - 1, g.h - 1)
    cands, rej = [], []
    for r in range(max(0, c0[1]), min(g.h, c1[1] + 1)):
        for c in range(max(0, c0[0]), min(g.w, c1[0] + 1)):
            x, y = g.center(c, r)
            d = obj.dist(x, y)
            if not (lo <= d <= hi) or math.hypot(x - cx, y - cy) > G.SEARCH_M:
                continue
            if any(math.hypot(x - e[0], y - e[1]) < 0.5 for e in exclude):
                continue
            px, py = min(max(x, xmin), xmax), min(max(y, ymin), ymax)
            yaw = math.atan2(py - y, px - x)
            if not v.pose_ok(x, y, yaw):
                continue
            bx, by = x - G.BODY_OFFSET * math.cos(yaw), y - G.BODY_OFFSET * math.sin(yaw)
            cost = max(G.cost_at(cm, x, y), G.cost_at(cm, bx, by))
            row = {"x": round(x, 3), "y": round(y, 3), "yaw": round(yaw, 4), "ring": round(d, 1), "dist_box": round(d, 3),
                   "cost": cost}
            (cands if 0 <= cost <= G.MAX_COST else rej).append(row)
    paths = G.path_lengths(cm, robot_xy, [(c["x"], c["y"]) for c in cands])
    for c, ln in zip(cands, paths):
        c["path_m"] = None if ln is None else round(ln, 2)
    ok = sorted((c for c in cands if c["path_m"] is not None), key=lambda c: (c["ring"], c["path_m"], c["cost"]))
    return {"chosen": ok[0] if ok else None, "n_cost_ok": len(cands), "n_reachable": len(ok),
            "n_rejected_cost": len(rej), "best": ok[:8], "rejected_cost_examples": sorted(rej, key=lambda c: c["ring"])[:8]}


def around(cm: Grid, x: float, y: float, r: float = 0.6) -> dict:
    n100 = n99 = 0
    k = int(r / cm.res) + 1
    c0 = cm.cell(x, y)
    for dc in range(-k, k + 1):
        for dr in range(-k, k + 1):
            if math.hypot(dc * cm.res, dr * cm.res) > r:
                continue
            v = cm.value(c0[0] + dc, c0[1] + dr)
            n100 += v == 100
            n99 += v == 99
    return {"lethal": n100, "inscribed": n99}


def feasible(v: GoalValidator, cm: Grid, obj: MemoryObject, robot_xy, max_d: float = 1.0) -> dict:
    """Any cell within max_d of the box with cost < 99 (base_link and body centre, facing the box) and a path."""
    g = v.grid
    xmin, ymin, xmax, ymax = obj.box
    c0, c1 = g.cell(xmin - max_d, ymin - max_d), g.cell(xmax + max_d, ymax + max_d)
    pts = []
    for r in range(c0[1], c1[1] + 1):
        for c in range(c0[0], c1[0] + 1):
            x, y = g.center(c, r)
            d = obj.dist(x, y)
            if d > max_d or d <= 0:
                continue
            px, py = min(max(x, xmin), xmax), min(max(y, ymin), ymax)
            yaw = math.atan2(py - y, px - x)
            bx, by = x - G.BODY_OFFSET * math.cos(yaw), y - G.BODY_OFFSET * math.sin(yaw)
            cost = max(G.cost_at(cm, x, y), G.cost_at(cm, bx, by))
            if 0 <= cost < 99:
                pts.append((d, x, y, cost, v.pose_ok(x, y, yaw)))
    paths = G.path_lengths(cm, robot_xy, [(p[1], p[2]) for p in pts])
    ok = sorted((p[0], p[1], p[2], p[3], p[4], ln) for p, ln in zip(pts, paths) if ln is not None)
    return {"n": len(ok), "nearest": [{"dist_box": round(p[0], 3), "x": round(p[1], 2), "y": round(p[2], 2), "cost": p[3],
                                       "static_pose_ok": p[4], "path_m": round(p[5], 2)} for p in ok[:5]]}


def proposal(v: GoalValidator, cm: Grid, obj: MemoryObject, robot_xy, max_cost: int, max_d: float = 0.5) -> dict | None:
    """PROPOSAL ONLY (round 8 item 3, not in the agent): like approach(), but candidates need cost <= max_cost at
    base_link and body centre and a costmap path; the standoff ring may extend to max_d (0.5 = the 2026-12-12 rule)."""
    g = v.grid
    xmin, ymin, xmax, ymax = obj.box
    c0, c1 = g.cell(xmin - max_d, ymin - max_d), g.cell(xmax + max_d, ymax + max_d)
    pts = []
    for r in range(c0[1], c1[1] + 1):
        for c in range(c0[0], c1[0] + 1):
            x, y = g.center(c, r)
            d = obj.dist(x, y)
            if not (G.STANDOFF[0] <= d <= max_d):
                continue
            px, py = min(max(x, xmin), xmax), min(max(y, ymin), ymax)
            yaw = math.atan2(py - y, px - x)
            if not v.pose_ok(x, y, yaw):
                continue
            bx, by = x - G.BODY_OFFSET * math.cos(yaw), y - G.BODY_OFFSET * math.sin(yaw)
            cost = max(G.cost_at(cm, x, y), G.cost_at(cm, bx, by))
            if 0 <= cost <= max_cost:
                pts.append((round(d, 1), x, y, cost, d))
    paths = G.path_lengths(cm, robot_xy, [(p[1], p[2]) for p in pts])
    ok = sorted((p[0], ln, p[3], p[1], p[2], p[4]) for p, ln in zip(pts, paths) if ln is not None)
    if not ok:
        return None
    ring, ln, cost, x, y, d = ok[0]
    return {"x": round(x, 2), "y": round(y, 2), "dist_box": round(d, 3), "cost": cost, "path_m": round(ln, 2),
            "within_success_radius_1m": d <= 1.0}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    scratch = Path(os.environ["NAVAGENT_SCRATCH"])
    objs = {o["id"]: o for o in json.loads((scratch / "io/objects.json").read_text())["objects"]}
    static = Grid.from_map_yaml(MAP)
    grid = static.with_keepout(Grid.from_map_yaml(KEEPOUT))
    base = lethal_base(grid)
    poses = json.loads((ROOT / "experiments/v2.3/diag/static_replay/poses.json").read_text())
    gt1 = next(p for p in poses["sofa-from-c2"]["poses"] if p["name"] == "sofa-from-c2_1")["gt"]
    marks = scan_marks(scratch / "replay/sofa-from-c2_1.npz", gt1, static)
    maps = {"A_static_keepout": occ_to_grid(base, static),
            "B_plus_360_scan_near_c2": occ_to_grid(base | marks, static)}
    v = GoalValidator(grid)
    mo = lambda i: MemoryObject(i, objs[i]["label"], tuple(objs[i]["box"]), "truth")
    out = {"label": "事後分析; reconstructed global costmap (inference)", "scan_cloud": "sofa-from-c2_1",
           "scan_cloud_pose": gt1, "scan_marked_cells": int(marks.sum()), "reception": {}, "n2": {}}
    c2 = (2.5, 0.0)
    for name, cm in maps.items():
        r = candidates(v, cm, mo("SM_ReceptionInscription2"), c2)
        for p in ((-1.45, -0.8), (-2.4, 0.8)):
            r[f"cost_at_{p}"] = {"base": G.cost_at(cm, *p), "around_0.6m": around(cm, *p)}
        out["reception"][name] = r
    c3 = (-2.0, 5.0)
    cmA = maps["A_static_keepout"]
    for oid in ("SM_Plant10", "SM_Plant14"):
        r = candidates(v, cmA, mo(oid), c3)
        ch = r["chosen"]
        r["around_chosen_0.6m"] = around(cmA, ch["x"], ch["y"]) if ch else None
        r["feasible_within_1m"] = feasible(v, cmA, mo(oid), c3)
        out["n2"][oid] = r
    rows = json.loads((ROOT / "experiments/v2.3/env_v1.5/results/approach_drive.json").read_text())["rows"]
    out["proposal_cost_threshold"] = []
    for r in rows:   # round 8 item 3: proposal only; reception uses the map with the c2 scan (B), the rest map A
        cm = maps["B_plus_360_scan_near_c2"] if r["task"] == "reception-from-c2" else cmA
        rec = {"task": r["task"], "object": r["object"], "live": r["approach"], "live_cost": r["approach_global_cost"],
               "result": r["result"], "recoveries": r["max_recoveries"]}
        for t in (90, 80):
            for md in (0.5, 1.0):
                rec[f"T{t}_d{md}"] = proposal(v, cm, mo(r["object"]), (r["start"]["x"], r["start"]["y"]), t, md)
        out["proposal_cost_threshold"].append(rec)
    a.out.write_text(json.dumps(out, indent=1, default=str) + "\n")
    print(json.dumps({k: (v if k not in ("reception", "n2", "proposal_cost_threshold") else None) for k, v in out.items()}, default=str))
    for name, r in out["reception"].items():
        print(name, "chosen", r["chosen"], "| cost-ok", r["n_cost_ok"], "reachable", r["n_reachable"], "rejected", r["n_rejected_cost"])
        print("   best:", [(c["x"], c["y"], c["ring"], c["path_m"], c["cost"]) for c in r["best"][:6]])
        print("   costs:", {k: v for k, v in r.items() if k.startswith("cost_at")})
    for oid, r in out["n2"].items():
        print(oid, "chosen", r["chosen"], "around", r["around_chosen_0.6m"], "| feasible", r["feasible_within_1m"]["n"],
              r["feasible_within_1m"]["nearest"][:2])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

