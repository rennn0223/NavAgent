"""2D occupancy grid with ROS ``nav_msgs/OccupancyGrid`` semantics (stdlib only, SPEC NTB-8).

Cells are row-major with row 0 at ``origin`` (the map's bottom edge); values are 0..100 occupancy
probability, -1 unknown. ``from_map_yaml`` reads a Nav2 map_server map (trinary, negate=0) so the
validator can be used offline; at run time the ROS adapter builds the grid from ``/carter1/map``.
"""
from __future__ import annotations

import base64
import math
import struct
import zlib
from pathlib import Path

FREE, UNKNOWN, OCCUPIED = 0, -1, 100


class Grid:
    def __init__(self, width: int, height: int, resolution: float, origin_xy: tuple[float, float], data):
        if len(data) != width * height:
            raise ValueError("data size does not match width*height")
        self.w, self.h, self.res = width, height, resolution
        self.ox, self.oy = origin_xy
        self.data = data
        self._clear_cache: dict[tuple[int, int, int], bool] = {}

    # ---- lookups ------------------------------------------------------------------------------------------
    def cell(self, x: float, y: float) -> tuple[int, int] | None:
        c, r = math.floor((x - self.ox) / self.res), math.floor((y - self.oy) / self.res)
        return (c, r) if 0 <= c < self.w and 0 <= r < self.h else None

    def center(self, c: int, r: int) -> tuple[float, float]:
        return self.ox + (c + 0.5) * self.res, self.oy + (r + 0.5) * self.res

    def value(self, c: int, r: int) -> int:
        return self.data[r * self.w + c]

    def state(self, x: float, y: float) -> str:
        cr = self.cell(x, y)
        if cr is None:
            return "outside"
        v = self.value(*cr)
        return "unknown" if v < 0 else "free" if v < 50 else "occupied"

    def is_clear(self, x: float, y: float, clearance: float = 0.0) -> bool:
        """Every cell within ``clearance`` metres of (x, y) is known and free."""
        cr = self.cell(x, y)
        if cr is None:
            return False
        k = int(math.ceil(clearance / self.res))
        key = (cr[0], cr[1], k)
        if key not in self._clear_cache:
            self._clear_cache[key] = self._clear(cr[0], cr[1], k)
        return self._clear_cache[key]

    def _clear(self, c0: int, r0: int, k: int) -> bool:
        for dr in range(-k, k + 1):
            for dc in range(-k, k + 1):
                if dc * dc + dr * dr > k * k:
                    continue
                c, r = c0 + dc, r0 + dr
                if not (0 <= c < self.w and 0 <= r < self.h):
                    return False
                v = self.value(c, r)
                if v < 0 or v >= 50:
                    return False
        return True

    def with_keepout(self, mask: "Grid") -> "Grid":
        """Copy of this grid where every occupied cell of ``mask`` (same size, resolution and origin) is occupied:
        keepout zones (environment v1.1) become obstacles for the static checks of the goal validator."""
        # tolerances: the live /map carries float32 resolution/origin (0.05 -> 0.0500000007)
        if (mask.w, mask.h) != (self.w, self.h) or abs(mask.res - self.res) > 1e-6 or \
                abs(mask.ox - self.ox) > 1e-4 or abs(mask.oy - self.oy) > 1e-4:
            raise ValueError(f"keepout mask does not match the map: mask {(mask.w, mask.h, mask.res, mask.ox, mask.oy)} "
                             f"map {(self.w, self.h, self.res, self.ox, self.oy)}")
        return Grid(self.w, self.h, self.res, (self.ox, self.oy),
                    [OCCUPIED if m >= 50 else v for v, m in zip(self.data, mask.data)])

    # ---- construction -------------------------------------------------------------------------------------
    @classmethod
    def from_map_yaml(cls, yaml_path: Path) -> "Grid":
        meta = {}
        for line in Path(yaml_path).read_text().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        if int(meta.get("negate", 0)):
            raise ValueError("negate=1 maps are not supported")
        res = float(meta["resolution"])
        origin = [float(v) for v in meta["origin"].strip("[]").split(",")[:2]]
        occ_t, free_t = float(meta.get("occupied_thresh", 0.65)), float(meta.get("free_thresh", 0.196))
        w, h, ch, rows = read_png(Path(yaml_path).parent / meta["image"])
        data = [UNKNOWN] * (w * h)
        for img_row, line in enumerate(rows):
            r = h - 1 - img_row  # image row 0 is the top of the map
            for c in range(w):
                px = line[c * ch:(c + 1) * ch]
                if ch in (2, 4) and px[-1] == 0:
                    continue
                gray = sum(px[:3]) / 3 if ch >= 3 else px[0]
                p = (255 - gray) / 255.0
                data[r * w + c] = OCCUPIED if p > occ_t else FREE if p < free_t else UNKNOWN
        return cls(w, h, res, (origin[0], origin[1]), data)


def snapshot(grid: Grid, stamp: float | None = None, center: tuple[float, float] | None = None,
             half_m: float | None = None) -> dict:
    """Compact log record of a costmap (log extension, user request 2026-12-14 item 3): the whole grid, or a square of
    +-half_m around ``center``. Cell values as unsigned bytes (-1 unknown -> 255), zlib-compressed, base64."""
    c0, r0, c1, r1 = 0, 0, grid.w, grid.h
    if center is not None and half_m is not None:
        c0 = max(0, math.floor((center[0] - half_m - grid.ox) / grid.res))
        r0 = max(0, math.floor((center[1] - half_m - grid.oy) / grid.res))
        c1 = min(grid.w, math.ceil((center[0] + half_m - grid.ox) / grid.res))
        r1 = min(grid.h, math.ceil((center[1] + half_m - grid.oy) / grid.res))
    cells = bytes(grid.data[r * grid.w + c] & 0xFF for r in range(r0, r1) for c in range(c0, c1))
    return {"w": c1 - c0, "h": r1 - r0, "res": round(grid.res, 4),
            "origin": [round(grid.ox + c0 * grid.res, 3), round(grid.oy + r0 * grid.res, 3)],
            "stamp": None if stamp is None else round(stamp, 3),
            "cells_zlib_b64": base64.b64encode(zlib.compress(cells)).decode()}


def from_snapshot(snap: dict) -> Grid:
    """Inverse of ``snapshot`` (values back to -1..100 / 0..254 as signed bytes)."""
    raw = zlib.decompress(base64.b64decode(snap["cells_zlib_b64"]))
    return Grid(snap["w"], snap["h"], snap["res"], tuple(snap["origin"]), [v - 256 if v > 127 else v for v in raw])


def same_map(live: Grid, ref: Grid, tol: float = 1e-6) -> bool:
    """True if the live map (e.g. Nav2's /map) is cell-for-cell the reference file (environment version check)."""
    return (live.w, live.h) == (ref.w, ref.h) and abs(live.res - ref.res) < tol and abs(live.ox - ref.ox) < tol \
        and abs(live.oy - ref.oy) < tol and list(live.data) == list(ref.data)


def read_png(path: Path):
    """Minimal PNG reader: 8-bit gray/gray+alpha/RGB/RGBA, non-interlaced. Returns (w, h, channels, rows)."""
    data = Path(path).read_bytes()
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
