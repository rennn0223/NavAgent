"""Map audit for environment v1.1: where does the Nav2 map let the robot through but the scene does not?

Analysis tool, not part of the agent (numpy/scipy allowed here). Uses simulator truth boxes, which is fine:
the output is a list for the user to decide keepout zones, not an input to any non-oracle condition.

Rule (user, 2026-12-12): passages narrower than robot width + margin, and places that are free on the map
but blocked in the scene. A cell is flagged when the map alone leaves room for the robot centre
(distance to the nearest map obstacle >= R) but the scene does not (map obstacles plus the boxes of thin
structural objects that the lidar may miss: doors, barriers, glass walls, walls, pillars).
Each flagged region is reported with the objects that cause it and whether it cuts a passage, i.e. the
map-passable space around it falls apart into several pieces once the scene objects are added.

    /usr/bin/python3 experiments/nav2_agent/map_audit.py --objects runs/<tour>/objects.json --out <dir>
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
ROBOT_WIDTH = 0.50   # m, footprint y from -0.25 to 0.25 (nav2_carter1.yaml)
MARGIN = 0.10        # m per side
R = ROBOT_WIDTH / 2 + MARGIN
SOLID = ("door", "barrier", "glass wall", "wall", "pillar")
BIG = 1.5            # m: a "door" box this large in both directions is a whole elevator/rig, not a door leaf


def raster(grid: Grid, boxes) -> np.ndarray:
    m = np.zeros((grid.h, grid.w), bool)
    for x0, y0, x1, y1 in boxes:
        c0, r0 = grid.cell(x0, y0)
        c1, r1 = grid.cell(x1, y1)
        ra, rb = sorted((r0, r1))
        ca, cb = sorted((c0, c1))
        m[max(ra, 0):min(rb, grid.h - 1) + 1, max(ca, 0):min(cb, grid.w - 1) + 1] = True
    return m


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--objects", type=Path, required=True)
    ap.add_argument("--map", type=Path, default=MAP)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    grid = Grid.from_map_yaml(str(args.map))
    data = np.array(grid.data, dtype=np.int16).reshape(grid.h, grid.w)
    free = (data >= 0) & (data < 50)
    objs = [o for o in json.loads(args.objects.read_text())["objects"] if o["label"] in SOLID]
    skipped = [o for o in objs if o["label"] == "door" and min(o["box"][2] - o["box"][0], o["box"][3] - o["box"][1]) > BIG]
    objs = [o for o in objs if o not in skipped]
    scene_occ = raster(grid, [o["box"] for o in objs])
    d_map = ndimage.distance_transform_edt(free) * grid.res
    d_scene = ndimage.distance_transform_edt(free & ~scene_occ) * grid.res
    pass_map, pass_scene = d_map >= R, d_scene >= R
    flagged = pass_map & ~pass_scene
    lab, n = ndimage.label(flagged, structure=np.ones((3, 3)))
    map_comp, _ = ndimage.label(pass_map, structure=np.ones((3, 3)))
    scene_comp, _ = ndimage.label(pass_scene, structure=np.ones((3, 3)))
    regions = []
    for k in range(1, n + 1):
        rr, cc = np.nonzero(lab == k)
        if len(rr) < 4:  # < 0.01 m^2
            continue
        x0, y0 = grid.center(int(cc.min()), int(rr.min()))
        x1, y1 = grid.center(int(cc.max()), int(rr.max()))
        bx = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        near = sorted({o["id"] + " (" + o["label"] + ")" for o in objs
                       if o["box"][0] - R <= bx[2] and o["box"][2] + R >= bx[0] and
                       o["box"][1] - R <= bx[3] and o["box"][3] + R >= bx[1]})
        ring = ndimage.binary_dilation(lab == k, iterations=3) & pass_scene
        pieces = set(np.unique(scene_comp[ring])) - {0}
        mc = set(np.unique(map_comp[lab == k])) - {0}
        cuts = len(pieces) >= 2
        regions.append({"id": len(regions) + 1, "center": [round((bx[0] + bx[2]) / 2, 2), round((bx[1] + bx[3]) / 2, 2)],
                        "box": [round(v, 2) for v in bx], "area_m2": round(len(rr) * grid.res ** 2, 2),
                        "map_width_m": round(2 * float(d_map[rr, cc].max()), 2), "cuts_passage": cuts,
                        "map_components": len(mc), "objects": near})
    regions.sort(key=lambda r: (not r["cuts_passage"], -r["area_m2"]))
    for i, r in enumerate(regions, 1):
        r["id"] = i
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "map_audit.json").write_text(json.dumps({
        "map": str(args.map), "robot_width_m": ROBOT_WIDTH, "margin_m": MARGIN, "R_m": R, "solid_labels": SOLID,
        "skipped_large_door_boxes": [o["id"] for o in skipped], "regions": regions}, indent=1))
    # picture: grey map, red flagged, blue scene objects
    img = np.where(free, 235, 60).astype(np.uint8)
    rgb = np.stack([img] * 3, -1)
    rgb[scene_occ & free] = (80, 120, 255)
    rgb[flagged] = (255, 40, 40)
    from PIL import Image
    Image.fromarray(rgb[::-1]).save(args.out / "map_audit.png")
    cut = [r for r in regions if r["cuts_passage"]]
    print(f"{len(regions)} regions, {len(cut)} cut a passage -> {args.out}")
    for r in regions[:60]:
        print(r["id"], "CUT" if r["cuts_passage"] else "   ", r["center"], r["area_m2"], "m2", "map width", r["map_width_m"],
              "|", ", ".join(r["objects"][:4]) + (" ..." if len(r["objects"]) > 4 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
