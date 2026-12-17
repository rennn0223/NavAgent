"""Round-19 night analysis (stdlib). Reads the episode logs of one segment and writes one row per episode plus the
tables the predictions name (PREDICTIONS_v24_supp11.md, ref/PREDICTIONS_ref_v25.md, PREDICTIONS_v25_si9.md,
PREDICTIONS_v25_real.md). Truth is used only through the runner's own scoring fields (NTB-6).

Per episode: group, L, task, rep, status, success, LLM calls (turns), fallback code, go_to target sequence ('goal'
events, consecutive repeats collapsed), first go_to, chosen id, episode sim time (samples), episode wall time,
post-arrival wait (episode end sim time - last arrival / spec_arrival sim_t), sum of the per-call wall latencies
('decision' latency_s), unstick triggered, contact class.

    /usr/bin/python3 experiments/v2.5/night/analyze_r19.py SEG RUN_ROOT OUT_DIR
"""
from __future__ import annotations

import csv
import json
import re
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

CELL = re.compile(r"rep(\d)_(\w+?)_L(\w+)/(\w+)$")
GATE_TASKS = {"info-desk", "reception-from-c2", "sofa-from-c2", "sofa-from-c3"}


def episode(f: Path, rep: int, group: str, L: str) -> dict:
    ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    s = ev[-1]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), [])
    t0 = smp[0]["sim_t"] if smp else None
    t1 = smp[-1]["sim_t"] if smp else None
    arr = [e["sim_t"] for e in ev if e["event"] in ("arrival", "spec_arrival") and e.get("sim_t") is not None]
    goals = []
    for e in ev:
        if e["event"] == "goal" and (not goals or goals[-1] != e["id"]):
            goals.append(e["id"])
    lat = [e["latency_s"] for e in ev if e["event"] == "decision" and e.get("latency_s") is not None]
    unst = [e for e in ev if e["event"] == "unstick"]
    trig = any(g.get("steps") for u in unst for g in u.get("goals", []))
    return {
        "group": group, "L": L, "task": s["task"], "rep": rep, "status": s["status"], "success": bool(s.get("success")),
        "turns": s.get("turns"), "fallback": (s.get("single_intent") or {}).get("fallback"),
        "goals": goals, "first_go_to": goals[0] if goals else None, "chosen_id": s.get("chosen_id"),
        "episode_sim_s": None if t0 is None else round(t1 - t0, 2), "wall_s": s.get("wall_s"),
        "post_arrival_wait_s": None if not arr or t1 is None else round(t1 - max(arr), 2),
        "latency_sum_s": round(sum(lat), 2), "latencies_s": lat,
        "unstick_triggered": trig, "contact_class": (s.get("contacts") or {}).get("episode_class"),
        "spec": next((e["id"] for e in ev if e["event"] == "spec_goal"), None),
    }


def rows(seg_root: Path) -> list[dict]:
    out = []
    for f in sorted(seg_root.glob("rep*/*/*/*_t0.jsonl")):
        m = CELL.search(str(f.parent.parent.relative_to(seg_root)))
        if not m or "_interrupted_" in str(f) or "_startup_failed_" in str(f):
            continue
        out.append(episode(f, int(m.group(1)), m.group(2), m.group(3)))
    return out


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None


