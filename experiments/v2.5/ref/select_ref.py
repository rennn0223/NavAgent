"""Round 19 part 2 (user decision 2026-12-17): select the fixed-reference task set tasks_ref_v25.json 1.0.0 from the
13 candidates whose find first result switches on Nav2's planned path (round 18 part 4,
experiments/v2.4/findref_search/results/candidates_nav2.json). Rule written and committed before it is run:

1. Keep the rows with a switch on the Nav2 path (nav2_switch not null).
2. Per class keep the row whose switched-to object ("first_there") is farthest from the instruction pose (box
   distance, memory v2.1; user: 「換過去的物件離得最遠」). Ties: earlier switch on the Nav2 path, then start (x, y).
3. Order the classes by that distance, largest first; take the first 4 classes (fewer if fewer classes exist).
Task fields: instruction 「帶我去<class name>」 (one class, no relation word: the S1g gate passes; checked), start
yaw = heading of the first 0.5 m of the Nav2 path (the robot faces its route), answers = [find's first result at the
instruction pose] (answer-id scoring), success radius 1.0 m, memory v2.1.
Validity step added after the first run (round 19 deviation, recorded): the first run selected FR1 「帶我去門」 whose
answer BP_ToiletDoor_511 has no legal approach pose (GoalValidator path-binned on the static map + keepout:
NO_APPROACH), so the task cannot succeed. A selected task whose answer has no legal approach pose is listed under
"excluded" with the reason and is NOT replaced (replacing it would be a choice made after seeing the result).

    /usr/bin/python3 experiments/v2.5/ref/select_ref.py OBJECTS_JSON
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
CAND = ROOT / "experiments/v2.4/findref_search/results/candidates_nav2.json"
OUT = ROOT / "experiments/tasks/tasks_ref_v25.json"
NAME_ZH = {"sofa": "沙發", "plant": "盆栽", "door": "門", "barrier": "欄杆", "table": "桌子", "chair": "椅子",
           "cabinet": "櫃子", "reception desk": "接待櫃台", "information desk": "資訊服務台", "desk": "書桌",
           "shelf": "架子", "water cooler": "飲水機"}
N_CLASSES = 4


def select(rows, mem):
    best = {}
    for r in rows:
        if not r.get("nav2_switch"):
            continue
        sw = r["nav2_switch"]
        d = mem.get(sw["first_there"]).dist(*r["start"])
        key = (-d, sw["along_m"], tuple(r["start"]))
        if r["class"] not in best or key < best[r["class"]][0]:
            best[r["class"]] = (key, r, d)
    ranked = sorted(best.values(), key=lambda v: v[0])
    return [(r, d) for _, r, d in ranked[:N_CLASSES]]


def heading(path):
    x0, y0 = path[0]
    for x, y in path[1:]:
        if math.hypot(x - x0, y - y0) >= 0.5:
            return round(math.degrees(math.atan2(y - y0, x - x0)))
    x, y = path[-1]
    return round(math.degrees(math.atan2(y - y0, x - x0)))


def main(argv=None) -> int:
    args = argv or sys.argv[1:]
    from memory_versions import floor_filter
    from navagent import rules
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(Path(args[0]), exclude_labels=STRUCTURE, include=keep)
    rows = json.loads(CAND.read_text())["rows"]
    sys.path.insert(0, str(ROOT / "experiments/v2.4/supp"))
    import supp_offline as SO
    from navagent.goals import GoalError, GoalValidator
    grid, cm = SO.costmap()
    val = GoalValidator(grid, costmap_fn=lambda: cm, sort="path-binned")
    tasks, excluded = [], []
    for i, (r, d) in enumerate(select(rows, mem), 1):
        instr = f"帶我去{NAME_ZH[r['class']]}"
        g = rules.gate(instr, set(mem.labels()))
        assert g["pass"], (instr, g)
        a, b = mem.get(r["first_at_instruction"]), mem.get(r["nav2_switch"]["first_there"])
        task = {
            "id": f"FR{i}", "instruction": instr, "target_class": r["class"],
            "start": {"x": r["start"][0], "y": r["start"][1], "yaw_deg": heading(r["nav2_path"])},
            "start_name": f"fr{i}", "answers": [a.id],
            "switch": {"object": b.id, "along_nav2_path_m": r["nav2_switch"]["along_m"],
                       "at": r["nav2_switch"]["at"]},
            "expect": (f"find first at the instruction pose: {a.id} ({a.dist(*r['start']):.2f} m); on the way to it "
                       f"(Nav2 path, {r['nav2_switch']['along_m']} m) find first becomes {b.id} ({d:.2f} m from the "
                       f"start); objects {math.dist(a.center[:2], b.center[:2]):.1f} m apart"),
            "spec_target": r["spec_target"], "nav2_path_m": r["nav2_path_m"], "group": "ref"}
        try:
            val.approach(a, tuple(r["start"]))
        except GoalError as e:
            excluded.append({"task": task, "reason": f"answer {a.id} has no legal approach pose ({e.code}); not replaced"})
            continue
        tasks.append(task)
    spec = {"version": "1.0.0",
            "note": ("v2.5 fixed-reference task set (user decision 2026-12-17 round 19 part 2). Selected by "
                     "experiments/v2.5/ref/select_ref.py from the Nav2-checked candidates of round 18 part 4. "
                     "Scored by answer id: the answer is find's first result at the instruction pose. Limitation: "
                     "at every start the two objects are nearly equidistant (a switch soon after leaving needs a "
                     "near tie). Selected tasks whose answer has no legal approach pose are under \"excluded\", not replaced "
                     "(round 19 deviation). Do not edit; make a new version."),
            "defaults": {"success_radius_m": 1.0, "max_turns": 20, "memory_version": "v2.1"},
            "tasks": tasks, "excluded": excluded}
    text = json.dumps(spec, ensure_ascii=False, indent=2) + "\n"
    OUT.write_text(text)
    h = hashlib.sha256(text.encode()).hexdigest()
    OUT.with_suffix(".sha256").write_text(f"{h}  experiments/tasks/{OUT.name}\n")
    print(len(tasks), "tasks", h, "excluded", [x["task"]["id"] for x in excluded])
    for t in tasks:
        print(t["id"], t["instruction"], t["start"], t["answers"], "->", t["switch"]["object"], t["expect"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
