"""N/K draft tasks recomputed under oracle memory v2.1 (user request 2026-12-14, item 1a/1b). Stdlib; uses
objects.json (truth = the oracle memory, as in the oracle condition) and the frozen visibility labels
(experiments/visibility/visibility.json). Lists, changes nothing.

Per task (DRAFT.md N1-N4, K1):
  S1 target   first rule-baseline candidate (navagent/rules.py) from the start, v2.1 memory (approach legality is
              not re-checked here; DRAFT.md section 4 found all of them legal)
  answers     Y objects within 1.5 m of some X object, X and Y both visible (visibility.json) and on the v2.1 floor,
              under two distance definitions that the draft mixes: "centre_to_box" (run_m3.step_targets, the dev-set
              relation scoring the draft says it uses) and "box_to_box" (the draft's wording 外框距離); also listed
              without the visibility filter. The N/K class is given for both.
  class       N if the S1 target is not an answer, K otherwise
  S0 (m1)     find(Y) from the start (what the m1 tools show: id, label, distance from the robot only), and the
              two-step route find(X) -> go_to nearest X -> find(Y) from that X's centre

    python3 experiments/tasks/nk_v21.py IO/objects.json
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
from navagent.memory import MemoryObject, SemanticMemory  # noqa: E402
from memory_versions import floor_filter  # noqa: E402
from approach_check import STARTS, TASKS  # noqa: E402

REL = {"N1": ("sofa", "table"), "N2": ("plant", "table"), "N3": ("sofa", "table"), "N4": ("plant", "barrier"),
       "K1": ("plant", "barrier")}     # (Y = target class, X = reference class), DRAFT.md
WITHIN = 1.5


def box_to_box(a, b):
    """Gap between the two axis-aligned XY boxes (0 if they overlap)."""
    (ax0, ay0), (ax1, ay1) = a.box[:2], a.box[2:4]
    (bx0, by0), (bx1, by1) = b.box[:2], b.box[2:4]
    dx = max(0.0, bx0 - ax1, ax0 - bx1)
    dy = max(0.0, by0 - ay1, ay0 - by1)
    return (dx * dx + dy * dy) ** 0.5


def main(objects):
    keep, rule = floor_filter("v2.1")
    dump = json.loads(Path(objects).read_text())
    vis = json.loads((ROOT / "experiments/visibility/visibility.json").read_text())["objects"]
    objs = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]
            if o["label"] not in STRUCTURE and keep(o)]
    mem = SemanticMemory.from_sim_dump(Path(objects), exclude_labels=STRUCTURE, include=keep)
    out = []
    for tid, instr, start, draft_ans, draft_guess in TASKS:
        x0, y0 = STARTS[start]
        Y, X = REL[tid]

        def answers(visible_only, metric="centre_to_box"):
            ok = (lambda o: vis.get(o.id, {}).get("visible") is True) if visible_only else (lambda o: True)
            refs = [o for o in objs if o.label == X and ok(o)]
            d = (lambda o, r: min(o.dist(*r.center), r.dist(*o.center))) if metric == "centre_to_box" else box_to_box
            return sorted(o.id for o in objs if o.label == Y and ok(o) and any(d(o, r) <= WITHIN for r in refs))
        ans, ans_all, ans_bb = answers(True), answers(False), answers(True, "box_to_box")
        cands = rules.candidates(instr, mem, (x0, y0))
        s1 = cands[0] if cands else None
        fy = mem.find(Y, (x0, y0), limit=5)
        fx = mem.find(X, (x0, y0), limit=5)
        two = mem.find(Y, fx[0].center, limit=3) if fx else []
        near_ans = min((o.dist(x0, y0) for o in objs if o.id in ans), default=None)
        out.append({
            "task": tid, "instruction": instr, "start": start,
            "S1_target": {"v2.1": s1.id if s1 else None, "draft": draft_guess, "same": (s1.id if s1 else None) == draft_guess,
                          "visible": None if s1 is None else vis.get(s1.id, {}).get("visible"),
                          "dist_m": None if s1 is None else round(s1.dist(x0, y0), 1), "first3": [o.id for o in cands[:3]]},
            "answers": {"v2.1_visible": ans, "draft": sorted(draft_ans), "same": ans == sorted(draft_ans),
                        "v2.1_without_visibility_filter": ans_all, "v2.1_visible_box_to_box": ans_bb,
                        "box_to_box_same_as_draft": ans_bb == sorted(draft_ans), "nearest_answer_dist_m": None if near_ans is None else round(near_ans, 1)},
            "class": {"v2.1": "K" if s1 and s1.id in ans else "N", "v2.1_box_to_box": "K" if s1 and s1.id in ans_bb else "N",
                      "draft": tid[0]},
            "S0_m1": {"find_Y_from_start": [{"id": o.id, "distance_m": round(o.dist(x0, y0), 1), "answer": o.id in ans,
                                             "visible": vis.get(o.id, {}).get("visible")} for o in fy],
                      "find_X_from_start": [{"id": o.id, "distance_m": round(o.dist(x0, y0), 1),
                                             "visible": vis.get(o.id, {}).get("visible")} for o in fx],
                      "two_step_find_Y_from_nearest_X": [{"id": o.id, "answer": o.id in ans} for o in two]}})
    dest = Path(__file__).with_name("nk_v21.json")
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    for r in out:
        print(r["task"], r["start"], "S1", r["S1_target"]["v2.1"], "(draft", r["S1_target"]["draft"] + ")", r["S1_target"]["dist_m"],
              "| ans", r["answers"]["v2.1_visible"], "same" if r["answers"]["same"] else "DIFF", "| all", r["answers"]["v2.1_without_visibility_filter"],
              "| bb", r["answers"]["v2.1_visible_box_to_box"], "| class", r["class"]["v2.1"], r["class"]["v2.1_box_to_box"], "| nearest ans", r["answers"]["nearest_answer_dist_m"])
        print("    findY", [(o["id"], o["distance_m"], o["answer"], o["visible"]) for o in r["S0_m1"]["find_Y_from_start"]])
        print("    findX", [(o["id"], o["distance_m"], o["visible"]) for o in r["S0_m1"]["find_X_from_start"]])
        print("    two-step", r["S0_m1"]["two_step_find_Y_from_nearest_X"])


if __name__ == "__main__":
    main(sys.argv[1])
