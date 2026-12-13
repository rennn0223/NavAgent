"""Environment v1.3: fix the two elevator-lobby map errors found in B-3a (user decision 2026-12-13). Stdlib only.

Method fixed in PREDICTIONS.md before the map was changed:
- input: the stock office map and runs/scan_overlay/scans.jsonl (lidar scans with the simulator TRUTH pose; truth is
  used once, offline, to author the environment, like the v1.1 keepout mask)
- every beam is traced through the grid, only inside the two boxes below
- pre-registered per-cell rule (hits >= 3 and hit share >= 0.3 -> occupied; passes >= 5 and no hit -> free) gave a
  fragmented map (scattered door cells, holes inside solid wall); it is computed and recorded but NOT used
- used: row-median rule (row_median_rule); every cell outside the boxes keeps its stock value
- same size, resolution and origin as the stock map (the v1.1 keepout mask still aligns)
Output: navagent/config/maps/office_v1.3.png/.yaml (8-bit gray: 0 occupied, 254 free, 205 unknown -> the same
trinary values map_server and Grid read) and experiments/v1.3_map/map_changes.json.

    python3 experiments/v1.3_map/make_map.py
"""
from __future__ import annotations

import hashlib
import json
import math
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.occupancy import FREE, OCCUPIED, UNKNOWN, Grid  # noqa: E402

STOCK = Path.home() / "IsaacSim-ros_workspaces/jazzy_ws/src/navigation/carter_navigation/maps/carter_office_navigation.yaml"
SCANS = ROOT / "experiments" / "nav2_agent" / "runs" / "scan_overlay" / "scans.jsonl"
OUT = ROOT / "navagent" / "config" / "maps"
BOXES = {"A: elevator doors at x~-15 (map shows the openings as free)": (-15.6, -5.3, -14.85, -0.7),
         "B: recess at x -15.4..-14.9, y -9.1..-6.0 (map shows it solid)": (-15.6, -9.05, -14.85, -6.05)}
MIN_HITS, MIN_HIT_FRAC, MIN_PASSES = 3, 0.3, 5   # per-cell rule (pre-registered, rejected)
MIN_ROW_ENDS = 10                                # row-median rule (used)
MAX_R = 15.0
VERSION = "1.3"


def clip(ox, oy, dx, dy, r, box):
    """Parameter interval [t0, t1] of the segment origin + t*(dx, dy), t in [0, r], inside the box (or None)."""
    t0, t1 = 0.0, r
    for o, d, lo, hi in ((ox, dx, box[0], box[2]), (oy, dy, box[1], box[3])):
        if abs(d) < 1e-12:
            if not lo <= o <= hi:
                return None
            continue
        a, b = (lo - o) / d, (hi - o) / d
        t0, t1 = max(t0, min(a, b)), min(t1, max(a, b))
    return (t0, t1) if t0 <= t1 else None


def in_box(x, y, b):
    return b[0] <= x < b[2] and b[1] <= y <= b[3]


def cells_in(g: Grid, b):
    """Map cells whose CENTRES lie in box b."""
    for r in range(g.h):
        cy = g.oy + (r + 0.5) * g.res
        if not b[1] <= cy <= b[3]:
            continue
        for c in range(g.w):
            if b[0] <= g.ox + (c + 0.5) * g.res < b[2]:
                yield c, r


def trace(g: Grid, scans, lidar):
    """Per cell inside the boxes: hits (beam endpoints) and passes (beams crossing); and the endpoints themselves."""
    hits, passes, ends = {}, {}, []
    step = g.res / 4
    for s in scans:
        x, y, yaw = s["truth"]
        ox = x + lidar["x"] * math.cos(yaw) - lidar["y"] * math.sin(yaw)
        oy = y + lidar["x"] * math.sin(yaw) + lidar["y"] * math.cos(yaw)
        for i, r in enumerate(s["ranges"]):
            if r is None or r > MAX_R:
                continue
            a = yaw + lidar["yaw"] + s["angle_min"] + i * s["angle_inc"]
            dx, dy = math.cos(a), math.sin(a)
            ex, ey = ox + r * dx, oy + r * dy
            end = g.cell(ex, ey)
            for b in BOXES.values():
                iv = clip(ox, oy, dx, dy, r, b)
                if iv is None:
                    continue
                seen, t = set(), iv[0]
                while t <= iv[1]:
                    c = g.cell(ox + t * dx, oy + t * dy)
                    if c is not None and c != end and c not in seen:
                        seen.add(c)
                        passes[c] = passes.get(c, 0) + 1
                    t += step
                if in_box(ex, ey, b) and end is not None:
                    hits[end] = hits.get(end, 0) + 1
                    ends.append((ex, ey))
    return hits, passes, ends


