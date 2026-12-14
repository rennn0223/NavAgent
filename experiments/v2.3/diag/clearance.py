"""Robot-body clearance to scene objects (POST-HOC ANALYSIS; simulator truth for evaluation only, never read by the
agent; user request 2026-12-14 round 3, item 6). Stdlib.

Body: the Nav2 footprint rectangle in base_link (FOOTPRINT, nav2_carter1.yaml, no padding), placed at the true pose
(the simulator's robot root = base_link). Objects: objects.json boxes (world-axis-aligned 2D bounds, so rotated
objects are over-sized and their clearance is under-estimated), restricted to the robot's floor (floor rule v2.1)
and to objects that reach below BODY_TOP_M (z_min < BODY_TOP_M); objects only above the body cannot be touched.

clearance(pose, box): exact distance between the rotated rectangle and the box; when they overlap, minus the
smallest separating-axis overlap (a penetration depth). circle_clearance: distance from base_link to the box minus
the circumscribed radius R_CIRC: a lower bound that needs no yaw.
"""
from __future__ import annotations

import math

FOOTPRINT = (-0.607, 0.14, -0.25, 0.25)    # x_min, x_max, y_min, y_max in base_link
R_CIRC = math.hypot(0.607, 0.25)            # 0.656 m, base_link to the farthest corner
BODY_TOP_M = 0.8                            # assumed body + sensor height; objects starting above it are ignored
CELL_M = 1.0


def corners(x: float, y: float, yaw: float) -> list[tuple[float, float]]:
    c, s = math.cos(yaw), math.sin(yaw)
    return [(x + a * c - b * s, y + a * s + b * c) for a, b in
            ((FOOTPRINT[0], FOOTPRINT[2]), (FOOTPRINT[1], FOOTPRINT[2]), (FOOTPRINT[1], FOOTPRINT[3]), (FOOTPRINT[0], FOOTPRINT[3]))]


def _pt_box(px: float, py: float, b) -> float:
    dx = max(b[0] - px, 0.0, px - b[2])
    dy = max(b[1] - py, 0.0, py - b[3])
    return math.hypot(dx, dy)


def clearance(x: float, y: float, yaw: float, box) -> float:
    """box = (x0, y0, x1, y1). Positive: gap in m; <= 0: overlap (minus the penetration depth)."""
    cs = corners(x, y, yaw)
    # separating axis test: world x, world y, rectangle axes
    c, s = math.cos(yaw), math.sin(yaw)
    bc = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
    overlap = math.inf
    for ax in ((1.0, 0.0), (0.0, 1.0), (c, s), (-s, c)):
        p1 = [px * ax[0] + py * ax[1] for px, py in cs]
        p2 = [px * ax[0] + py * ax[1] for px, py in bc]
        o = min(max(p1), max(p2)) - max(min(p1), min(p2))
        if o < 0:
            overlap = None
            break
        overlap = min(overlap, o)
    if overlap is not None:
        return -overlap
    d = min(_pt_box(px, py, box) for px, py in cs)
    # box corners against the rectangle, in the rectangle frame
    local = (FOOTPRINT[0], FOOTPRINT[2], FOOTPRINT[1], FOOTPRINT[3])
    for bx, by in bc:
        dx, dy = bx - x, by - y
        lx, ly = dx * c + dy * s, -dx * s + dy * c
        d = min(d, _pt_box(lx, ly, local))
    return d


def circle_clearance(x: float, y: float, box) -> float:
    return _pt_box(x, y, box) - R_CIRC


class Index:
    """Grid index of object boxes (CELL_M cells) for "objects within r of a point"."""

    def __init__(self, objects: list[dict]):
        self.objects = objects
        self.cells: dict[tuple[int, int], list[int]] = {}
        for i, o in enumerate(objects):
            b = o["box"]
            for cx in range(math.floor(b[0] / CELL_M), math.floor(b[2] / CELL_M) + 1):
                for cy in range(math.floor(b[1] / CELL_M), math.floor(b[3] / CELL_M) + 1):
                    self.cells.setdefault((cx, cy), []).append(i)

    def near(self, x: float, y: float, r: float = 2.0) -> set[int]:
        out: set[int] = set()
        for cx in range(math.floor((x - r) / CELL_M), math.floor((x + r) / CELL_M) + 1):
            for cy in range(math.floor((y - r) / CELL_M), math.floor((y + r) / CELL_M) + 1):
                out.update(self.cells.get((cx, cy), ()))
        return out


