"""Lidar scans over the static map at the elevator-lobby entrance (2026-12-13 decision 4). Stdlib only; SVG + JSON.

Input: scans.jsonl from scan_record.py. For every scan taken while the truth x is in [X0, X1] the beams are
projected twice onto the Nav2 static map:
  left panel  with the simulator truth pose -> where the scene really is; mismatches = map vs scene differences
  right panel with the AMCL estimate       -> what AMCL is trying to match
Each beam is also ray-cast on the map from the truth pose; residual = measured - expected range:
  red    measured shorter by > TOL: something in the scene that the map does not have
  blue   measured longer  by > TOL: the map has an obstacle the lidar does not see (open door, glass, moved wall)
  grey   within TOL
Nothing is changed in the map.

    python3 experiments/v2.1_stage2/scan_overlay.py --scans scans.jsonl --map <map.yaml> --out-svg o.svg --out-json o.json
"""
from __future__ import annotations

import argparse
import struct
import zlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.occupancy import OCCUPIED, UNKNOWN, Grid  # noqa: E402

X0, X1 = -7.5, -5.0          # elevator-lobby entrance segment (stage-1b AMCL plot)
VIEW = (-17.0, -2.5, -13.5, -0.5)   # xmin, xmax, ymin, ymax of the drawn map
TOL = 0.30                   # m
MAX_R = 15.0
STEP = 0.025
BIN = 0.25                   # m, clustering of mismatch endpoints


def raycast(g: Grid, x: float, y: float, a: float, rmax: float) -> float:
    ca, sa = math.cos(a), math.sin(a)
    r = 0.0
    while r < rmax:
        cr = g.cell(x + r * ca, y + r * sa)
        if cr is None:
            return rmax
        if g.value(*cr) == OCCUPIED:
            return r
        r += STEP
    return rmax


