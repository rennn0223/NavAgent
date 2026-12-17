"""Night-1 supplementary tables (round 17 A.a-c, user request 2026-12-17). 事後分析 of logs; simulator truth for
evaluation only (NTB-6). No raw logs are written: one row per episode with derived fields only.

    a. per-episode CSV: stage, task, rep, status, success, false report, episode time (sim s), blocking wait (sim s:
       robot still while the LLM is thinking, before the last arrival; analyze_s0_s1.episode), turns, first go_to,
       speculative target (spec_goal), retargets (改道: the LLM sends a goal other than the speculative one),
       approach retries, unstick backups, contact class, minimum footprint clearance (AABB, may be negative)
    b. task x stage: success, median episode time, median turns, retargets
    c. paired (same task, same repeat) episode-time differences between stages 6, 7, 8, 8g

    /usr/bin/python3 experiments/v2.4/night/night1_tables.py OBJECTS_JSON RUNS OUT_DIR
"""
from __future__ import annotations

import csv
import json
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze_v24 as A  # noqa: E402

COLS = ["stage", "task", "rep", "status", "success", "false_report", "episode_sim_s", "blocking_sim_s", "turns",
        "first_go_to", "spec_goal", "retargets", "approach_retries", "unstick_triggered", "unstick_backups", "unstick_backups_ok", "contact_class",
        "min_clear_m"]
TASKS = ("sofa-behind", "sofa-from-c2", "sofa-from-c3", "reception-from-c2", "info-desk", "N1", "N3", "N4", "K1")
PAIRS = (("6", "7"), ("7", "8"), ("8", "8g"), ("6", "8"))


def episode_rows(objects: Path, runs: Path) -> list[dict]:
    out = []
    for r in A.rows(objects, runs):
        run = next((runs / f"rep{r['rep']}_stage{r['stage']}" / r["part"]).glob("*/manifest.json")).parent
        e = A.an.episode(run / f"{r['task']}_t0.jsonl")
        ev = [json.loads(x) for x in (run / f"{r['task']}_t0.jsonl").read_text().splitlines() if x.strip()]
        spec = next((x for x in ev if x["event"] == "spec_goal"), None)
        out.append({"stage": r["stage"], "task": r["task"], "rep": r["rep"], "status": r["status"],
                    "success": int(r["success"]), "false_report": int(r["false_report"]),
                    "episode_sim_s": r["episode_sim_s"],
                    "blocking_sim_s": round(e["blocking"]["sim"], 2) if e else None, "turns": r["turns"],
                    "first_go_to": r["first_go_to"], "spec_goal": spec and spec["id"],
                    "retargets": e["retargets"] if e else None, "approach_retries": r.get("retries", 0),
                    "unstick_triggered": r["unstick_triggered"], "unstick_backups": r["unstick_backups"],
                    "unstick_backups_ok": r["unstick_backups_ok"], "contact_class": r["contact_class"],
                    "min_clear_m": r.get("min_clear_m")})
    order = {s: i for i, s in enumerate(A.STAGES)}
    return sorted(out, key=lambda x: (order[x["stage"]], TASKS.index(x["task"]), x["rep"]))


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None


def task_stage(R: list[dict]) -> dict:
    out = {}
    for t in TASKS:
        for s in A.STAGES:
            rs = [r for r in R if r["task"] == t and r["stage"] == s]
            out[f"{t}|{s}"] = {"n": len(rs), "success": sum(r["success"] for r in rs),
                               "time_med": med(r["episode_sim_s"] for r in rs), "turns_med": med(r["turns"] for r in rs),
                               "retargets": sum(r["retargets"] or 0 for r in rs)}
    return out


def paired(R: list[dict]) -> dict:
    T = {(r["stage"], r["task"], r["rep"]): r for r in R}
    out = {}
    for a, b in PAIRS:
        per, all_d = {}, []
        for t in TASKS:
            d = [round(T[(b, t, k)]["episode_sim_s"] - T[(a, t, k)]["episode_sim_s"], 2) for k in (1, 2, 3, 4)
                 if (a, t, k) in T and (b, t, k) in T]
            rt = [T[(a, t, k)]["retargets"] for k in (1, 2, 3, 4) if (a, t, k) in T]
            per[t] = {"diffs": d, "median": med(d), "min": min(d), "max": max(d),
                      f"retargets_{a}": sum(x or 0 for x in rt)}
            all_d += d
        pa = [T[k]["episode_sim_s"] for k in T if k[0] == a]
        pb = [T[k]["episode_sim_s"] for k in T if k[0] == b]
        out[f"{a}->{b}"] = {"per_task": per, "paired_median": med(all_d), "paired_min": min(all_d),
                            "paired_max": max(all_d), "pooled_median_a": med(pa), "pooled_median_b": med(pb),
                            "pooled_median_diff": round(med(pb) - med(pa), 2),
                            "mean_of_task_medians": round(st.mean(per[t]["median"] for t in TASKS), 2)}
    return out


def main() -> None:
    objects, runs, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    R = episode_rows(objects, runs)
    with (out / "night1_episodes.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(R)
    res = {"note": "事後分析; simulator truth for evaluation only", "n": len(R), "task_stage": task_stage(R),
           "paired": paired(R)}
    (out / "night1_tables.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(len(R), "episodes")


if __name__ == "__main__":
    main()
