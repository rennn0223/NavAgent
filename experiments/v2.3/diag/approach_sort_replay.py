"""Round 9 item A (user approval 2026-12-15): offline replay of the two approach orders. 事後分析, read-only.

For the 18 re-checked objects (env_v1.5/results/approach_drive.json) runs the real GoalValidator.approach with
every order in navagent.goals.APPROACH_SORTS (ring = current, path = variant P, path-binned = variant P2, round 10) on the reconstructed global costmap of approach_diag.py:
  A = static map + keepout; B = A + one recorded 360 deg scan taken 1 m from the start (sofa-from-c2_1 for starts at
  c2, info-desk_1 for starts at (-3, -6); no cloud exists for c3 (-2, 5), so B = A there).
Reports the chosen pose, path length, distance to the box and cost; for reception which side of the counter.

    NAVAGENT_SCRATCH=... /usr/bin/python3 approach_sort_replay.py --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path

import approach_diag as D
from navagent import goals as G
from navagent.goals import GoalError, GoalValidator
from navagent.memory import MemoryObject
from navagent.occupancy import Grid

CLOUD_FOR_START = {(2.5, 0.0): ("sofa-from-c2", "sofa-from-c2_1"), (-3.0, -6.0): ("info-desk", "info-desk_1")}
COUNTER_FRONT_X = -1.79   # reception desk boxes span x -2.649 .. -1.79; the visitor side is east (x > -1.79)


def counter_side(x: float) -> str:
    return "front (visitor, east)" if x > COUNTER_FRONT_X else "behind (west)"


def pick(v: GoalValidator, cm: Grid, obj: MemoryObject, start) -> dict:
    try:
        p = v.approach(obj, start)
    except GoalError as exc:
        return {"error": exc.code}
    bx, by = p.x - G.BODY_OFFSET * math.cos(p.yaw), p.y - G.BODY_OFFSET * math.sin(p.yaw)
    ln = G.path_lengths(cm, start, [(p.x, p.y)])[0]
    return {"x": p.x, "y": p.y, "path_m": None if ln is None else round(ln, 2), "dist_box": round(obj.dist(p.x, p.y), 3),
            "cost": max(G.cost_at(cm, p.x, p.y), G.cost_at(cm, bx, by))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    scratch = Path(os.environ["NAVAGENT_SCRATCH"])
    objs = {o["id"]: o for o in json.loads((scratch / "io/objects.json").read_text())["objects"]}
    static = Grid.from_map_yaml(D.MAP)
    grid = static.with_keepout(Grid.from_map_yaml(D.KEEPOUT))
    base = D.lethal_base(grid)
    poses = json.loads((D.ROOT / "experiments/v2.3/diag/static_replay/poses.json").read_text())
    maps = {"A": {None: D.occ_to_grid(base, static)}, "B": {}}
    for start, (task, name) in CLOUD_FOR_START.items():
        gt = next(p for p in poses[task]["poses"] if p["name"] == name)["gt"]
        maps["B"][start] = D.occ_to_grid(base | D.scan_marks(scratch / f"replay/{name}.npz", gt, static), static)
    rows = json.loads((D.ROOT / "experiments/v2.3/env_v1.5/results/approach_drive.json").read_text())["rows"]
    out = {"label": "事後分析; reconstructed global costmap (inference)", "rows": []}
    for r in rows:
        o = objs[r["object"]]
        obj = MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth")
        start = (r["start"]["x"], r["start"]["y"])
        rec = {"task": r["task"], "object": r["object"], "start": start, "live": r["approach"][:2],
               "live_result": r["result"]}
        for mname in ("A", "B"):
            cm = maps["A"][None] if mname == "A" else maps["B"].get(start, maps["A"][None])
            rec[f"{mname}_has_scan"] = mname == "B" and start in maps["B"]
            for sort in G.APPROACH_SORTS:
                res = pick(GoalValidator(grid, costmap_fn=lambda cm=cm: cm, sort=sort), cm, obj, start)
                if r["task"] == "reception-from-c2" and "x" in res:
                    res["side"] = counter_side(res["x"])
                rec[f"{mname}_{sort}"] = res
        out["rows"].append(rec)
        f = lambda p: p.get("error") or f"({p['x']},{p['y']}) L={p['path_m']} d={p['dist_box']} c={p['cost']}" + (f" {p['side']}" if "side" in p else "")
        print(f"{r['task']:<18}{r['object']:<28}" + " | ".join(
            f"{m}{'' if m == 'A' or rec['B_has_scan'] else '(=A)'} {so} {f(rec[f'{m}_{so}'])}"
            for m in ("A", "B") for so in G.APPROACH_SORTS))
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