def body_objects(objects: list[dict], keep) -> list[dict]:
    """Objects on the robot's floor that reach below the body top."""
    return [o for o in objects if keep(o) and o["z"][0] < BODY_TOP_M]


def min_clearance(index: Index, poses) -> dict | None:
    """poses: iterable of (t, x, y, yaw or None). Footprint clearance where yaw is known, circle bound always."""
    best, bestc = None, None
    for t, x, y, yaw in poses:
        for i in index.near(x, y):
            o = index.objects[i]
            cc = circle_clearance(x, y, o["box"])
            if bestc is None or cc < bestc["clearance_m"]:
                bestc = {"clearance_m": cc, "t": t, "id": o["id"], "label": o["label"]}
            if yaw is not None:
                c = clearance(x, y, yaw, o["box"])
                if best is None or c < best["clearance_m"]:
                    best = {"clearance_m": c, "t": t, "id": o["id"], "label": o["label"], "pose": [round(x, 3), round(y, 3), round(yaw, 3)]}
    if bestc is None:
        return None
    for r in (best, bestc):
        if r is not None:
            r["clearance_m"] = round(r["clearance_m"], 3)
    return {"footprint": best, "circle_lower_bound": bestc}


def headings(samples: list[dict], yaw0: float, min_step: float = 0.05):
    """(t, x, y, yaw) from truth positions only (v2.2 samples have no yaw): yaw = direction of the last displacement
    of at least min_step, assuming forward motion; yaw0 (start yaw) until the first such displacement. Backward
    motion (Nav2 BackUp recoveries) and turning on the spot are not seen: an approximation, stated in the report."""
    yaw, ax, ay = yaw0, None, None
    for s in samples:
        if s.get("x") is None:
            continue
        x, y = s["x"], s["y"]
        if ax is None:
            ax, ay = x, y
        elif math.hypot(x - ax, y - ay) >= min_step:
            yaw = math.atan2(y - ay, x - ax)
            ax, ay = x, y
        yield s.get("sim_t"), x, y, yaw


def _arc(a: float, b: float, n: int = 12) -> list[float]:
    d = (b - a + math.pi) % (2 * math.pi) - math.pi          # shorter way round
    return [a + d * k / n for k in range(n + 1)]


def swept_poses(samples: list[dict], yaw0: float, yaw_end: float | None, stop_m: float = 0.05):
    """(t, x, y, yaw) for clearance when the samples carry no yaw (v2.2), covering turns on the spot.

    The trajectory is split into stops (consecutive samples within stop_m of the stop's first sample) and motion.
    Moving samples: yaw = heading of motion (forward assumed). Each stop: yaw swept along the shorter arc from the
    heading before it (yaw0 at the start) to the heading after it (yaw_end, the true final yaw, at the last stop).
    The sweep assumes the shorter turn and forward driving; Nav2 BackUp recoveries (driving backwards) are not seen."""
    pts = [(s.get("sim_t"), s["x"], s["y"]) for s in samples if s.get("x") is not None]
    if not pts:
        return
    groups, cur = [], [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[1] - cur[0][1], p[2] - cur[0][2]) < stop_m:
            cur.append(p)
        else:
            groups.append(cur)
            cur = [p]
    groups.append(cur)
    heads = []
    for i in range(len(groups) - 1):
        a, b = groups[i][0], groups[i + 1][0]
        heads.append(math.atan2(b[2] - a[2], b[1] - a[1]))
    prev = yaw0
    for i, g in enumerate(groups):
        nxt = heads[i] if i < len(heads) else (yaw_end if yaw_end is not None else prev)
        if len(g) > 1 or i == 0 or i == len(groups) - 1:  # a stop (or the start / end point): sweep
            for yaw in _arc(prev, nxt):
                yield g[0][0], g[0][1], g[0][2], yaw
        else:
            yield g[0][0], g[0][1], g[0][2], nxt
        prev = nxt
