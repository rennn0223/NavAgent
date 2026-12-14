"""Back up before a new goal sent from inside an obstacle's inscribed zone (PROPOSAL_v2.3 §d option a, user decision
2026-12-14 round 3; off by default, run_m1 --unstick).

Why: a new NavigateToPose goal sent while the robot stands in the global costmap's inscribed zone (next to the object
it just reached) can fail planning (NO_VALID_PATH 208) and loop on recoveries (experiments/v2.2/diag/REVIEW_20261214.md
§2). Backing up first moves the start out of that zone.

Policy (only the global costmap and the estimated pose decide; no simulator truth, NTB-6):
- Trigger: the robot's footprint (FOOTPRINT, as in nav2_carter1.yaml) grown by the global costmap's footprint_padding
  (PADDING), placed at the estimated pose, covers at least one lethal cell (100) of the global costmap. Otherwise the
  goal is sent at once, exactly as without the option. (A first version used the cost at base_link >= 99; in the
  moving case it read 94-96 while planning still failed, probe 2026-12-14, so the footprint is used instead. The
  base_link cost is still logged.)
- Step 1: BackUp STEPS[0] m at SPEED m/s (Nav2 behavior server, which refuses to move into an obstacle).
- If step 1 did not complete (aborted, e.g. COLLISION_AHEAD 714, or rejected): step 2 = BackUp STEPS[1] m once (the
  fallback: a shorter back-up needs less free space behind; the behavior server's collision check looks only as far
  as the distance asked for). It depends only on step 1's outcome, not on the zone again: a partial back-up can
  leave the robot just outside the zone, where planning still failed (probe SC_a_2, 2026-12-14).
- Then the goal is sent, whatever the back-ups did (no worse than without the option).
Stdlib only; the ROS calls are in ros_backend.RosNav.
"""
from __future__ import annotations

import math

TRIGGER_COST = 99      # only logged now (base_link cost); see the trigger above
LETHAL = 100
FOOTPRINT = (-0.607, 0.14, -0.25, 0.25)   # x_min, x_max, y_min, y_max in base_link (nav2_carter1.yaml footprint)
PADDING = 0.25                            # global costmap footprint_padding (nav2_carter1.yaml)
STEPS = (0.30, 0.15)   # m
SPEED = 0.10           # m/s
TIME_ALLOWANCE_S = 10  # per BackUp (simulated s)


def cost_at(grid, x: float, y: float) -> int | None:
    """Costmap value (OccupancyGrid scale) at a world point; None off the map or without a costmap."""
    if grid is None:
        return None
    c = grid.cell(x, y)
    return None if c is None else grid.value(*c)


def footprint_lethal(grid, pose) -> int | None:
    """Lethal cells of the grid inside the padded footprint at pose (x, y, yaw); None without grid or pose."""
    if grid is None or pose is None:
        return None
    x, y, yaw = pose
    x0, x1, y0, y1 = FOOTPRINT[0] - PADDING, FOOTPRINT[1] + PADDING, FOOTPRINT[2] - PADDING, FOOTPRINT[3] + PADDING
    c, s = math.cos(yaw), math.sin(yaw)
    corners = [(x + a * c - b * s, y + a * s + b * c) for a in (x0, x1) for b in (y0, y1)]
    cmin = grid.cell(min(p[0] for p in corners), min(p[1] for p in corners))
    cmax = grid.cell(max(p[0] for p in corners), max(p[1] for p in corners))
    lo = cmin or (0, 0)
    hi = cmax or (grid.w - 1, grid.h - 1)
    n = 0
    for r in range(max(0, lo[1]), min(grid.h, hi[1] + 1)):
        for col in range(max(0, lo[0]), min(grid.w, hi[0] + 1)):
            if grid.value(col, r) != LETHAL:
                continue
            px, py = grid.center(col, r)
            dx, dy = px - x, py - y
            lx, ly = dx * c + dy * s, -dx * s + dy * c
            if x0 <= lx <= x1 and y0 <= ly <= y1:
                n += 1
    return n


def triggered(grid, pose) -> bool:
    n = footprint_lethal(grid, pose)
    return n is not None and n > 0


def next_step(grid, pose, steps_done: list[dict]) -> float | None:
    """Distance of the next BackUp, or None to send the goal now.

    pose: estimated (x, y, yaw); steps_done: one record per BackUp already run in front of this goal, each with
    "completed" (bool)."""
    if len(steps_done) >= len(STEPS):
        return None
    if steps_done:                      # trigger already met: the fallback depends only on the last outcome
        return None if steps_done[-1]["completed"] else STEPS[len(steps_done)]
    if not triggered(grid, pose):
        return None
    return STEPS[0]


def summarize(rec: dict) -> dict:
    """Per-goal unstick record for the episode log (user decision 2026-12-14 round 4, item 2): whether the trigger
    fired, whether every BackUp completed, plus the request-time speed and cost already in the record."""
    steps = rec.get("steps") or []
    return {**rec, "steps": [dict(s) for s in steps], "triggered": bool(steps),
            "completed": None if not steps else all(s.get("completed") for s in steps),
            "n_backups": len(steps)}
