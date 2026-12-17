"""Round 18 part 4 (user request 2026-12-17; offline design only, nothing is run on the robot): search for a task for
the fixed find reference. Wanted: an instruction with one class and no relation word (the S1g gate passes, so the
speculation drives to the nearest candidate at once) where find's first result from the instruction pose differs
from find's first result at some pose on the way to that nearest candidate. Search space: the 12 memory classes
(box excluded) x legal starts on a 0.5 m grid over the experiment area (the Gate 1 starts' extent +-3 m: x -6..6.1,
y -9..8; cost 0, clear 0.6 m, no lethal cell in the padded footprint at 8 yaws). Path: 8-connected BFS on the static
map + keepout costmap (approach_diag, as supp_offline.py) from the start to the P2 approach pose of the nearest
candidate, sampled every 0.25 m; find is Agent._find (memory v2.1, m1n) from each sample. Static costmap only (no scan
marks): the paths are an approximation of Nav2's planner; the best candidates can be checked with Nav2's
ComputePathToPose (no motion) by path_check.py.

    /usr/bin/python3 experiments/v2.4/findref_search/search.py OBJECTS_JSON OUT_JSON
"""
from __future__ import annotations

import json
import math
import sys
import types
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag"),
                str(ROOT / "experiments/v2.4/supp")]
import supp_offline as SO  # noqa: E402
from navagent import goals as G  # noqa: E402
from navagent import rules  # noqa: E402
from navagent import unstick as U  # noqa: E402
from navagent.agent import Agent  # noqa: E402
from navagent.goals import GoalError, GoalValidator  # noqa: E402

AREA = ((-6.0, 6.1), (-9.0, 8.0))
STEP = 0.5
SAMPLE_M = 0.25
MARGIN_M = 4.0   # pre-filter: the second nearest object must be within this much of the nearest (box distance)


def first(mem, label, xy):
    _, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset="m1n", verified=set()), {"label": label}, xy)
    return (ids or [None])[0]


def bfs_path(cm, start, goal):
    """8-connected BFS path (list of world points) through passable cells, seeded like goals.path_lengths."""
    s, g = cm.cell(*start), cm.cell(*goal)
    if s is None or g is None:
        return None
    w, h, data = cm.w, cm.h, cm.data
    k = int(math.ceil(G.SEED_M / cm.res))
    par = {}
    q = deque()
    for dr in range(-k, k + 1):
        for dc in range(-k, k + 1):
            c, r = s[0] + dc, s[1] + dr
            if dc * dc + dr * dr <= k * k and 0 <= c < w and 0 <= r < h and G.passable(cm.value(c, r)):
                par[r * w + c] = -1
                q.append(r * w + c)
    gi = g[1] * w + g[0]
    while q:
        i = q.popleft()
        if i == gi:
            break
        r, c = divmod(i, w)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                rr, cc = r + dr, c + dc
                if (dr or dc) and 0 <= rr < h and 0 <= cc < w:
                    j = rr * w + cc
                    if j not in par and 0 <= data[j] <= G.MAX_COST:
                        par[j] = i
                        q.append(j)
    if gi not in par:
        return None
    pts, i = [], gi
    while i != -1:
        r, c = divmod(i, w)
        pts.append(cm.center(c, r))
        i = par[i]
    return [start] + pts[::-1]


def resample(pts, step):
    out, acc = [pts[0]], 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        acc += seg
        if acc >= step:
            out.append((x1, y1))
            acc = 0.0
    out.append(pts[-1])
    return out


def legal_starts(grid, cm):
    out = []
    nx = int((AREA[0][1] - AREA[0][0]) / STEP) + 1
    ny = int((AREA[1][1] - AREA[1][0]) / STEP) + 1
    for i in range(nx):
        for j in range(ny):
            p = (round(AREA[0][0] + STEP * i, 2), round(AREA[1][0] + STEP * j, 2))
            if U.cost_at(cm, *p) == 0 and grid.is_clear(*p, 0.6) and \
                    not any(U.footprint_lethal(cm, (p[0], p[1], math.radians(a))) for a in range(0, 360, 45)):
                out.append(p)
    return out


def main(argv=None) -> int:
    args = argv or sys.argv[1:]
    objects, out_path = Path(args[0]), Path(args[1])
    from memory_versions import floor_filter
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)
    labels = [lab for lab in mem.labels() if lab != "box"]
    grid, cm = SO.costmap()
    v2 = GoalValidator(grid, costmap_fn=lambda: cm, sort="path-binned")
    starts = legal_starts(grid, cm)
    rows, checked = [], 0
    for lab in labels:
        for st in starts:
            objs = mem.find(lab, st, limit=10 ** 6)
            if len(objs) < 2 or objs[1].dist(*st) - objs[0].dist(*st) > MARGIN_M:
                continue
            f0 = first(mem, lab, st)
            # the speculation's target: nearest rule candidate with a legal approach pose (rules.candidates order)
            spec = None
            for o in objs:
                try:
                    spec = (o, v2.approach(o, st))
                    break
                except GoalError:
                    continue
            if spec is None:
                continue
            checked += 1
            path = bfs_path(cm, st, (spec[1].x, spec[1].y))
            if not path:
                continue
            pts = resample(path, SAMPLE_M)
            along, prev, sw = 0.0, pts[0], None
            for p in pts[1:]:
                along += math.hypot(p[0] - prev[0], p[1] - prev[1])
                prev = p
                f = first(mem, lab, p)
                if f != f0:
                    sw = {"along_m": round(along, 2), "at": [round(p[0], 2), round(p[1], 2)], "first_there": f}
                    break
            if sw:
                total = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:]))
                rows.append({"class": lab, "start": list(st), "first_at_instruction": f0, "spec_target": spec[0].id,
                             "approach": [round(spec[1].x, 2), round(spec[1].y, 2)], "path_m": round(total, 2),
                             "switch": sw,
                             "d_first_m": round(objs[0].dist(*st), 2), "d_second_m": round(objs[1].dist(*st), 2),
                             "path": [[round(x, 2), round(y, 2)] for x, y in resample(path, 0.5)]})
    rows.sort(key=lambda r: (r["switch"]["along_m"], r["class"], r["start"]))
    out_path.write_text(json.dumps({"note": "offline (static map + keepout); inference until checked with Nav2",
                                    "area": AREA, "step_m": STEP, "starts": len(starts), "labels": labels,
                                    "pairs_checked": checked, "found": len(rows), "rows": rows},
                                   ensure_ascii=False) + "\n")
    print(len(starts), "starts;", checked, "class x start pairs with a path;", len(rows), "with a switch")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