def per_cell_rule(g, hits, passes):
    """Method fixed in PREDICTIONS.md (kept for the record; REJECTED, see REPORT.md: fragmented result)."""
    data = list(g.data)
    for b in BOXES.values():
        for c, r in cells_in(g, b):
            h, p = hits.get((c, r), 0), passes.get((c, r), 0)
            if h >= MIN_HITS and h / (h + p) >= MIN_HIT_FRAC:
                data[r * g.w + c] = OCCUPIED
            elif p >= MIN_PASSES and h == 0:
                data[r * g.w + c] = FREE
    return data


def row_median_rule(g, ends):
    """Method used for v1.3 (changed after seeing the per-cell result; disclosed). Per map row (0.05 m) inside a box
    with >= MIN_ROW_ENDS endpoints, the surface is the MEDIAN endpoint x of that row:
      the cell holding it -> occupied;
      box B (recess drawn solid) also: every cell between it and the box's right edge -> free."""
    data = list(g.data)
    allowed = {name: set(cells_in(g, b)) for name, b in BOXES.items()}   # edits only where the cell CENTRE is in the box
    rows = {}
    for name, b in BOXES.items():
        for ex, ey in ends:
            if in_box(ex, ey, b):
                rows.setdefault((name, math.floor((ey - g.oy) / g.res)), []).append(ex)
    surface = {}
    for (name, r), xs in rows.items():
        if len(xs) < MIN_ROW_ENDS:
            continue
        xs.sort()
        mx = xs[len(xs) // 2]
        c = math.floor((mx - g.ox) / g.res)
        surface[(name, r)] = round(mx, 3)
        if (c, r) in allowed[name]:
            data[r * g.w + c] = OCCUPIED
        if name.startswith("B"):
            b = BOXES[name]
            for cc in range(c + 1, g.w):
                if g.ox + (cc + 0.5) * g.res >= b[2]:
                    break
                if (cc, r) in allowed[name]:
                    data[r * g.w + cc] = FREE
    return data, surface


def main() -> int:
    g = Grid.from_map_yaml(STOCK)
    lines = [json.loads(s) for s in SCANS.read_text().splitlines()]
    lidar, scans = lines[0]["lidar_in_base_link"], [s for s in lines[1:] if s["truth"][0] is not None]
    hits, passes, ends = trace(g, scans, lidar)
    rejected = per_cell_rule(g, hits, passes)
    data, surface = row_median_rule(g, ends)

    def diff(d):
        out = {}
        for name, b in BOXES.items():
            cs = list(cells_in(g, b))
            out[name] = {"to_occupied": sum(1 for c, r in cs if d[r * g.w + c] == OCCUPIED != g.data[r * g.w + c]),
                         "to_free": sum(1 for c, r in cs if d[r * g.w + c] == FREE != g.data[r * g.w + c])}
        return out
    changes, rejected_changes = diff(data), diff(rejected)
    OUT.mkdir(parents=True, exist_ok=True)
    png = OUT / f"office_v{VERSION}.png"
    gray = {OCCUPIED: 0, FREE: 254, UNKNOWN: 205}
    raw = b"".join(b"\x00" + bytes(gray[data[r * g.w + c]] for c in range(g.w)) for r in range(g.h - 1, -1, -1))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    png.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", g.w, g.h, 8, 0, 0, 0, 0))
                    + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    yaml = OUT / f"office_v{VERSION}.yaml"
    yaml.write_text(f"image: {png.name}\nresolution: {g.res}\norigin: [{g.ox}, {g.oy}, 0.0000]\nnegate: 0\n"
                    "occupied_thresh: 0.65\nfree_thresh: 0.196\n")
    back = Grid.from_map_yaml(yaml)
    inside = {r * g.w + c for b in BOXES.values() for c, r in cells_in(g, b)}
    outside_same = all(back.data[i] == g.data[i] for i in range(len(g.data)) if i not in inside)
    rep = {"version": VERSION, "stock_map": STOCK.name, "scans": len(scans), "boxes": BOXES,
           "method": "row median (used)", "min_row_endpoints": MIN_ROW_ENDS, "changes": changes,
           "surface_x_by_row": {f"{n[0]} y={g.oy + (r + 0.5) * g.res:.3f}": x for (n, r), x in sorted(surface.items())},
           "rejected_per_cell_rule": {"min_hits": MIN_HITS, "min_hit_frac": MIN_HIT_FRAC, "min_passes": MIN_PASSES,
                                      "changes": rejected_changes}, "reread_equals_written": back.data == data, "outside_boxes_unchanged": outside_same,
           "png_sha256": hashlib.sha256(png.read_bytes()).hexdigest()}
    (Path(__file__).with_name("map_changes.json")).write_text(json.dumps(rep, indent=1) + "\n")
    print(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
