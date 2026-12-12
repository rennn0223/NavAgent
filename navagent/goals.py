"""Deterministic goal validation (SPEC NTB-2).

The LLM never proposes coordinates for an object; it names a memory object id and this module
computes where the robot should stop: a cell near the object that is free on the static map (plus
keepout zones, environment v1.1) with room for the robot, facing the object, and - when a Nav2 global
costmap is available - not in its inscribed/lethal zone and connected to the robot through such cells.
Raw points are only accepted if they pass the same static checks.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from .memory import MemoryObject
from .occupancy import Grid

# Nova Carter: base_link is near the front; the body reaches ~0.61 m behind it (nav2 footprint).
BASE_CLEARANCE = 0.30   # m of free space around base_link
BODY_OFFSET = 0.30      # m behind base_link where the body's centre is checked
BODY_CLEARANCE = 0.35   # m of free space around that point
STANDOFF = (0.30, 0.50)  # m from the box (user decision 2026-12-12: kept, max 0.5 m). Nav2 stops up to xy_goal_tolerance (0.10) short and AMCL is off by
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


# Costmap rule for approach poses (environment v1.1, experiments/CONDITIONS.md). Values are nav_msgs/OccupancyGrid
# costs as Nav2 publishes them: raw 253 (inscribed) -> 99, 254 (lethal) -> 100, 255 (unknown) -> -1. "raw cost < 253"
# is therefore "0 <= value <= 98". Among valid cells the lowest cost wins, then the one nearest the object.
MAX_COST = 98
SEARCH_M = 2.0           # m: candidates also lie within this distance of the box centre
SEED_M = 1.0             # m: the reachability search starts from the passable cells this close to the robot


class GoalValidator:
    def __init__(self, grid: Grid, costmap_fn=None):
        """``grid``: static map (with keepout zones merged in). ``costmap_fn``: returns the current Nav2 global
        costmap as a Grid, or None; without it approach() falls back to the static map alone."""
        self.grid = grid
        self.costmap_fn = costmap_fn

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
        """Stopping pose STANDOFF from the object's box, facing it.

        Candidates: cells STANDOFF from the box and within SEARCH_M of its centre that pass the static checks.
        With a costmap they must also have cost <= MAX_COST at base_link and body centre and be reachable from
        the robot through such cells; the lowest cost wins, then the smallest distance to the box, then the
        shortest distance to the robot. No candidate: GoalError NO_APPROACH; candidates but none reachable:
        NOT_REACHABLE. Never retried with looser limits (user decision 2026-12-12).
        ``exclude``: poses that already failed; candidates within 0.5 m of them are skipped.
        """
        g = self.grid
        cm = self.costmap_fn() if self.costmap_fn else None
        lo, hi = STANDOFF
        xmin, ymin, xmax, ymax = obj.box
        cx, cy = obj.center
        c0 = g.cell(xmin - hi, ymin - hi) or (0, 0)
        c1 = g.cell(xmax + hi, ymax + hi) or (g.w - 1, g.h - 1)
        cands = []
        for r in range(max(0, c0[1]), min(g.h, c1[1] + 1)):
            for c in range(max(0, c0[0]), min(g.w, c1[0] + 1)):
                x, y = g.center(c, r)
                d = obj.dist(x, y)
                if not (lo <= d <= hi) or math.hypot(x - cx, y - cy) > SEARCH_M:
                    continue
                if any(math.hypot(x - e.x, y - e.y) < 0.5 for e in exclude):
                    continue
                px, py = min(max(x, xmin), xmax), min(max(y, ymin), ymax)  # nearest point of the box
                yaw = math.atan2(py - y, px - x)
                if not self.pose_ok(x, y, yaw):
                    continue
                cost = 0
                if cm is not None:
                    bx, by = x - BODY_OFFSET * math.cos(yaw), y - BODY_OFFSET * math.sin(yaw)
                    cost = max(cost_at(cm, x, y), cost_at(cm, bx, by))
                    if not 0 <= cost <= MAX_COST:
                        continue
                cands.append((cost, round(d, 2), math.hypot(x - robot_xy[0], y - robot_xy[1]), x, y, yaw))
        if not cands:
            raise GoalError("NO_APPROACH")
        if cm is not None:
            reach = reachable(cm, robot_xy, [(x, y) for *_, x, y, _ in cands])
            cands = [cd for cd, ok in zip(cands, reach) if ok]
            if not cands:
                raise GoalError("NOT_REACHABLE")
        cost, _, _, x, y, yaw = min(cands)
        return Pose(round(x, 3), round(y, 3), round(yaw, 4))


def cost_at(cm: Grid, x: float, y: float) -> int:
    cr = cm.cell(x, y)
    return -1 if cr is None else cm.value(*cr)


def passable(v: int) -> bool:
    return 0 <= v <= MAX_COST


def reachable(cm: Grid, start_xy, targets) -> list[bool]:
    """Which target points connect to the robot through passable costmap cells (8-connected). The search starts
    from every passable cell within SEED_M of the robot, because the robot itself often stands in the inscribed
    zone next to an object; it stops once every target cell has been reached."""
    want = {}
    for i, (x, y) in enumerate(targets):
        cr = cm.cell(x, y)
        if cr is not None:
            want.setdefault(cr[1] * cm.w + cr[0], []).append(i)
    out = [False] * len(targets)
    s = cm.cell(*start_xy)
    if s is None or not want:
        return out
    k = int(math.ceil(SEED_M / cm.res))
    seen = bytearray(cm.w * cm.h)
    q = deque()
    for dr in range(-k, k + 1):
        for dc in range(-k, k + 1):
            c, r = s[0] + dc, s[1] + dr
            if dc * dc + dr * dr <= k * k and 0 <= c < cm.w and 0 <= r < cm.h and passable(cm.value(c, r)):
                seen[r * cm.w + c] = 1
                q.append(r * cm.w + c)
    left = len(want)
    w, h, data = cm.w, cm.h, cm.data
    while q and left:
        i = q.popleft()
        if i in want:
            for t in want.pop(i):
                out[t] = True
            left = len(want)
        r, c = divmod(i, w)
        for dr in (-1, 0, 1):
            rr = r + dr
            if not 0 <= rr < h:
                continue
            for dc in (-1, 0, 1):
                cc = c + dc
                if (dr or dc) and 0 <= cc < w:
                    j = rr * w + cc
                    if not seen[j] and 0 <= data[j] <= MAX_COST:
                        seen[j] = 1
                        q.append(j)
    return out
