#!/usr/bin/env python3
"""Headless landmark extraction from an Isaac Sim USD scene (offline helper).

Reads the scene with ``pxr`` (no Kit / GUI), reports robot start poses and the
world positions of selected landmark prims, and, if a Nav2 map YAML is given,
checks the occupancy of each point in that map. Output is JSON on stdout.

This is a developer tool for choosing waypoint coordinates; it is NOT part of
the ``ros2_agent`` package and never runs ROS 2 or shell commands.

``pxr`` is not a project dependency. Run with a USD build, for example the one
Isaac Sim's packman cache provides::

    U=$(ls -d ~/.cache/packman/chk/usd.py312.*/*/ | head -1)
    PYTHONPATH=$U/lib/python LD_LIBRARY_PATH=$U/lib python3 scripts/usd_landmarks.py \
        --scene USD/NavAgent.usd --asset-dir /path/to/local/office_dir \
        --map ~/IsaacSim-ros_workspaces/jazzy_ws/src/navigation/carter_navigation/maps/carter_office_navigation.yaml

Remote payloads (https://...) cannot be resolved by plain ``pxr``. Pass
``--asset-dir`` with a local copy of the environment's root USD (for example
``office.usd``); its prims are composed under the scene prim that loads it.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import struct
import sys
import zlib
from pathlib import Path

DEFAULT_PATTERN = (
    r"^(SM_Reception|SM_WaterCooler|SM_Sofa|SM_TableCoffee|SM_CoffeeToGo|"
    r"SM_InformationDesk|SM_SecretaryDesk|SM_TableWorkingDouble|BP_Elevator$|"
    r"BP_DoorEntrance)"
)


def yaw_deg(quat) -> float:
    w = quat.GetReal()
    x, y, z = quat.GetImaginary()
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


# --- minimal PNG reader (8-bit gray/gray+alpha/RGB/RGBA, non-interlaced) ----
def read_png(path: Path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, ihdr = 8, b"", None
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", chunk)
        elif kind == b"IDAT":
            idat += chunk
        pos += 12 + length
    width, height, depth, ctype, _, _, interlace = ihdr
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(ctype)
    if depth != 8 or channels is None or interlace:
        raise ValueError("unsupported PNG format")
    raw, stride, bpp = zlib.decompress(idat), width * channels, channels
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(height):
        ftype, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b, c = prev[x], (prev[x - bpp] if x >= bpp else 0)
            if ftype == 1:
                line[x] = (line[x] + a) & 0xFF
            elif ftype == 2:
                line[x] = (line[x] + b) & 0xFF
            elif ftype == 3:
                line[x] = (line[x] + (a + b) // 2) & 0xFF
            elif ftype == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 0xFF
        rows.append(bytes(line))
        prev = line
    return width, height, channels, rows


class OccupancyMap:
    """Nav2 map_server semantics (trinary, negate=0)."""

    def __init__(self, yaml_path: Path):
        meta = {}
        for line in yaml_path.read_text().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        self.res = float(meta["resolution"])
        self.origin = [float(v) for v in meta["origin"].strip("[]").split(",")[:2]]
        self.occ = float(meta.get("occupied_thresh", 0.65))
        self.free = float(meta.get("free_thresh", 0.196))
        if int(meta.get("negate", 0)):
            raise ValueError("negate=1 maps are not supported")
        self.w, self.h, self.ch, self.rows = read_png(yaml_path.parent / meta["image"])

    def state(self, x: float, y: float) -> str:
        col = math.floor((x - self.origin[0]) / self.res)
        row = self.h - 1 - math.floor((y - self.origin[1]) / self.res)
        if not (0 <= col < self.w and 0 <= row < self.h):
            return "outside"
        px = self.rows[row][col * self.ch:(col + 1) * self.ch]
        gray = sum(px[:3]) / 3 if self.ch >= 3 else px[0]
        if self.ch in (2, 4) and px[-1] == 0:
            return "unknown"
        p = (255 - gray) / 255.0
        return "occupied" if p > self.occ else "free" if p < self.free else "unknown"

    def nearest_free(self, x: float, y: float, max_r: float = 2.0):
        """Closest free sample (Euclidean) on a grid of ``res`` around (x, y), within ``max_r``."""
        steps, best = int(max_r / self.res), None
        for r in range(0, steps + 1):
            if best is not None and r * self.res > best[2]:
                break  # every point in ring r is at least r*res away
            for dx in range(-r, r + 1):
                for dy in (-r, r) if abs(dx) != r else range(-r, r + 1):
                    px, py = x + dx * self.res, y + dy * self.res
                    d = math.hypot(px - x, py - y)
                    if d <= max_r and (best is None or d < best[2]) and self.state(px, py) == "free":
                        best = (px, py, d)
        return (round(best[0], 2), round(best[1], 2), round(best[2], 2)) if best else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scene", required=True, type=Path)
    ap.add_argument("--asset-dir", type=Path, help="dir with local copies of remote payload root USDs")
    ap.add_argument("--map", type=Path, help="Nav2 map YAML for occupancy checks")
    ap.add_argument("--pattern", default=DEFAULT_PATTERN, help="regex on prim names")
    ap.add_argument("--z-min", type=float, default=-0.5)
    ap.add_argument("--z-max", type=float, default=2.0)
    args = ap.parse_args(argv)

    from pxr import Gf, Sdf, Usd, UsdGeom  # noqa: imported late so --help works without pxr

    stage = Usd.Stage.Open(str(args.scene), Usd.Stage.LoadNone)
    layer = stage.GetRootLayer()
    out = {"scene": str(args.scene), "meters_per_unit": UsdGeom.GetStageMetersPerUnit(stage),
           "up_axis": str(UsdGeom.GetStageUpAxis(stage)), "robots": [], "landmarks": []}

    # Robot start poses: read the authored ops on the scene's own robot prims.
    for prim in stage.TraverseAll():
        spec = layer.GetPrimAtPath(prim.GetPath())
        if spec is None or "Carter" not in prim.GetName():
            continue
        t = spec.attributes.get("xformOp:translate")
        q = spec.attributes.get("xformOp:orient")
        if t is not None:
            tv = t.default
            out["robots"].append({"prim": str(prim.GetPath()), "x": round(tv[0], 3), "y": round(tv[1], 3),
                                  "yaw_deg": round(yaw_deg(q.default), 1) if q is not None else None})

    # Environment payload(s): compose a local copy under its scene prim.
    cache = UsdGeom.XformCache()
    pat = re.compile(args.pattern)
    for prim in stage.TraverseAll():
        payloads = prim.GetMetadata("payload")
        items = payloads.GetAddedOrExplicitItems() if payloads else []
        for pl in items:
            name = Path(pl.assetPath.split("?")[0]).name
            if "Robots" in pl.assetPath:
                continue
            local = args.asset_dir / name if args.asset_dir else None
            if local is None or not local.exists():
                out.setdefault("unresolved_payloads", []).append(pl.assetPath)
                continue
            env = Usd.Stage.Open(str(local))
            base = cache.GetLocalToWorldTransform(prim)
            ecache = UsdGeom.XformCache()
            for p in env.Traverse():
                if not pat.search(p.GetName()) or not p.IsA(UsdGeom.Xformable):
                    continue
                if p.GetParent() and pat.search(p.GetParent().GetName()):
                    continue  # report the outermost matching prim only
                m = ecache.GetLocalToWorldTransform(p) * base
                tr = m.ExtractTranslation()
                if not (args.z_min <= tr[2] <= args.z_max):
                    continue
                q = m.RemoveScaleShear().ExtractRotationQuat()
                out["landmarks"].append({"prim": str(p.GetPath()), "x": round(tr[0], 2), "y": round(tr[1], 2),
                                         "z": round(tr[2], 2), "yaw_deg": round(yaw_deg(Gf.Quatd(q)), 1)})

    if args.map:
        occ = OccupancyMap(args.map)
        out["map"] = str(args.map)
        for item in out["robots"] + out["landmarks"]:
            item["map_cell"] = occ.state(item["x"], item["y"])
            nf = occ.nearest_free(item["x"], item["y"])
            item["nearest_free"] = {"x": nf[0], "y": nf[1], "dist": nf[2]} if nf else None
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
