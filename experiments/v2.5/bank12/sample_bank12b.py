"""Bank-12b sample (round 21 item 2; user approval 2026-12-18). Committed before the sample is drawn.

Same rule as sample_bank12.py (round 20) with exactly these changes:
  - new seed SEED = 20261218;
  - the 12 items of the first sample (tasks_bank12_v25.json 1.0.0) are not eligible;
  - an answerable item is eligible only if the offline approach check passes for its target AND for at least one
    object of its answer set:
      target     = the task's find_first (the object the program's find ranks first from the start);
      answer set = the task's "answers" (rel), or every memory-v2.1 object whose label is the target class
                   (class, kw_norel: the class rule);
      check      = navagent.goals.GoalValidator.approach(obj, start) returns a pose (no NO_APPROACH and no
                   NOT_REACHABLE), the same function the runner calls at go_to, on the offline costmap of
                   experiments/v2.3/diag/approach_diag.py (static map office_v1.3 + keepout v1.1, inflation as Nav2's
                   InflationLayer; no scan marks). Inference: approximates the live global costmap.
    Unanswerable items have no target; the check does not apply to them.
  No other condition (no distance limit, doors not avoided).
Strata unchanged: class 4, rel 4, kw_norel 2, unanswerable 2; half zh, half en; starts c1, c2, c3, b1, b2 each at
least once; distinct instructions; SM_Plant10 / SM_Plant15 excluded. Draw as in sample_bank12.py (per kind and
language shuffle the eligible items with random.Random(SEED), take the first k, repeat until the start rule holds).

    /usr/bin/python3 experiments/v2.5/bank12/sample_bank12b.py OBJECTS_JSON OUT_TASKS.json [--check-only IDS]
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(ROOT / "experiments/v2.3/diag"),
                str(Path(__file__).resolve().parent)]
import sample_bank12 as S  # noqa: E402

SEED = 20261218
VERSION = "1.0.0"
FIRST = ROOT / "experiments/tasks/tasks_bank12_v25.json"
FIRST_SHA = "562dde21c34674ce08ed423399942ba5f03e6a2971c1bdbeb4c297611975d872"


def answer_set(t: dict, memory) -> list[str]:
    if t.get("answers"):
        return list(t["answers"])
    return [o.id for o in memory.objects.values() if o.label == t["target_class"]]


def check(t: dict, memory, validator) -> dict:
    """Offline approach check of one task: {"target": ok|error, "answers_ok": [...], "pass": bool}."""
    from navagent.goals import GoalError
    xy = (t["start"]["x"], t["start"]["y"])

    def one(oid):
        obj = memory.get(oid)
        if obj is None:
            return "NOT_IN_MEMORY"
        try:
            validator.approach(obj, xy)
            return "ok"
        except GoalError as e:
            return str(e)
    tgt = one(t["find_first"])
    ok = []
    for oid in answer_set(t, memory):
        if oid == t["find_first"] and tgt == "ok":
            ok.append(oid)
            break
        if one(oid) == "ok":
            ok.append(oid)
            break
    return {"target": tgt, "answer_ok": ok, "pass": tgt == "ok" and bool(ok)}


def eligible(t: dict, first_ids: set, passed: dict) -> bool:
    if not S.eligible(t) or t["id"] in first_ids:
        return False
    return t["kind"] == "unanswerable" or passed.get(t["id"], False)


def draw(pool: list[dict], seed: int = SEED, max_attempts: int = 1000):
    return S.draw(pool, seed, max_attempts)


def build(objects_json: Path):
    from approach_diag import KEEPOUT, MAP, lethal_base, occ_to_grid
    from memory_versions import memory_and_score_filters
    from navagent.goals import GoalValidator
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    from navagent.occupancy import Grid
    keep, _ = memory_and_score_filters("v2.1")["memory"]
    mem = SemanticMemory.from_sim_dump(objects_json, exclude_labels=STRUCTURE, include=keep)
    static = Grid.from_map_yaml(MAP)
    grid = static.with_keepout(Grid.from_map_yaml(KEEPOUT))
    cm = occ_to_grid(lethal_base(grid), static)
    return mem, GoalValidator(grid, costmap_fn=lambda: cm)


def main(argv=None) -> int:
    a = argv or sys.argv[1:]
    objects_json, out = Path(a[0]), Path(a[1])
    raw = S.SRC.read_bytes()
    if hashlib.sha256(raw).hexdigest() != S.SRC_SHA:
        raise SystemExit("source test set changed")
    first_raw = FIRST.read_bytes()
    if hashlib.sha256(first_raw).hexdigest() != FIRST_SHA:
        raise SystemExit("first sample changed")
    first_ids = {t["id"] for t in json.loads(first_raw)["tasks"]}
    doc = json.loads(raw)
    mem, val = build(objects_json)
    if "--check-only" in a:
        ids = a[a.index("--check-only") + 1].split(",")
        src = {t["id"]: t for t in doc["tasks"]}
        for i in ids:
            print(i, json.dumps(check(src[i], mem, val)))
        return 0
    cand = [t for t in doc["tasks"] if S.eligible(t) and t["id"] not in first_ids and t["kind"] != "unanswerable"]
    results = {t["id"]: check(t, mem, val) for t in cand}
    passed = {i: r["pass"] for i, r in results.items()}
    pool = [t for t in doc["tasks"] if eligible(t, first_ids, passed)]
    pick, attempt = draw(pool)
    tasks = []
    for t in pick:
        t = dict(t)
        if t["kind"] == "unanswerable":
            t["unanswerable"] = True
        else:
            t["approach_check"] = results[t["id"]]
        tasks.append(t)
    res = {"version": VERSION, "part": "bank12b", "defaults": doc["defaults"],
           "note": "v2.5 simulation part 2, second sample (round 21). Drawn by experiments/v2.5/bank12/"
                   "sample_bank12b.py; frozen, do not edit (new version).",
           "source": {"file": "tasks_bank_v25_test.json", "version": doc["version"], "sha256": S.SRC_SHA,
                      "objects_json_sha256": hashlib.sha256(objects_json.read_bytes()).hexdigest()},
           "sample": {"seed": SEED, "attempt": attempt, "quota": S.QUOTA, "starts": list(S.STARTS),
                      "excluded_objects": sorted(S.UNREACHABLE), "excluded_first_sample": sorted(first_ids),
                      "approach_check": {"candidates": len(results), "passed": sum(passed.values())}},
           "tasks": tasks}
    text = json.dumps(res, ensure_ascii=False, indent=1) + "\n"
    out.write_text(text)
    out.with_suffix(".sha256").write_text(f"{hashlib.sha256(text.encode()).hexdigest()}  {out.name}\n")
    print(json.dumps(res["sample"]["approach_check"]))
    for t in tasks:
        print(t["id"], t["kind"], t["lang"], t["start_name"], t["instruction"], t.get("approach_check", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
