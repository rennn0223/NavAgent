"""Round 15 item 2 (user decision 2026-12-16): offline checks of the supplementary task candidates before the
navigation probes. Read-only; truth (the simulator object dump) is used only to define answers and the oracle memory,
as for every task file.

  F1, F2  find from c3 with memory v1 (all floors) vs v2.1: first shown id, its floor (z), the nearest v2.1 answer.
  M1, M2  second find ranked from the instruction pose vs from the first step's approach pose (static map + keepout
          costmap, P2), i.e. find_ref instruction vs committed.
  P1      search for starts where ring and P2 (path-binned) pick approach poses for the nearest reception desk prim
          that differ in side and where ring's path is >= 1 m longer (static map + keepout costmap: no scan marks,
          so this is a candidate list only; the live probe decides).

    python3 experiments/v2.4/supp/supp_offline.py --io-dir IO --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag")]
from navagent import goals as G  # noqa: E402
from navagent.agent import Agent  # noqa: E402
from navagent.goals import GoalError, GoalValidator  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402
from navagent.occupancy import Grid  # noqa: E402
from memory_versions import memory_and_score_filters  # noqa: E402

C1, C2, C3 = (-3.0, -6.0), (2.5, 0.0), (-2.0, 5.0)


def shown(mem, args, ref):
    res, ids = Agent._find(types.SimpleNamespace(memory=mem, toolset="m1n", verified=set()), args, ref)
    return res.get("objects", []), ids


def costmap():
    import approach_diag as D
    static = Grid.from_map_yaml(D.MAP)
    grid = static.with_keepout(Grid.from_map_yaml(D.KEEPOUT))
    return grid, D.occ_to_grid(D.lethal_base(grid), static)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--p1-step", type=float, default=0.5)
    ap.add_argument("--scratch", type=Path, default=None, help="dir with replay/<pose>.npz (recorded scans) for P1")
    a = ap.parse_args(argv)
    dump_path = a.io_dir / "objects.json"
    dump = {o["id"]: o for o in json.loads(dump_path.read_text())["objects"]}
    keep, _ = memory_and_score_filters("v2.1")["memory"]
    mems = {"v1": SemanticMemory.from_sim_dump(dump_path, exclude_labels=STRUCTURE),
            "v2.1": SemanticMemory.from_sim_dump(dump_path, exclude_labels=STRUCTURE, include=keep)}
    out = {"label": "offline check (static map + keepout costmap; inference until probed)", "F": {}, "M": {}, "P1": {}}

    for tid, label in (("F1", "chair"), ("F2", "table"), ("F3", "water cooler")):
        row = {}
        for v, mem in mems.items():
            objs, _ = shown(mem, {"label": label}, C3 if tid != "F3" else C2)
            row[v] = [{**o, "z": dump[o["id"]]["z"]} for o in objs[:3]]
        out["F"][tid] = row
        print(tid, {v: [(o["id"], o["distance_m"], o["z"][0]) for o in r] for v, r in row.items()})

    grid, cm = costmap()
    v2 = GoalValidator(grid, costmap_fn=lambda: cm, sort="path-binned")
    for tid, start, first, second in (("M1", C1, "information desk", "sofa"), ("M2", C2, "reception desk", "plant")):
        mem = mems["v2.1"]
        f1, _ = shown(mem, {"label": first}, start)
        a_obj = mem.get(f1[0]["id"])
        pose = v2.approach(a_obj, start)
        from_start, _ = shown(mem, {"label": second}, start)
        from_a, _ = shown(mem, {"label": second}, (pose.x, pose.y))
        b_start, b_a = mem.get(from_start[0]["id"]), mem.get(from_a[0]["id"])
        row = {"first": a_obj.id, "first_approach": [pose.x, pose.y], "second_from_instruction": from_start[:3],
               "second_from_first_arrival": from_a[:3],
               "instruction_choice_dist_from_first_m": round(b_start.dist(pose.x, pose.y), 2),
               "committed_choice_dist_from_first_m": round(b_a.dist(pose.x, pose.y), 2)}
        out["M"][tid] = row
        print(tid, a_obj.id, "instr ->", b_start.id, row["instruction_choice_dist_from_first_m"], "| committed ->", b_a.id,
              row["committed_choice_dist_from_first_m"])

    # P1: candidate starts
    mem = mems["v2.1"]
    vr = GoalValidator(grid, costmap_fn=lambda: cm, sort="ring")
    cands = []
    xs = [round(-9.0 + i * a.p1_step, 2) for i in range(int(13 / a.p1_step) + 1)]
    ys = [round(-9.0 + j * a.p1_step, 2) for j in range(int(18 / a.p1_step) + 1)]
    for x in xs:
        for y in ys:
            if cm.cell(x, y) is None or G.cost_at(cm, x, y) != 0:   # free cell, outside inflation
                continue
            objs, _ = shown(mem, {"label": "reception desk"}, (x, y))
            if not objs or not 2.0 <= objs[0]["distance_m"] <= 10.0:
                continue
            o = mem.get(objs[0]["id"])
            try:
                pr, pp = vr.approach(o, (x, y)), v2.approach(o, (x, y))
            except GoalError:
                continue
            lr, lp = G.path_lengths(cm, (x, y), [(pr.x, pr.y), (pp.x, pp.y)])
            if lr is None or lp is None:
                continue
            sep = math.hypot(pr.x - pp.x, pr.y - pp.y)
            if sep >= 1.0 and lr - lp >= 1.0:
                cands.append({"start": [x, y], "object": o.id, "d_obj": objs[0]["distance_m"],
                              "ring": [pr.x, pr.y], "p2": [pp.x, pp.y], "ring_path_m": round(lr, 2),
                              "p2_path_m": round(lp, 2), "sep_m": round(sep, 2)})
    cands.sort(key=lambda r: -(r["ring_path_m"] - r["p2_path_m"]))
    out["P1"] = {"n": len(cands), "by_object": {}, "top": cands[:40]}
    for r in cands:
        out["P1"]["by_object"][r["object"]] = out["P1"]["by_object"].get(r["object"], 0) + 1
    print("P1 candidates", len(cands), out["P1"]["by_object"])
    for r in cands[:15]:
        print(" ", r)
    if a.scratch:
        out["P1_scans"] = p1_with_scans(a.io_dir, a.scratch)
        for r in out["P1_scans"]:
            print(" scan", r["pose"], r["start"], r["object"], r["d_obj"], "ring", r["ring"], "P2", r["path-binned"],
                  "DIFFER" if r["differ"] else "")
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    return 0



def p1_with_scans(io_dir: Path, scratch: Path) -> list[dict]:
    """P1 with recorded 360 deg scans (diag/static_replay/poses.json; the same reconstruction as
    approach_sort_replay.py map B): every recorded pose is a candidate start; nearest reception desk prim (memory
    v2.1); ring vs P2 on static + keepout + that scan."""
    import approach_diag as D
    keep, _ = memory_and_score_filters("v2.1")["memory"]
    mem = SemanticMemory.from_sim_dump(io_dir / "objects.json", exclude_labels=STRUCTURE, include=keep)
    static = Grid.from_map_yaml(D.MAP)
    grid = static.with_keepout(Grid.from_map_yaml(D.KEEPOUT))
    base = D.lethal_base(grid)
    poses = json.loads((ROOT / "experiments/v2.3/diag/static_replay/poses.json").read_text())
    rows = []
    for task, block in poses.items():
        for p in block["poses"]:
            npz = scratch / f"replay/{p['name']}.npz"
            if not npz.exists():
                continue
            gt = p["gt"]
            cm = D.occ_to_grid(base | D.scan_marks(npz, gt, static), static)
            start = (gt["x"], gt["y"])
            objs, _ = shown(mem, {"label": "reception desk"}, start)
            o = mem.get(objs[0]["id"])
            row = {"pose": p["name"], "start": [round(gt["x"], 2), round(gt["y"], 2), round(math.degrees(gt["yaw"]))],
                   "object": o.id, "d_obj": objs[0]["distance_m"]}
            for sort in ("ring", "path-binned"):
                try:
                    q = GoalValidator(grid, costmap_fn=lambda cm=cm: cm, sort=sort).approach(o, start)
                    ln = G.path_lengths(cm, start, [(q.x, q.y)])[0]
                    row[sort] = {"x": q.x, "y": q.y, "path_m": None if ln is None else round(ln, 2)}
                except GoalError as e:
                    row[sort] = {"error": e.code}
            r, b = row["ring"], row["path-binned"]
            row["differ"] = "x" in r and "x" in b and math.hypot(r["x"] - b["x"], r["y"] - b["y"]) >= 1.0
            rows.append(row)
    return rows


if __name__ == "__main__":
    raise SystemExit(main())
