"""Round-21 analysis of the bank12b segment (stdlib). Reuses the round-20 episode reader and checks the predictions in
PREDICTIONS_v25_bank12b.md (C1-C6, C3a). Truth is used only through the runner's own scoring fields (NTB-6).

    /usr/bin/python3 experiments/v2.5/night/analyze_r21.py RUN_ROOT OUT_DIR
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_r20 as a20  # noqa: E402

G4 = ("SIS1g", "SIS0", "A", "AS0")
SI = ("SIS1g", "SIS0")
MULTI = ("A", "AS0")
UNANSWERABLE = {"B1390", "B1412"}
NEAR_OTHER = ("B0516", "B0918")
NO_NEAR_OTHER = ("B0579", "B0377")
ASK_TASK = "B1317"
PAIRS = (("A", "SIS1g"), ("AS0", "SIS0"))
med = a20.med


def _fail(R, tasks):
    x = [r for r in R if r["task"] in tasks]
    return [sum(not r["success"] for r in x), len(x)]


def bank12b(R: list[dict]) -> dict:
    ans = [r for r in R if r["task"] not in UNANSWERABLE]
    una = [r for r in R if r["task"] in UNANSWERABLE]
    succ = {g: sum(r["success"] for r in ans if r["group"] == g) for g in G4}
    c1_hit = (all(succ[g] >= succ["A"] - 2 for g in SI) and all(succ[g] >= 22 for g in SI)
              and all(succ[g] >= 19 for g in MULTI))

    no_goal = {g: sum(1 for r in una if r["group"] == g and not r["sent_any_goal"]
                      and r["status"] in ("NOT_FOUND", "ASKED", "GAVE_UP")) for g in G4}
    first_call = {g: sum(1 for r in una if r["group"] == g and not r["sent_any_goal"] and r["turns"] == 1
                         and not r["fallback"] and r["status"] == "NOT_FOUND") for g in SI}
    c2_hit = all(first_call[g] >= 5 for g in SI) and all(no_goal[g] >= 4 for g in MULTI)

    key = {(r["group"], r["task"], r["rep"]): r for r in R}
    same = {}
    per_task_same = {}
    for g in ("SIS1g", "SIS0", "A"):
        n = d = 0
        for r in R:
            if r["group"] != g:
                continue
            b = key.get(("AS0", r["task"], r["rep"]))
            if b is None:
                continue
            eq = r["goals"] == b["goals"]
            cell = per_task_same.setdefault(r["task"], {}).setdefault(g, [0, 0])
            cell[0] += eq
            cell[1] += 1
            if r["task"] not in UNANSWERABLE:
                n += eq
                d += 1
        same[g] = [n, d]
    c3_hit = same["A"][0] >= 27 and all(same[g][0] >= 24 for g in SI)
    c3a_fail = []
    for t, cells in sorted(per_task_same.items()):
        for g, (n, d) in cells.items():
            if t == ASK_TASK:
                if g in SI and n > 1:
                    c3a_fail.append(f"{t}/{g} {n}/{d}")
            elif 3 * n < 2 * d:
                c3a_fail.append(f"{t}/{g} {n}/{d}")

    fo, no = _fail(R, NEAR_OTHER)
    fc, nc = _fail(R, NO_NEAR_OTHER)
    c4_hit = bool(no and nc and fo / no > fc / nc)

    wait = {g: med([r["post_arrival_wait_s"] for r in R if r["group"] == g]) for g in G4}
    c5_hit = all(wait[g] is not None and wait[g] <= 1 for g in SI) and all(
        wait[g] is not None and wait[g] >= 2 for g in MULTI)

    asked_vs_goal = []
    for m, s in PAIRS:
        for r in R:
            if r["group"] != m or r["status"] != "ASKED":
                continue
            p = key.get((s, r["task"], r["rep"]))
            if p is not None and p["sent_any_goal"]:
                asked_vs_goal.append(f"{r['task']}/rep{r['rep']}/{m}-{s}")
    n_ask = sum(1 for x in asked_vs_goal if x.startswith(ASK_TASK + "/"))
    c6_hit = 5 <= len(asked_vs_goal) <= 8 and n_ask >= 5

    per_task = {}
    for r in sorted(R, key=lambda r: (r["task"], r["group"], r["rep"])):
        per_task.setdefault(r["task"], {}).setdefault(r["group"], []).append(
            {"rep": r["rep"], "status": r["status"], "success": r["success"], "fallback": r["fallback"],
             "goals": r["goals"], "no_approach": r["no_approach"], "contact": r["contact_class"],
             "sim_s": r["episode_sim_s"], "wall_s": r["wall_s"], "turns": r["turns"]})
    return {
        "C1": {"answerable_success_of_30": succ, "hit": c1_hit},
        "C2": {"si_refused_first_call_no_drive_of_6": first_call, "ended_without_goal_of_6": no_goal, "hit": c2_hit},
        "C3": {"same_goal_sequence_vs_AS0_answerable": same, "hit": c3_hit},
        "C3a": {"per_task_same_vs_AS0": per_task_same, "violations": c3a_fail, "hit": not c3a_fail},
        "C4": {"fail_near_other": [fo, no], "fail_no_near_other": [fc, nc], "hit": c4_hit},
        "C5": {"median_post_arrival_wait_s": wait, "hit": c5_hit},
        "C6": {"multi_asked_while_si_sent_goal": asked_vs_goal, "count": len(asked_vs_goal),
               "B1317": n_ask, "hit": c6_hit},
        "median_sim_s": {g: med([r["episode_sim_s"] for r in R if r["group"] == g]) for g in G4},
        "median_wall_s": {g: med([r["wall_s"] for r in R if r["group"] == g]) for g in G4},
        "fallbacks": {g: [f"{r['task']}/rep{r['rep']}:{r['fallback']}" for r in R if r["group"] == g and r["fallback"]]
                      for g in G4},
        "stuck_episodes": {g: sum(1 for r in R if r["group"] == g and r["status"] == "STUCK") for g in G4},
        "no_approach_episodes": {g: sum(1 for r in R if r["group"] == g and r["no_approach"]) for g in G4},
        "contact_episodes": {g: sum(1 for r in R if r["group"] == g and r["contact_class"] == "contact") for g in G4},
        "episodes": {g: sum(1 for r in R if r["group"] == g) for g in G4},
        "per_task": per_task,
    }


def main(argv=None) -> int:
    root, out = (argv or sys.argv[1:])[:2]
    R = a20.rows(Path(root))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    skip = ("latencies_s",)
    with (out / "r21_bank12b_episodes.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[k for k in R[0] if k not in skip] if R else ["none"])
        w.writeheader()
        for r in R:
            w.writerow({k: (json.dumps(v) if isinstance(v, list) else v) for k, v in r.items() if k not in skip})
    t = {"n": len(R)}
    t.update(bank12b(R))
    (out / "r21_bank12b_tables.json").write_text(json.dumps(t, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: v for k, v in t.items() if k not in ("per_task", "C3a")}, ensure_ascii=False)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
