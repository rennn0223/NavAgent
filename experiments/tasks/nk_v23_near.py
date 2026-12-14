"""PROPOSAL_v2.3 section b (user request 2026-12-14 round 2, item 4b): N/K tasks under v2.1 memory with the proposed
m1 + near tool set. Answers: visible Y within 1.5 m box-to-box of a visible X (user decision 2026-12-14). S1 target:
rule baseline (unchanged). S0's expected choice with find(label=Y, near=X): the agent's own m3 near ranking
(navagent/agent.py Agent._find: candidates within NEAR_M of any reference, centre-to-box, sorted by that distance),
reproduced here for NEAR_M = 2.5 (the m3 value) and 1.5 (the answer threshold). Two readings of what the LLM picks:
the first listed, or the smallest displayed distance_m (find-order experiment: shown distances -> minimum).
Stdlib; objects.json is the oracle memory. Lists only.

    python3 experiments/tasks/nk_v23_near.py IO/objects.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
sys.path.insert(0, str(Path(__file__).parent))
from navagent import rules  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402
from memory_versions import floor_filter  # noqa: E402
from approach_check import STARTS, TASKS  # noqa: E402
from nk_v21 import REL, WITHIN, box_to_box  # noqa: E402


def near_list(mem, Y, X, xy, near_m):
    refs = mem.find(X, xy, limit=10_000)
    cands = mem.find(Y, xy, limit=10_000)
    rd = {o.id: min(min(o.dist(*r.center), r.dist(*o.center)) for r in refs if r.id != o.id) for o in cands}
    out = sorted((o for o in cands if rd[o.id] <= near_m), key=lambda o: (rd[o.id], o.id))[:5]
    return [{"id": o.id, "distance_m": round(o.dist(*xy), 1), f"distance_from_{X}_m": round(rd[o.id], 1)} for o in out]


def main(objects):
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(Path(objects), exclude_labels=STRUCTURE, include=keep)
    vis = json.loads((ROOT / "experiments/visibility/visibility.json").read_text())["objects"]
    objs = list(mem.objects.values())
    visible = lambda o: vis.get(o.id, {}).get("visible") is True
    rows = []
    for tid, instr, start, _, _ in TASKS:
        xy = STARTS[start]
        Y, X = REL[tid]
        refs = [o for o in objs if o.label == X and visible(o)]
        ans = sorted(o.id for o in objs if o.label == Y and visible(o) and any(box_to_box(o, r) <= WITHIN for r in refs))
        s1 = rules.candidates(instr, mem, xy)[0].id
        row = {"task": tid, "instruction": instr, "start": start, "answers": ans, "S1_target": s1, "S1_in_answers": s1 in ans,
               "class": "K" if s1 in ans else "N"}
        for nm in (2.5, 1.5):
            lst = near_list(mem, Y, X, xy, nm)
            first = lst[0]["id"] if lst else None
            mind = min(lst, key=lambda o: o["distance_m"])["id"] if lst else None
            row[f"near_{nm}"] = {"list": lst, "first": first, "first_in_answers": first in ans,
                                 "min_distance": mind, "min_distance_in_answers": mind in ans}
        rows.append(row)
    dest = Path(__file__).with_name("nk_v23_near.json")
    dest.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    for r in rows:
        print(r["task"], r["start"], "ans", r["answers"], "S1", r["S1_target"], r["class"])
        for nm in (2.5, 1.5):
            n = r[f"near_{nm}"]
            print(f"   near {nm}: first {n['first']} ({n['first_in_answers']}), min-dist {n['min_distance']} ({n['min_distance_in_answers']})",
                  [(o["id"], o["distance_m"], list(o.values())[2]) for o in n["list"]])


if __name__ == "__main__":
    main(sys.argv[1])
