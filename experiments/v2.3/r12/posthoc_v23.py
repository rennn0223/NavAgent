"""事後分析 of the v2.3 formal round (user request 2026-12-16 round 13, report items a-d); not predicted.

    python3 experiments/v2.3/r12/posthoc_v23.py OBJECTS_JSON RUNS/v23 RESULTS/v23.json --out OUT.json

a. N/K per task x group x L (3 episodes each): medians of episode time, blocking share, turns; retarget count; first go_to
   and speculative goal counts.
b. Cost of a wrong guess: per task, paired episode-time difference S1 - S0 and S1g - S0 (same L, same rep), all 9 tasks.
c. K1: the S1 candidate ranking (rules.candidates: straight-line distance from the instruction pose, all matched
   classes) vs the find(plant, near=barrier) output the LLM saw (distance from the barrier).
d. Main 4 tasks: paired time saving S0 - S1 and S0 - S1g per L.
Simulator truth is not used here.
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments/v2.2"))
sys.path.insert(0, str(ROOT / "experiments/nav2_agent"))
GROUPS = ("S0", "S1-v2.2", "S1g-v2.2")
NK = ("N1", "N3", "N4", "K1")
MAIN4 = ("sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3")


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 3) if v else None


def nk_table(E):
    out = []
    for t in NK:
        for g in GROUPS:
            for L in (1.0, 2.0, 4.0, 8.0):
                rs = [r for r in E if r["task"] == t and r["group"] == g and r["L"] == L]
                out.append({"task": t, "group": g, "L": L, "n": len(rs), "success": sum(r["success"] for r in rs),
                            "time_med": med(r["episode_sim_s"] for r in rs), "blocking_med": med(r["blocking"] for r in rs),
                            "turns_med": med(r["turns"] for r in rs), "retargets": sum(r["retargets"] or 0 for r in rs),
                            "first_go_to": dict(Counter(r["first_go_to"] for r in rs)),
                            "spec_goal": dict(Counter(r["spec_goal"] for r in rs))})
    return out


def paired(E, tasks, by_L=False):
    idx = {(r["group"], r["task"], r["L"], r["rep"]): r for r in E}
    out = {}
    for t in tasks:
        for g in ("S1-v2.2", "S1g-v2.2"):
            d = defaultdict(list)
            for (gg, tt, L, rep), r in idx.items():
                if gg != "S0" or tt != t:
                    continue
                o = idx.get((g, t, L, rep))
                if o and r["episode_sim_s"] is not None and o["episode_sim_s"] is not None:
                    d[L if by_L else "all"].append(round(o["episode_sim_s"] - r["episode_sim_s"], 2))
            for k, v in sorted(d.items()):
                out[f"{t} {g} {'L%g' % k if by_L else 'all'}"] = {"n": len(v), "median_diff_s": med(v),
                                                                 "min": min(v), "max": max(v), "n_slower": sum(x > 0 for x in v)}
    return out


def main4_saving(E):
    idx = {(r["group"], r["task"], r["L"], r["rep"]): r for r in E}
    out = {}
    for g in ("S1-v2.2", "S1g-v2.2"):
        for L in (1.0, 2.0, 4.0, 8.0):
            v = [idx[("S0", t, L, rep)]["episode_sim_s"] - idx[(g, t, L, rep)]["episode_sim_s"]
                 for t in MAIN4 for rep in (1, 2, 3) if ("S0", t, L, rep) in idx and (g, t, L, rep) in idx]
            s0 = [idx[("S0", t, L, rep)]["episode_sim_s"] for t in MAIN4 for rep in (1, 2, 3) if ("S0", t, L, rep) in idx]
            out[f"{g} L{L:g}"] = {"n_pairs": len(v), "median_saving_s": med(v), "mean_saving_s": round(st.mean(v), 2),
                                  "n_faster": sum(x > 0 for x in v), "median_saving_pct_of_S0": round(100 * med(v) / med(s0), 1)}
    return out


def k1_ranking(objects: Path, sweep: Path):
    from memory_versions import floor_filter
    from navagent import rules
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)
    k1 = next(t for t in json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())["tasks"] if t["id"] == "K1")
    ref = (k1["start"]["x"], k1["start"]["y"])
    cands = rules.candidates(k1["instruction"], mem, ref)
    s1 = [{"id": o.id, "label": o.label, "dist_from_start_m": round(o.dist(*ref), 2)} for o in cands[:8]]
    seen = Counter()
    for f in sweep.glob("rep*_L*_*/nk/*/K1_t*.jsonl"):
        for line in f.read_text().splitlines():
            e = json.loads(line)
            if e.get("event") == "turn" and e["call"]["tool"] == "find":
                seen[json.dumps({"args": e["call"]["args"], "result": e["result"]}, ensure_ascii=False, sort_keys=True)] += 1
    return {"instruction": k1["instruction"], "start": ref, "answers": k1["answers"],
            "s1_candidates_nearest_first": s1,
            "note": "S1 takes the first candidate with a legal approach pose (recompute_s1.json: SM_Plant7_463).",
            "llm_find_outputs": [{"count": n, **json.loads(k)} for k, n in seen.most_common()]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objects", type=Path)
    ap.add_argument("sweep", type=Path)
    ap.add_argument("results", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    E = json.loads(a.results.read_text())["episodes"]
    res = {"note": "事後分析 (round 13 a-d); not predicted.",
           "a_nk": nk_table(E),
           "b_paired_all_tasks": paired(E, MAIN4 + ("info-desk",) + NK),
           "b_paired_nk_by_L": paired(E, NK, by_L=True),
           "c_k1": k1_ranking(a.objects, a.sweep),
           "d_main4_saving": main4_saving(E)}
    a.out.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
