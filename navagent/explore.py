"""Exploration for M3 (SPEC §24): which free space has the camera seen, and where to look next.

Stdlib only. A coarse grid over the Nav2 map records free cells that fell inside the camera's view
(ray-cast on the occupancy grid, so walls block the view). ``viewpoints`` proposes reachable places
from which the most unseen free space would be visible, nearest first (gain / (distance + 2 m)).
The agent never sees coordinates (NTB-1): it calls ``explore`` and the program picks the viewpoint.
"""
from __future__ import annotations

import math

from .goals import GoalError, GoalValidator, Pose
from .occupancy import Grid

CELL = 0.25          # m, coverage resolution
RANGE = 5.0          # m, how far a detection is trusted (OWLv2/VLM boxes shrink with distance)
HFOV = math.radians(90.0)
SPACING = 1.5        # m between candidate viewpoints
MIN_GAIN = 40        # unseen cells (2.5 m^2) below which a viewpoint is not worth the drive


class Coverage:
    def __init__(self, grid: Grid, cell: float = CELL, max_range: float = RANGE, hfov: float = HFOV):
        self.grid, self.cell, self.range, self.hfov = grid, cell, max_range, hfov
        self.x0, self.y0 = grid.ox, grid.oy
        self.nx = max(1, int(grid.w * grid.res / cell))
        self.ny = max(1, int(grid.h * grid.res / cell))
        # A coverage cell is free only if every map cell inside it is free: walls are often thinner
        # than CELL and must still block the view.
        self.free = bytearray([1]) * (self.nx * self.ny)
        k = cell / grid.res
        for r in range(grid.h):
            j = int(r / k)
            if j >= self.ny:
                continue
            row = grid.data[r * grid.w:(r + 1) * grid.w]
            base = j * self.nx
            for c, v in enumerate(row):
                if not 0 <= v < 50:
                    i = int(c / k)
                    if i < self.nx:
                        self.free[base + i] = 0
        self.seen = bytearray(self.nx * self.ny)
        self.n_free = sum(self.free)

    def center(self, i: int, j: int) -> tuple[float, float]:
        return self.x0 + (i + 0.5) * self.cell, self.y0 + (j + 0.5) * self.cell

    def index(self, x: float, y: float):
        i, j = int((x - self.x0) / self.cell), int((y - self.y0) / self.cell)
        if 0 <= i < self.nx and 0 <= j < self.ny:
            return j * self.nx + i
        return None

    def _ray(self, x: float, y: float, a: float):
        """Free cell indices along a ray until it leaves free space."""
        step = self.cell * 0.5
        c, s = math.cos(a), math.sin(a)
        out, r = [], step
        while r <= self.range:
            k = self.index(x + c * r, y + s * r)
            if k is None or not self.free[k]:
                break
            out.append(k)
            r += step
        return out

    def _fan(self, x: float, y: float, yaw: float, fov: float):
        n = max(2, int(math.degrees(fov) / 2))
        cells = set()
        for t in range(n + 1):
            cells.update(self._ray(x, y, yaw - fov / 2 + fov * t / n))
        return cells

    def observe(self, pose) -> int:
        """Mark what the camera sees from (x, y, yaw); returns newly seen cells."""
        x, y, yaw = pose
        new = 0
        for k in self._fan(x, y, yaw, self.hfov):
            if not self.seen[k]:
                self.seen[k] = 1
                new += 1
        return new

    def explored_frac(self) -> float:
        return sum(1 for k in range(len(self.seen)) if self.seen[k] and self.free[k]) / max(1, self.n_free)

    def gain(self, x: float, y: float) -> tuple[int, float]:
        """Unseen free cells visible from (x, y) all around, and the heading of the best 90 deg sector."""
        sectors = []
        for q in range(8):
            yaw = q * math.pi / 4
            cells = self._fan(x, y, yaw, self.hfov)
            sectors.append((sum(1 for k in cells if not self.seen[k]), yaw))
        allc = set()
        for q in range(0, 8, 2):
            allc |= self._fan(x, y, q * math.pi / 4, self.hfov)
        total = sum(1 for k in allc if not self.seen[k])
        best = max(sectors)
        return total, best[1]

    def viewpoints(self, robot_xy, validator: GoalValidator, limit: int = 3, max_dist: float = 30.0,
                   exclude=()) -> list[dict]:
        rx, ry = robot_xy
        cands = []
        nxs = int(self.nx * self.cell / SPACING)
        nys = int(self.ny * self.cell / SPACING)
        for jj in range(nys):
            for ii in range(nxs):
                x = self.x0 + (ii + 0.5) * SPACING
                y = self.y0 + (jj + 0.5) * SPACING
                d = math.hypot(x - rx, y - ry)
                if d > max_dist or d < 1.0:
                    continue
                if any(math.hypot(x - ex, y - ey) < SPACING for ex, ey in exclude):
                    continue
                k = self.index(x, y)
                if k is None or not self.free[k]:
                    continue
                g, yaw = self.gain(x, y)
                if g < MIN_GAIN:
                    continue
                try:
                    validator.check_point(x, y, yaw)
                except GoalError:
                    continue
                cands.append({"pose": Pose(x, y, yaw), "gain": g, "distance_m": round(d, 1), "score": g / (d + 2.0)})
        cands.sort(key=lambda c: -c["score"])
        return cands[:limit]