def beams(scan: dict, pose, lidar: dict):
    """(angle_world, origin_x, origin_y, range) per finite beam for a base_link pose (x, y, yaw)."""
    x, y, yaw = pose
    ox = x + lidar["x"] * math.cos(yaw) - lidar["y"] * math.sin(yaw)
    oy = y + lidar["x"] * math.sin(yaw) + lidar["y"] * math.cos(yaw)
    for i, r in enumerate(scan["ranges"]):
        if r is None or r > MAX_R:
            continue
        yield yaw + lidar["yaw"] + scan["angle_min"] + i * scan["angle_inc"], ox, oy, r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scans", required=True, type=Path)
    ap.add_argument("--map", required=True, type=Path)
    ap.add_argument("--out-svg", required=True, type=Path)
    ap.add_argument("--out-json", required=True, type=Path)
    ap.add_argument("--out-png", type=Path, default=None, help="also a raster copy (for quick viewing)")
    ap.add_argument("--every", type=int, default=1, help="use every n-th scan in the segment")
    a = ap.parse_args(argv)
    g = Grid.from_map_yaml(a.map)
    lines = [json.loads(s) for s in a.scans.read_text().splitlines()]
    head, scans = lines[0], [s for s in lines[1:] if s["truth"][0] is not None and X0 <= s["truth"][0] <= X1]
    scans = scans[::a.every]
    lidar = head["lidar_in_base_link"]
    pts_truth, pts_est, cls = [], [], Counter()
    clusters = {"shorter": Counter(), "longer": Counter()}
    unknown_hits = 0
    for s in scans:
        for ang, ox, oy, r in beams(s, s["truth"], lidar):
            exp = raycast(g, ox, oy, ang, MAX_R)
            px, py = ox + r * math.cos(ang), oy + r * math.sin(ang)
            d = r - exp
            k = "shorter" if d < -TOL else "longer" if d > TOL else "match"
            cls[k] += 1
            cr = g.cell(px, py)
            if cr is not None and g.value(*cr) == UNKNOWN:
                unknown_hits += 1
            if k != "match":
                key = (math.floor(px / BIN) * BIN, math.floor(py / BIN) * BIN)
                clusters[k][key] += 1
            pts_truth.append((px, py, k))
        if s["est"] is not None:
            for ang, ox, oy, r in beams(s, s["est"], lidar):
                pts_est.append((ox + r * math.cos(ang), oy + r * math.sin(ang)))
    total = sum(cls.values())
    summary = {"segment_x": [X0, X1], "scans": len(scans), "trials": sorted({s["trial"] for s in scans}),
               "beams": total, "tolerance_m": TOL,
               "frac": {k: round(v / total, 3) for k, v in cls.items()}, "endpoints_on_unknown_cells": unknown_hits,
               "amcl_err_m": [round(math.hypot(s["truth"][0] - s["est"][0], s["truth"][1] - s["est"][1]), 3)
                              for s in scans if s["est"]],
               "top_clusters": {k: [{"x": round(x, 2), "y": round(y, 2), "beams": n} for (x, y), n in c.most_common(12)]
                                for k, c in clusters.items()}}
    a.out_json.write_text(json.dumps(summary, indent=1))

    # ---- SVG: two panels, map crop + endpoints ---------------------------------------------------------
    xmin, xmax, ymin, ymax = VIEW
    S = 40.0  # px per metre
    pw, ph = (xmax - xmin) * S, (ymax - ymin) * S
    gap, top = 30, 40
    W, H = 2 * pw + gap + 20, ph + top + 70

    def px(x, y, off):
        return off + (x - xmin) * S, top + (ymax - y) * S

    def panel(off, title, pts, path_key):
        out = [f'<text x="{off}" y="{top - 10}" font-size="14">{title}</text>',
               f'<rect x="{off}" y="{top}" width="{pw:.0f}" height="{ph:.0f}" fill="#fff" stroke="#999"/>']
        c0, r0 = g.cell(xmin, ymin)
        c1, r1 = g.cell(xmax - 1e-6, ymax - 1e-6)
        for r in range(r0, r1 + 1):   # one rect per horizontal run of equal non-free cells
            c = c0
            while c <= c1:
                v = g.value(c, r)
                e = c
                while e + 1 <= c1 and g.value(e + 1, r) == v:
                    e += 1
                if v != FREE_:
                    cx, cy = g.center(c, r)
                    X, Y = px(cx - g.res / 2, cy + g.res / 2, off)
                    fill = "#333" if v == OCCUPIED else "#ddd"
                    out.append(f'<rect x="{X:.1f}" y="{Y:.1f}" width="{(e - c + 1) * g.res * S:.1f}" '
                               f'height="{g.res * S:.1f}" fill="{fill}"/>')
                c = e + 1
        # segment band
        X0p, _ = px(X0, ymax, off)
        X1p, _ = px(X1, ymax, off)
        out.append(f'<rect x="{X0p:.1f}" y="{top}" width="{X1p - X0p:.1f}" height="{ph:.0f}" fill="#f5c542" opacity="0.12"/>')
        color = {"match": "#999", "shorter": "#d62728", "longer": "#1f77b4", None: "#2ca02c"}
        for p in pts:
            if not (xmin <= p[0] <= xmax and ymin <= p[1] <= ymax):
                continue
            X, Y = px(p[0], p[1], off)
            out.append(f'<circle cx="{X:.0f}" cy="{Y:.0f}" r="1.1" fill="{color[p[2] if len(p) > 2 else None]}"/>')
        for s in lines[1:]:
            q = s.get(path_key)
            if q and q[0] is not None:
                X, Y = px(q[0], q[1], off)
                out.append(f'<circle cx="{X:.1f}" cy="{Y:.1f}" r="1.6" fill="#ff7f0e"/>')
        return out

    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" font-family="sans-serif">',
           f'<rect width="{W:.0f}" height="{H:.0f}" fill="white"/>']
    svg += panel(10, "Scan placed with TRUTH pose (map vs scene)", pts_truth, "truth")
    svg += panel(10 + pw + gap, "Scan placed with AMCL pose", pts_est, "est")
    ly = top + ph + 20
    leg = [("#999", f"within {TOL} m of map ray"), ("#d62728", "shorter than map (object not in map)"),
           ("#1f77b4", "longer than map (map obstacle not seen)"), ("#2ca02c", "AMCL-placed endpoint"),
           ("#ff7f0e", "robot path (that pose)"), ("#333", "map occupied"), ("#ddd", "map unknown")]
    for i, (c, t) in enumerate(leg):
        x = 10 + (i % 4) * 260
        y = ly + (i // 4) * 18
        svg.append(f'<rect x="{x}" y="{y - 9}" width="10" height="10" fill="{c}"/><text x="{x + 14}" y="{y}" font-size="11">{t}</text>')
    svg.append(f'<text x="10" y="{H - 6}" font-size="11">shaded band: truth x in [{X0}, {X1}] (scans used); '
               f'{len(scans)} scans, {total} beams; 1 m = {S:.0f} px</text>')
    svg.append("</svg>")
    a.out_svg.write_text("\n".join(svg))
    if a.out_png:
        write_png(a.out_png, g, pts_truth, pts_est, lines[1:])
    print(json.dumps({k: summary[k] for k in ("scans", "beams", "frac", "endpoints_on_unknown_cells")}))
    return 0


FREE_ = 0
RGB = {"match": (150, 150, 150), "shorter": (214, 39, 40), "longer": (31, 119, 180), None: (44, 160, 44)}


def write_png(path: Path, g: Grid, pts_truth, pts_est, scans, S: float = 40.0) -> None:
    """Same two panels as the SVG, as an RGB PNG (stdlib zlib)."""
    xmin, xmax, ymin, ymax = VIEW
    pw, ph, gap = int((xmax - xmin) * S), int((ymax - ymin) * S), 20
    W, H = 2 * pw + gap, ph
    img = bytearray([255] * (W * H * 3))

    def put(x, y, off, col, rad=0):
        X, Y = int(off + (x - xmin) * S), int((ymax - y) * S)
        for dx in range(-rad, rad + 1):
            for dy in range(-rad, rad + 1):
                if off <= X + dx < off + pw and 0 <= Y + dy < H:
                    i = ((Y + dy) * W + X + dx) * 3
                    img[i:i + 3] = bytes(col)
    for off in (0, pw + gap):
        for yy in range(ph):
            for xx in range(pw):
                cr = g.cell(xmin + (xx + 0.5) / S, ymax - (yy + 0.5) / S)
                if cr is None:
                    continue
                v = g.value(*cr)
                if v != FREE_:
                    i = (yy * W + off + xx) * 3
                    img[i:i + 3] = bytes((40, 40, 40) if v == OCCUPIED else (215, 215, 215))
        x0 = int(off + (X0 - xmin) * S); x1 = int(off + (X1 - xmin) * S)
        for yy in range(0, ph, 6):
            for xx in (x0, x1):
                i = (yy * W + xx) * 3
                img[i:i + 3] = bytes((230, 170, 0))
    for p in pts_truth:
        put(p[0], p[1], 0, RGB[p[2]], 1)
    for p in pts_est:
        put(p[0], p[1], pw + gap, RGB[None], 1)
    for s in scans:
        for key, off in (("truth", 0), ("est", pw + gap)):
            q = s.get(key)
            if q and q[0] is not None:
                put(q[0], q[1], off, (255, 127, 14), 1)
    raw = b"".join(b"\x00" + bytes(img[r * W * 3:(r + 1) * W * 3]) for r in range(H))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))

if __name__ == "__main__":
    sys.exit(main())
