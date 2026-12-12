"""Deterministic goal validation (SPEC NTB-2).

The LLM never proposes coordinates for an object; it names a memory object id and this module
computes where the robot should stop: a cell near the object that is free on the static map with
room for the robot, facing the object. Raw points are only accepted if they pass the same checks.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .memory import MemoryObject
from .occupancy import Grid

# Nova Carter: base_link is near the front; the body reaches ~0.61 m behind it (nav2 footprint).
BASE_CLEARANCE = 0.30   # m of free space around base_link
BODY_OFFSET = 0.30      # m behind base_link where the body's centre is checked
BODY_CLEARANCE = 0.35   # m of free space around that point
STANDOFF = (0.30, 0.50)  # m from the box. Nav2 stops up to xy_goal_tolerance (0.10) short and AMCL is off by
                         # up to ~0.25 m after long drives; run 20261212T052610Z stopped at 1.08-1.31 m with (0.35, 0.60)
                         # and tolerance 0.25. Keeps the stop inside the 1.0 m success radius (SPEC §25).


@dataclass(frozen=True)
class Pose:
    x: float
    y: float
    yaw: float  # rad


class GoalError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class GoalValidator:
    def __init__(self, grid: Grid):
        self.grid = grid

    def pose_ok(self, x: float, y: float, yaw: float) -> bool:
        bx, by = x - BODY_OFFSET * math.cos(yaw), y - BODY_OFFSET * math.sin(yaw)
        return self.grid.is_clear(x, y, BASE_CLEARANCE) and self.grid.is_clear(bx, by, BODY_CLEARANCE)

    def check_point(self, x: float, y: float, yaw: float) -> Pose:
        if not all(math.isfinite(v) for v in (x, y, yaw)):
            raise GoalError("NOT_FINITE")
        if self.grid.cell(x, y) is None:
            raise GoalError("OUTSIDE_MAP")
        if not self.pose_ok(x, y, yaw):
            raise GoalError("NOT_FREE")
        return Pose(x, y, yaw)

    def approach(self, obj: MemoryObject, robot_xy: tuple[float, float], exclude=()) -> Pose:
        """Valid stopping pose within STANDOFF of the object, facing it: nearest to the object first
        (in 0.1 m bands), then nearest to the robot.

        ``exclude``: poses that already failed; candidates within 0.5 m of them are skipped.
        """
        g = self.grid
        lo, hi = STANDOFF
        xmin, ymin, xmax, ymax = obj.box
        c0 = g.cell(xmin - hi, ymin - hi) or (0, 0)
        c1 = g.cell(xmax + hi, ymax + hi) or (g.w - 1, g.h - 1)
        cands = []
        for r in range(max(0, c0[1]), min(g.h, c1[1] + 1)):
            for c in range(max(0, c0[0]), min(g.w, c1[0] + 1)):
                x, y = g.center(c, r)
                d = obj.dist(x, y)
                if not (lo <= d <= hi):
                    continue
                if any(math.hypot(x - e.x, y - e.y) < 0.5 for e in exclude):
                    continue
                cands.append((round(d, 1), math.hypot(x - robot_xy[0], y - robot_xy[1]), x, y))
        cands.sort()
        for _, _, x, y in cands:
            px, py = min(max(x, xmin), xmax), min(max(y, ymin), ymax)  # nearest point of the box
            yaw = math.atan2(py - y, px - x)
            if self.pose_ok(x, y, yaw):
                return Pose(round(x, 3), round(y, 3), round(yaw, 4))
        raise GoalError("NO_APPROACH")