def tables(seg: str, R: list[dict]) -> dict:
    by = defaultdict(list)
    for r in R:
        by[(r["group"], r["L"])].append(r)
    t = {"n": len(R), "groups": {}}
    for (g, L), rs in sorted(by.items()):
        t["groups"][f"{g}/L{L}"] = {
            "n": len(rs), "success": sum(r["success"] for r in rs), "median_sim_s": med([r["episode_sim_s"] for r in rs]),
            "median_turns": med([r["turns"] for r in rs]),
            "fallbacks": sorted(r["fallback"] for r in rs if r["fallback"]),
            "median_post_arrival_wait_s": med([r["post_arrival_wait_s"] for r in rs]),
            "contact_episodes": sum(r["contact_class"] == "contact" for r in rs),
            "unstick_triggered": sum(r["unstick_triggered"] for r in rs),
            "first_go_to": dict(sorted(defaultdict(int, {k: sum(r["first_go_to"] == k for r in rs)
                                                          for k in {r["first_go_to"] for r in rs}}).items(),
                                       key=lambda kv: str(kv[0]))),
        }
    key = {(r["group"], r["L"], r["task"], r["rep"]): r for r in R}
    if seg in ("si9", "real", "ref"):
        base = "AS0"
        same = {}
        for (g, L, task, rep), r in key.items():
            b = key.get((base, L, task, rep))
            if g == base or b is None:
                continue
            k = f"{g}/L{L}"
            same.setdefault(k, [0, 0])
            same[k][1] += 1
            field = "first_go_to" if seg == "ref" else "goals"
            same[k][0] += r[field] == b[field]
        t["same_decision_vs_AS0"] = same
        diffs = defaultdict(lambda: defaultdict(list))
        for (g, L, task, rep), r in key.items():
            diffs[(g, L)][task].append(r["episode_sim_s"])
        mt = {k: {task: med(v) for task, v in d.items()} for k, d in diffs.items()}

        def gap(a, b, L, tasks):
            v = [mt[(a, L)][x] - mt[(b, L)][x] for x in tasks if x in mt.get((a, L), {}) and x in mt.get((b, L), {})
                 and mt[(a, L)][x] is not None and mt[(b, L)][x] is not None]
            return med(v)
        if seg in ("si9", "real"):
            alltasks = sorted({r["task"] for r in R})
            other = [x for x in alltasks if x not in GATE_TASKS]
            t["median_gaps_s"] = {}
            for L in sorted({r["L"] for r in R}):
                t["median_gaps_s"][f"L{L}"] = {
                    "A-SIS1g (all)": gap("A", "SIS1g", L, alltasks),
                    "SIS0-SIS1g (gate 4)": gap("SIS0", "SIS1g", L, sorted(GATE_TASKS)),
                    "SIS0-SIS1g (other 5)": gap("SIS0", "SIS1g", L, other),
                    "AS0-A (gate 4)": gap("AS0", "A", L, sorted(GATE_TASKS)),
                    "AS0-A (other 5)": gap("AS0", "A", L, other)}
                t["order_by_median_sim_s"] = t.get("order_by_median_sim_s", {})
                t["order_by_median_sim_s"][f"L{L}"] = sorted(
                    (g for g in ("SIS1g", "SIS0", "A", "AS0") if (g, L) in by),
                    key=lambda g: med([r["episode_sim_s"] for r in by[(g, L)]]))
            if seg == "si9":
                bad = [r for r in R if r["episode_sim_s"] is not None and r["turns"]
                       and r["episode_sim_s"] < r["turns"] * float(r["L"])]
                t["time_ge_turns_x_L"] = {"holds": len(R) - len(bad), "of": len(R),
                                          "violations": [(r["group"], r["L"], r["task"], r["rep"]) for r in bad]}
            else:
                bad = [r for r in R if r["wall_s"] is not None and r["wall_s"] < r["latency_sum_s"]]
                t["wall_ge_latency_sum"] = {"holds": len(R) - len(bad), "of": len(R),
                                            "violations": [(r["group"], r["task"], r["rep"]) for r in bad]}
                t["per_call_latency_median_s"] = med([x for r in R for x in r["latencies_s"]])
        if seg == "ref":
            t["per_task"] = {}
            for (g, L, task, rep), r in sorted(key.items()):
                t["per_task"].setdefault(f"{task}/{g}/L{L}", []).append(
                    {"rep": rep, "first_go_to": r["first_go_to"], "chosen": r["chosen_id"], "success": r["success"],
                     "sim_s": r["episode_sim_s"]})
    if seg == "supp11":
        t["per_episode"] = [{k: r[k] for k in ("group", "task", "rep", "status", "success", "goals", "chosen_id",
                                              "episode_sim_s", "unstick_triggered", "contact_class")}
                            for r in sorted(R, key=lambda r: (r["task"], r["group"], r["rep"]))]
    return t


def main(argv=None) -> int:
    seg, root, out = (argv or sys.argv[1:])[:3]
    R = rows(Path(root))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / f"r19_{seg}_episodes.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=[k for k in R[0] if k != "latencies_s"] if R else ["none"])
        w.writeheader()
        for r in R:
            w.writerow({k: (json.dumps(v) if isinstance(v, list) else v) for k, v in r.items() if k != "latencies_s"})
    t = tables(seg, R)
    (out / f"r19_{seg}_tables.json").write_text(json.dumps(t, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: v for k, v in t.items() if k not in ("per_episode", "per_task")}, ensure_ascii=False)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
