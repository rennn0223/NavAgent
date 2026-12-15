"""Round 11 item c (user decision 2026-12-15): recompute, under the final conditions (environment v1.7, oracle memory
v2.1, approach sort path-binned), the S1 speculative target and the S1g gate for every N/K task, exactly as
navagent.agent.Agent._speculate does: candidates = rules.candidates(instruction, memory, ref) (all matched classes,
nearest first), the first with a legal approach pose (GoalValidator.approach on the live global costmap); S1g first
applies rules.gate (G1 one class, G2 no qualifier), then G3. The reference pose is the AMCL estimate after a reset to
the task start (what --find-ref instruction uses). Offline: teleports and clears costmaps like an episode reset, sends
no navigation goal. Not part of any experiment.

    /usr/bin/python3 experiments/v2.3/r11/recompute_s1.py --io IO --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    from memory_versions import floor_filter
    from navagent import rules
    from navagent.goals import GoalError
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    from navagent.ros_backend import RosNav
    from run_m1 import SimIO, make_validator
    spec = json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())
    keep, _ = floor_filter("v2.1")
    memory = SemanticMemory.from_sim_dump(a.io / "objects.json", exclude_labels=STRUCTURE, include=keep)
    nav, sim = RosNav(), SimIO(a.io)
    nav.wait_ready(120)
    out = {"label": "round 11 item c, offline recompute (not an experiment)", "env": "v1.7", "memory": "v2.1 oracle",
           "approach_sort": "path-binned", "tasks": []}
    for t in spec["tasks"]:
        s = t["start"]
        sim.reset(s["x"], s["y"], s["yaw_deg"])
        time.sleep(1.0)
        g = sim.gt()
        nav.set_initial_pose(g["x"], g["y"], g["yaw"])
        time.sleep(3.0)
        nav.clear_costmaps()
        time.sleep(3.0)
        v, _ = make_validator(nav, sort="path-binned")
        ex, ey, _ = nav.pose()
        cands = rules.candidates(t["instruction"], memory, (ex, ey))
        tried, spec_id, pose = [], None, None
        for o in cands:
            try:
                p = v.approach(o, (ex, ey))
                spec_id, pose = o.id, {"x": p.x, "y": p.y}
                tried.append({"id": o.id, "label": o.label, "dist": round(o.dist(ex, ey), 2), "pose": "ok"})
                break
            except GoalError as e:
                tried.append({"id": o.id, "label": o.label, "dist": round(o.dist(ex, ey), 2), "pose": e.code})
        gate = rules.gate(t["instruction"], memory.labels())
        s1g = dict(gate)
        if gate["pass"] and spec_id is None:
            s1g = {**gate, "pass": False, "failed": "G3"}
        row = {"id": t["id"], "instruction": t["instruction"], "start": t["start_name"], "ref_est": [round(ex, 3), round(ey, 3)],
               "classes": rules.match_classes(t["instruction"], set(memory.labels())),
               "s1_spec": spec_id, "s1_spec_pose": pose, "s1_spec_in_answers": spec_id in t["answers"],
               "tasks_nk_s1_guess": t.get("s1_guess"), "same_as_file": spec_id == t.get("s1_guess"),
               "candidates_tried": tried, "s1g_gate": s1g, "answers": t["answers"]}
        out["tasks"].append(row)
        print(json.dumps({k: row[k] for k in ("id", "classes", "s1_spec", "tasks_nk_s1_guess", "same_as_file",
                                              "s1_spec_in_answers")}, ensure_ascii=False), json.dumps(s1g), flush=True)
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    import os
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
