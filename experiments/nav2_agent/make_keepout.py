"""Build the Nav2 keepout mask for environment v1.1 (decided by the user, 2026-12-12).

1. The elevator-hall emergency-exit door opening at x = -6.0, y -12..-9 (BP_PanicDoor5): sealed whole,
   the door is treated as closed (run m3_20261212T111431Z_992ebc pinned the robot there twice).
2. Every rope barrier (in the lobby, user decision; the one pair outside it added by the same rule): its box,
   plus every gap between it and any other obstacle (map obstacles or another barrier) narrower than robot
   width + 2 x margin (0.70 m), so the robot cannot squeeze beside a post (pinned at (-5.4, 4.3) in two runs).
3. From the whole-map audit (map_audit.py; user delegated the choice, 2026-12-12): the two other elevator-hall
   emergency-exit doors of the same type (x = -15 and x = -18, y -12..-9), and a closed door at the end of a
   corridor around (-10.0, 55.6) that the map shows as free.

Truth boxes are used to draw the mask once, offline; the mask is part of the environment (like the
map), shared by every Nav2 condition. Writes <out>/keepout_v1.1.png/.yaml with the map's size and
origin, and <out>/keepout_v1.1.json with what was drawn.

    /usr/bin/python3 experiments/nav2_agent/make_keepout.py --objects runs/<tour>/objects.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.occupancy import Grid  # noqa: E402

MAP = Path.home() / "IsaacSim-ros_workspaces/jazzy_ws/src/navigation/carter_navigation/maps/carter_office_navigation.yaml"
LOBBY = (-16.0, -13.0, 6.0, 13.0)   # kept for the record; all barriers are used (item 2)
DOORS = [("BP_PanicDoor5 opening (pinned the robot)", (-6.25, -12.0, -5.85, -9.0)),
         ("emergency-exit door opening x=-15 (same type)", (-15.2, -12.0, -14.8, -9.0)),
         ("emergency-exit door opening x=-18 (same type)", (-18.2, -12.0, -17.8, -9.0)),
         ("closed corridor-end door (audit region 28)", (-10.65, 54.4, -9.4, 56.8))]
GAP_M = 0.50 + 2 * 0.10      # robot width + 2 x margin
NEAR_M = 0.45                # filled cells must be this close to a barrier box
VERSION = "1.1"


def box_mask(grid: Grid, boxes, pad: float = 0.0) -> np.ndarray:
    m = np.zeros((grid.h, grid.w), bool)
    for x0, y0, x1, y1 in boxes:
        a = grid.cell(x0 - pad, y0 - pad)
        b = grid.cell(x1 + pad, y1 + pad)
        if a is None or b is None:
            continue
        m[a[1]:b[1] + 1, a[0]:b[0] + 1] = True
    return m


def disk(radius_cells: int) -> np.ndarray:
    k = radius_cells
    yy, xx = np.mgrid[-k:k + 1, -k:k + 1]
    return xx * xx + yy * yy <= k * k


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--objects", type=Path, required=True)
    ap.add_argument("--map", type=Path, default=MAP)
    ap.add_argument("--out", type=Path, default=ROOT / "navagent" / "config" / "maps")
    args = ap.parse_args(argv)
    grid = Grid.from_map_yaml(str(args.map))
    data = np.array(grid.data, dtype=np.int16).reshape(grid.h, grid.w)
    occ = ~((data >= 0) & (data < 50))
    objs = json.loads(args.objects.read_text())["objects"]
    barriers = [o for o in objs if o["label"] == "barrier"]
    bmask = box_mask(grid, [o["box"] for o in barriers], pad=0.05)
    # gaps: morphological closing of (map obstacles + barriers) with a disk of diameter GAP_M fills every
    # gap narrower than GAP_M; keep only the filled cells next to a barrier
    solid = occ | bmask
    r = int(round(GAP_M / 2 / grid.res))
    closed = ndimage.binary_closing(solid, structure=disk(r), border_value=1)
    near = ndimage.binary_dilation(bmask, structure=disk(int(round(NEAR_M / grid.res))))
    gaps = closed & ~solid & near
    dmask = box_mask(grid, [b for _, b in DOORS])
    keep = bmask | gaps | dmask
    args.out.mkdir(parents=True, exist_ok=True)
    name = f"keepout_v{VERSION}"
    from PIL import Image
    img = np.where(keep, 0, 254).astype(np.uint8)[::-1]  # image row 0 = top; black = keepout
    Image.fromarray(img).save(args.out / f"{name}.png")  # PNG: navagent.occupancy reads it without numpy
    (args.out / f"{name}.yaml").write_text(
        f"image: {name}.png\nmode: trinary\nresolution: {grid.res}\norigin: [{grid.ox}, {grid.oy}, 0.0]\n"
        "negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n")
    lab, n = ndimage.label(gaps, structure=np.ones((3, 3)))
    gap_list = []
    for k in range(1, n + 1):
        rr, cc = np.nonzero(lab == k)
        cx, cy = grid.center(int(cc.mean()), int(rr.mean()))
        gap_list.append({"center": [round(cx, 2), round(cy, 2)], "area_m2": round(len(rr) * grid.res ** 2, 3)})
    meta = {"version": VERSION, "map": str(args.map), "gap_m": GAP_M, "near_m": NEAR_M, "lobby": LOBBY,
            "barriers": [o["id"] for o in barriers], "doors": [{"name": n_, "box": b} for n_, b in DOORS],
            "gaps_filled": gap_list, "keepout_cells": int(keep.sum()),
            "keepout_area_m2": round(float(keep.sum()) * grid.res ** 2, 2)}
    (args.out / f"{name}.json").write_text(json.dumps(meta, indent=1))
    print(json.dumps({k: v for k, v in meta.items() if k not in ("barriers", "gaps_filled")}))
    print(len(barriers), "barriers;", len(gap_list), "gaps filled:", gap_list)
    return 0


if __name__ == "__main__":
    sys.exit(main())
