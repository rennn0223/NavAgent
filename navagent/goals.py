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
# is therefore "0 <= value <= 98". Order among valid cells (user decision 2026-12-12, after the smoke run
# 20261212T145853Z_cc1b4184: lowest-cost-first picked pockets on the far side where the robot had to turn in place
# and its 0.6 m rear overhang hit the object): nearest 0.1 m ring to the box, then shortest path from the robot,
# then lowest cost.
MAX_COST = 98
SEARCH_M = 2.0           # m: candidates also lie within this distance of the box centre
SEED_M = 1.0             # m: the reachability search starts from the passable cells this close to the robot
# Candidate order (round 9, user decision 2026-12-15): "ring" (default, unchanged) = nearest 0.1 m ring, then path,
# then cost; "path" (variant P, opt-in) = shortest path, then ring, then cost; "path-binned" (variant P2, round 10, user
# decision 2026-12-15, opt-in) = path length in PATH_BIN_M bins, then ring, then cost (then path). Candidates stay
# 0.30-0.50 m from the box in every variant.
APPROACH_SORTS = ("ring", "path", "path-binned")
PATH_BIN_M = 1.0
# Nav2 ComputePathToPose NO_VALID_PATH; the approach retry (Agent approach_retry) reacts to this code only.
NO_VALID_PATH = 208


class GoalValidator:
    def __init__(self, grid: Grid, costmap_fn=None, sort: str = "ring"):
        """``grid``: static map (with keepout zones merged in). ``costmap_fn``: returns the current Nav2 global
        costmap as a Grid, or None; without it approach() falls back to the static map alone. ``sort``: one of
        APPROACH_SORTS (default "ring", the order used by every run before round 9)."""
        if sort not in APPROACH_SORTS:
            raise ValueError(sort)
        self.grid = grid
        self.costmap_fn = costmap_fn
        self.sort = sort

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
        the robot through such cells. Order: nearest 0.1 m ring to the box, then shortest path from the robot
        (straight-line distance without a costmap), then lowest cost. No candidate: GoalError NO_APPROACH;
        candidates but none reachable: NOT_REACHABLE. Never retried with looser limits (user decision 2026-12-12).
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
                cands.append([round(d, 1), math.hypot(x - robot_xy[0], y - robot_xy[1]), cost, x, y, yaw])
        if not cands:
            raise GoalError("NO_APPROACH")
        if cm is not None:
            paths = path_lengths(cm, robot_xy, [(cd[3], cd[4]) for cd in cands])
            cands = [[cd[0], ln, *cd[2:]] for cd, ln in zip(cands, paths) if ln is not None]
            if not cands:
                raise GoalError("NOT_REACHABLE")
        if self.sort == "path":    # variant P: path length before ring
            _, _, _, x, y, yaw = min(cands, key=lambda cd: (cd[1], cd[0], *cd[2:]))
        elif self.sort == "path-binned":   # variant P2: 1 m path bins, then ring, then cost
            _, _, _, x, y, yaw = min(cands, key=lambda cd: (math.floor(cd[1] / PATH_BIN_M), cd[0], cd[2], cd[1], *cd[3:]))
        else:
            _, _, _, x, y, yaw = min(cands)
        return Pose(round(x, 3), round(y, 3), round(yaw, 4))


def cost_at(cm: Grid, x: float, y: float) -> int:
    cr = cm.cell(x, y)
    return -1 if cr is None else cm.value(*cr)


def passable(v: int) -> bool:
    return 0 <= v <= MAX_COST


def path_lengths(cm: Grid, start_xy, targets) -> list[float | None]:
    """Path length (m, 8-connected steps, diagonal counted as one step x res) from the robot to each target
    through passable costmap cells, None if unreachable. The search starts from every passable cell within
    SEED_M of the robot (the robot often stands in the inscribed zone next to an object); it stops once every
    target cell has been reached."""
    want = {}
    for i, (x, y) in enumerate(targets):
        cr = cm.cell(x, y)
        if cr is not None:
            want.setdefault(cr[1] * cm.w + cr[0], []).append(i)
    out: list[float | None] = [None] * len(targets)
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
                q.append((r * cm.w + c, math.hypot(dc, dr)))
    left = len(want)
    w, h, data = cm.w, cm.h, cm.data
    while q and left:
        i, steps = q.popleft()
        if i in want:
            for t in want.pop(i):
                out[t] = round(steps * cm.res, 2)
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
                        q.append((j, steps + 1))
    return out
