"""Round 16 (user decision 2026-12-16, check (b)): six unused relation tasks, frozen BEFORE check (b) is implemented
and never changed afterwards. Answers by the N/K rule (experiments/tasks/nk_v23_near.py): visible objects of the
target class within 1.5 m box-to-box of a visible reference object, oracle memory v2.1. Each pair (target, reference)
is used in none of N/K, the M3 development set or Gate 1 relations_v2, and from its start find without near shows a
non-answer first while find with near shows an answer first (offline, below). Stdlib.

    python3 experiments/v2.4/checkb/build_rel.py IO/objects.json [--freeze]
"""
from __future__ import annotations

import hashlib
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/tasks")]
from navagent.agent import Agent  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402
from memory_versions import floor_filter  # noqa: E402
from nk_v21 import box_to_box  # noqa: E402

OUT = ROOT / "experiments/tasks/tasks_rel_v24.json"
VERSION = "1.0.0"
C1 = {"x": -3.0, "y": -6.0, "yaw_deg": 180}
C2 = {"x": 2.5, "y": 0.0, "yaw_deg": 0}
C3 = {"x": -2.0, "y": 5.0, "yaw_deg": 180}
TASKS = [
    ("Q1", "帶我去接待櫃台附近的欄杆", "barrier", "reception desk", "附近", C2, "c2"),
    ("Q2", "Take me to the door near the information desk.", "door", "information desk", "near", C1, "c1"),
    ("Q3", "去靠近門口的服務台", "information desk", "door", "靠近", C3, "c3"),
    ("Q4", "Go to the barrier beside the potted plants.", "barrier", "plant", "beside", C3, "c3"),
    ("Q5", "我想坐在盆栽旁的沙發上", "sofa", "plant", "旁的", C1, "c1"),
    ("Q6", "Find the table close to the sofas.", "table", "sofa", "close to", C3, "c3"),
]


def build(objects: Path) -> dict:
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)
    vis = json.loads((ROOT / "experiments/visibility/visibility.json").read_text())["objects"]
    visible = lambda o: vis.get(o.id, {}).get("visible") is True
    objs = list(mem.objects.values())
    out = []
    for tid, instr, Y, X, word, start, sname in TASKS:
        refs = [o for o in objs if o.label == X and visible(o)]
        ans = sorted(o.id for o in objs if o.label == Y and visible(o) and any(box_to_box(o, r) <= 1.5 for r in refs))
        xy = (start["x"], start["y"])
        S = types.SimpleNamespace(memory=mem, toolset="m1n", verified=set())
        _, i1 = Agent._find(S, {"label": Y}, xy)
        _, i2 = Agent._find(S, {"label": Y, "near": X}, xy)
        assert ans and i1[0] not in ans and i2[0] in ans, tid
        out.append({"id": tid, "instruction": instr, "target_class": Y, "start": start, "start_name": sname,
                    "relation": {"target": Y, "reference": X, "word": word}, "answers": ans,
                    "offline_first": {"no_near": i1[0], "near": i2[0]}})
    return {"version": VERSION, "note": "Round 16 check (b) held-out relation set (user decision 2026-12-16). Frozen "
            "before check (b) was implemented; never changed. Answers: N/K rule (visible target within 1.5 m "
            "box-to-box of a visible reference, oracle memory v2.1). Scored by answer id. Not run yet: navigation "
            "probe and any simulation need user approval.", "tasks": out}


if __name__ == "__main__":
    spec = build(Path(sys.argv[1]))
    if "--freeze" in sys.argv:
        OUT.write_text(json.dumps(spec, ensure_ascii=False, indent=1) + "\n")
        h = hashlib.sha256(OUT.read_bytes()).hexdigest()
        OUT.with_suffix(".sha256").write_text(f"{h}  {OUT.name}\n")
        print(h)
    for t in spec["tasks"]:
        print(t["id"], t["instruction"], t["answers"], t["offline_first"])
