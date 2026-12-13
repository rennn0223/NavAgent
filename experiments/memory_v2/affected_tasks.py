"""Tasks whose answers or find results change under oracle memory v2 (user request 2026-12-13: list only; the
user decides whether to drop, re-answer or keep). Stdlib; no ROS (approach poses are not checked here).

For each task (L1 tasks_m1, M3 dev tasks_m3, draft N1-N4/K1):
  answers   v1 / v2  (L1: objects of target_class; M3: run_m3.step_targets semantics; draft: the listed ids)
  find      top 5 per queried class from the start, v1 / v2
  S1 guess  first 3 rule-baseline candidates (navagent/rules.py), v1 / v2

    python3 experiments/memory_v2/affected_tasks.py IO/objects.json [v2.1|v2]
(v2.1 writes affected_tasks_v2.1.json; v2, superseded, writes affected_tasks.json. The "v2" key in the output is
the chosen floor version.)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "tasks"))
from navagent import rules  # noqa: E402
from navagent import floors, floors_v21  # noqa: E402
from navagent.labels import STRUCTURE  # noqa: E402
from navagent.memory import MemoryObject, SemanticMemory  # noqa: E402
from approach_check import STARTS, TASKS as DRAFT  # noqa: E402

HERE = Path(__file__).resolve().parent


def step_targets(step, truth):   # same as experiments/nav2_agent/run_m3.step_targets
    if "classes" in step:
        return [o for o in truth if o.label in step["classes"]]
    rel = step["relation"]
    refs = [o for o in truth if o.label == rel["of"]]
    return [o for o in truth if o.label == rel["label"] and
            any(min(o.dist(*r.center), r.dist(*o.center)) <= rel["within_m"] for r in refs)]


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    src = Path(argv[0])
    ver = argv[1] if len(argv) > 1 else "v2.1"
    on_robot_floor = {"v2": floors.on_robot_floor, "v2.1": floors_v21.on_robot_floor}[ver]
    dump = json.loads(src.read_text())
    z = {o["id"]: o["z"] for o in dump["objects"]}
    truth = {"v1": [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]]}
    truth["v2"] = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth") for o in dump["objects"]
                   if on_robot_floor(o["z"])]       # per entry: objects.json has duplicate ids (2026-12-13 fix)
    mem = {"v1": SemanticMemory.from_sim_dump(src, exclude_labels=STRUCTURE),
           "v2": SemanticMemory.from_sim_dump(src, exclude_labels=STRUCTURE, include=lambda o: on_robot_floor(o["z"]))}
    labels = set(mem["v1"].labels())

    tasks = []
    for f, kind in (("tasks_m1.json", "L1"), ("tasks_m3.json", "M3 dev")):
        for t in json.loads((ROOT / "experiments" / "nav2_agent" / f).read_text())["tasks"]:
            st = (t["start"]["x"], t["start"]["y"])
            if "target_class" in t:
                ans = {v: sorted({o.id for o in truth[v] if o.label == t["target_class"]}) for v in truth}
                classes = [t["target_class"]]
            else:
                ans = {v: [sorted({o.id for o in step_targets(s, truth[v])}) for s in t["steps"]] for v in truth}
                classes = sorted({c for s in t["steps"] for c in s.get("classes", [])}
                                 | {s["relation"][k] for s in t["steps"] if "relation" in s for k in ("label", "of")})
            tasks.append((kind, t["id"], t["instruction"], st, ans, classes))
    for tid, text, s, answers, _guess in DRAFT:
        ans = {v: sorted(i for i in answers if any(o.id == i for o in truth[v])) for v in truth}
        tasks.append(("draft", tid, text, STARTS[s], ans, rules.match_classes(text, labels)))

    out = []
    for kind, tid, text, st, ans, classes in tasks:
        find = {c: {v: [o.id for o in mem[v].find(c, st)] for v in mem} for c in classes}
        s1 = {v: [o.id for o in rules.candidates(text, mem[v], st)][:3] for v in mem}
        empty = (not ans["v2"]) if not ans["v2"] or isinstance(ans["v2"][0], str) else any(not a for a in ans["v2"])
        out.append({"set": kind, "task": tid, "instruction": text, "answers": ans,
                    "answers_changed": ans["v1"] != ans["v2"], "no_answer_v2": empty,
                    "find_top5": find, "find_changed": any(f["v1"] != f["v2"] for f in find.values()),
                    "s1_first3": s1, "s1_guess_changed": s1["v1"][:1] != s1["v2"][:1],
                    "lower_floor_in_v1": sorted({i for f in find.values() for i in f["v1"]} - {o.id for o in truth["v2"]})})
    (HERE / ("affected_tasks.json" if ver == "v2" else f"affected_tasks_{ver}.json")).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for r in out:
        flag = [k for k in ("answers_changed", "no_answer_v2", "find_changed", "s1_guess_changed") if r[k]]
        print(r["set"], r["task"], flag or "-")
    n_ex = len(truth["v1"]) - len(truth["v2"])
    print("excluded truth", n_ex, "memory", len(mem["v1"].objects) - len(mem["v2"].objects))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
