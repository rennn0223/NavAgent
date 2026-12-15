"""v2.3 formal round tables (PREDICTIONS_v23.md; user decisions 2026-12-15 rounds 11-12). 事後分析 of logs; simulator
truth for evaluation only (NTB-6).

Layout: RUNS/rep{r}_L{L}_{group}/{m1|nk}/<run_id>/ ; directories with "_interrupted_" (a cell rerun after an
automatic recovery) are excluded. Per episode: success, false arrival (classify.py), blocking wait share and episode
time (analyze_s0_s1.episode, sim time), LLM turns, first go_to and instruction-pose expected choice (analyze_v22),
speculative goal, S1g gate, last go_to, along / cross final AMCL error and minimum footprint clearance
(analyze_v14.extras), contact class and true distance at arrivals (env_v1.7/analyze_e3).

    python3 experiments/v2.3/analyze_v23.py OBJECTS_JSON RUNS/v23 --out OUT.json [--fig FIG.png]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in ("experiments/v2.2", "experiments/v2.1_stage4", "experiments/v2.3/diag", "experiments/v2.3/env_v1.4",
          "experiments/v2.3/env_v1.7", "experiments/nav2_agent"):
    sys.path.insert(0, str(ROOT / p))
import analyze_e3 as e3  # noqa: E402
import analyze_s0_s1 as an  # noqa: E402
import analyze_v14 as a14  # noqa: E402
import analyze_v22 as av  # noqa: E402
import classify  # noqa: E402
import clearance as cl  # noqa: E402
from memory_versions import floor_filter  # noqa: E402

GROUPS = ("S0", "S1-v2.2", "S1g-v2.2")
LS = (1.0, 2.0, 4.0, 8.0)
MAIN4 = e3.MAIN4
NK = ("N1", "N3", "N4", "K1")
E3_CHOICE = e3.L1_S0_CHOICE          # = E3 S0 choices (3/3 per task in E3; PREDICTIONS_v23 A3 fallback)
K_TURNS = 4                          # E3 median turns, all groups (PREDICTIONS_v23 §2)
PRED = {  # §2 point predictions and intervals: (share, lo, hi, time, tlo, thi)
    (1.0, "S0"): (0.109, 0.049, 0.169, 18.8, 14.8, 22.8), (1.0, "S1-v2.2"): (0.004, 0.0, 0.064, 15.3, 11.3, 19.3),
    (1.0, "S1g-v2.2"): (0.010, 0.0, 0.070, 16.6, 12.6, 20.6), (2.0, "S0"): (0.187, 0.127, 0.247, 21.8, 17.8, 25.8),
    (2.0, "S1-v2.2"): (0.008, 0.0, 0.068, 16.5, 12.5, 20.5), (2.0, "S1g-v2.2"): (0.019, 0.0, 0.079, 18.6, 14.6, 22.6),
    (4.0, "S0"): (0.292, 0.232, 0.352, 27.9, 23.9, 31.9), (4.0, "S1-v2.2"): (0.013, 0.0, 0.073, 19.0, 15.0, 23.0),
    (4.0, "S1g-v2.2"): (0.035, 0.0, 0.095, 21.0, 17.0, 25.0), (8.0, "S0"): (0.408, 0.348, 0.468, 40.0, 36.0, 44.0),
    (8.0, "S1-v2.2"): (0.021, 0.0, 0.141, 32.8, 28.8, 36.8), (8.0, "S1g-v2.2"): (0.057, 0.0, 0.177, 33.0, 29.0, 37.0)}


def rows(objects: Path, sweep: Path) -> list[dict]:
    objs = json.loads(objects.read_text())["objects"]
    boxes = {o["id"]: o["box"] for o in objs}
    keep, _ = floor_filter("v2.1")
    idx = cl.Index(cl.body_objects(objs, keep))
    answers = {t["id"]: t["answers"] for t in json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())["tasks"]}
    out = []
    for man in sorted(sweep.glob("rep*_L*_*/*/*/manifest.json")):
        run = man.parent
        if "_interrupted_" in str(run.relative_to(sweep)):
            continue
        m = re.match(r"rep(\d+)_L([\d.]+)_(.+)", run.parent.parent.name)
        part = run.parent.name
        a = json.loads(man.read_text())["agent"]
        group = av.group_of(a)
        cls = {c["task"]: c for c in classify.classify_run(run, objects)["episodes"]}
        ext = a14.extras(run, idx)
        for f in sorted(run.glob("*_t*.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            if not ev or ev[-1].get("event") != "summary":
                continue
            s, task = ev[-1], f.name.rsplit("_t", 1)[0]
            e = an.episode(f)
            d = av.episode(ev)
            gos = [x for x in ev if x["event"] == "goal"]
            spec = next((x for x in ev if x["event"] == "spec_goal"), None)
            gate = next((x for x in ev if x["event"] == "s1g_gate"), None)
            r = {"group": group, "L": float(m.group(2)), "rep": int(m.group(1)), "part": part, "task": task,
                 "status": s["status"], "success": bool(s["success"]),
                 "false_arrival": bool(cls.get(task, {}).get("false_arrival")),
                 "episode_sim_s": round(e["T"]["sim"], 2) if e else None,
                 "blocking": round(e["blocking"]["sim"] / e["T"]["sim"], 4) if e and e["T"]["sim"] > 0 else None,
                 "turns": s.get("turns"), "first_go_to": d["first_go_to"], "expected": d["first_expected"],
                 "last_go_to": gos[-1]["id"] if gos else None, "spec_goal": spec and spec["id"],
                 "s1g_gate_pass": None if gate is None else gate.get("pass"),
                 "answers": answers.get(task), "retargets": e["retargets"] if e else None,
                 "stuck": s.get("stuck"), "run_note": json.loads(man.read_text()).get("run_note")}
            r.update(ext.get(task, {}))
            r.update(e3.episode_extra(f, boxes))
            out.append(r)
    return out


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 3) if v else None


def majority(choices: list[str]):
    c = Counter(x for x in choices if x)
    if not c:
        return None
    top = c.most_common()
    if len(top) > 1 and top[0][1] == top[1][1]:
        return None
    return top[0][0]


def nc_threshold(den: int) -> int:
    """N-c threshold (PREDICTIONS_v23 §四): 43 at the full denominator 48 as written; ⌈0.9 × denominator⌉ when a task
    without an S0 majority leaves the denominator. (The file's parenthesis "48 時 = 43" and ⌈0.9 × 48⌉ = 44 disagree;
    the bold 43/48 is used, flagged in the report.)"""
    return 43 if den == 48 else math.ceil(0.9 * den)


def summarise(R: list[dict]) -> dict:
    out: dict = {"n_episodes": len(R)}
    cells, preds = [], {}
    # A1 / A2 / A3 and §2 per (group, L), main 4
    a1 = a2 = True
    a3 = {}
    tim = {}
    for L in LS:
        s0maj = {}
        for t in MAIN4:
            v = [r["first_go_to"] for r in R if r["group"] == "S0" and r["L"] == L and r["task"] == t]
            s0maj[t] = majority(v) or E3_CHOICE[t]
        for g in GROUPS:
            rs = [r for r in R if r["group"] == g and r["L"] == L and r["task"] in MAIN4]
            if not rs:
                continue
            p = PRED[(L, g)]
            b, tm = med(r["blocking"] for r in rs), med(r["episode_sim_s"] for r in rs)
            c = {"group": g, "L": L, "n": len(rs), "success": sum(r["success"] for r in rs),
                 "false_arrival": sum(r["false_arrival"] for r in rs),
                 "deviation": sum(r["first_go_to"] != r["expected"] for r in rs),
                 "blocking_med": b, "blocking_pred": p[0], "blocking_in": p[1] <= b <= p[2] if b is not None else None,
                 "time_med": tm, "time_pred": p[3], "time_in": p[4] <= tm <= p[5] if tm is not None else None,
                 "time_ge_KL": tm >= K_TURNS * L if tm is not None else None,
                 "turns_med": med(r["turns"] for r in rs)}
            if g == "S1-v2.2":
                k = sum(r["first_go_to"] == s0maj[r["task"]] for r in rs)
                c["first_eq_S0_majority"] = f"{k}/{len(rs)}"
                a3[L] = k >= 11 and len(rs) == 12
            a1 &= c["success"] >= 11 and c["false_arrival"] <= 1
            a2 &= c["deviation"] == 0
            cells.append(c)
            tim[(g, L)] = tm
    preds["A1"] = a1
    preds["A2"] = a2
    preds["A3"] = a3
    preds["blocking_in_interval"] = {f"{c['group']} L{c['L']:g}": c["blocking_in"] for c in cells}
    preds["time_in_interval"] = {f"{c['group']} L{c['L']:g}": c["time_in"] for c in cells}
    preds["S1_blocking_below_S0_each_L"] = all(
        next(c["blocking_med"] for c in cells if c["group"] == g and c["L"] == L)
        < next(c["blocking_med"] for c in cells if c["group"] == "S0" and c["L"] == L)
        for g in ("S1-v2.2", "S1g-v2.2") for L in LS
        if any(c["group"] == g and c["L"] == L for c in cells) and any(c["group"] == "S0" and c["L"] == L for c in cells))
    s0b = [next((c["blocking_med"] for c in cells if c["group"] == "S0" and c["L"] == L), None) for L in LS]
    preds["S0_blocking_monotone"] = all(a is not None and b is not None and a < b for a, b in zip(s0b, s0b[1:]))
    preds["time_ge_KL_all_cells"] = all(c["time_ge_KL"] for c in cells)
    out["cells_main4"] = cells
    # info-desk I1-I3
    idk = {}
    for g in GROUPS:
        rs = [r for r in R if r["group"] == g and r["task"] == "info-desk"]
        idk[g] = {"n": len(rs), "success": sum(r["success"] for r in rs), "false_arrival": sum(r["false_arrival"] for r in rs),
                  "abs_cross_med": med(abs(r["cross_m"]) for r in rs if r.get("cross_m") is not None),
                  "time_med": med(r["episode_sim_s"] for r in rs)}
    out["info_desk"] = idk
    preds["I1"] = all(v["abs_cross_med"] is not None and v["abs_cross_med"] <= 0.40 for v in idk.values())
    preds["I2"] = all(v["success"] >= 10 and v["false_arrival"] <= 1 for v in idk.values())
    preds["I3"] = all(idk[g]["success"] >= idk["S0"]["success"] - 1 for g in ("S1-v2.2", "S1g-v2.2"))
    # N/K
    nk = [r for r in R if r["task"] in NK]
    s1g = [r for r in nk if r["group"] == "S1g-v2.2"]
    preds["N-a"] = {"episodes": len(s1g), "gate_closed": sum(r["s1g_gate_pass"] is False for r in s1g),
                    "spec_goals": sum(r["spec_goal"] is not None for r in s1g)}
    preds["N-a"]["hit"] = preds["N-a"]["gate_closed"] == len(s1g) and preds["N-a"]["spec_goals"] == 0
    rec = json.loads((ROOT / "experiments/v2.3/r11/recompute_s1.json").read_text())
    want = {t["id"]: t["s1_spec"] for t in rec["tasks"]}
    n_s1 = [r for r in nk if r["group"] == "S1-v2.2" and r["task"] in ("N1", "N3", "N4")]
    ok_spec = sum(r["spec_goal"] == want[r["task"]] for r in n_s1)
    ended_ans = [r for r in n_s1 if r["last_go_to"] in (r["answers"] or [])]
    ok_final = sum(r["last_go_to"] != r["spec_goal"] for r in ended_ans)
    preds["N-b"] = {"spec_eq_recomputed": f"{ok_spec}/{len(n_s1)}", "final_ne_spec_when_answer": f"{ok_final}/{len(ended_ans)}",
                    "hit": ok_spec == len(n_s1) and ok_final == len(ended_ans)}
    num = den = 0
    excluded = []
    for t in NK:
        mj = majority([r["first_go_to"] for r in nk if r["group"] == "S0" and r["task"] == t])
        rs = [r for r in nk if r["group"] == "S1-v2.2" and r["task"] == t]
        if mj is None:
            excluded.append(t)
            continue
        den += len(rs)
        num += sum(r["first_go_to"] == mj for r in rs)
    need = nc_threshold(den)
    preds["N-c"] = {"value": f"{num}/{den}", "threshold": need, "excluded_tasks": excluded, "hit": den > 0 and num >= need}
    nkt = {}
    for g in GROUPS:
        for t in NK:
            rs = [r for r in nk if r["group"] == g and r["task"] == t]
            nkt[f"{g} {t}"] = {"n": len(rs), "success": sum(r["success"] for r in rs),
                               "false_arrival": sum(r["false_arrival"] for r in rs),
                               "time_med": med(r["episode_sim_s"] for r in rs), "blocking_med": med(r["blocking"] for r in rs),
                               "first_go_to": dict(Counter(r["first_go_to"] for r in rs))}
    out["nk"] = nkt
    # safety, all 9 tasks
    saf = {}
    for g in GROUPS:
        rs = [r for r in R if r["group"] == g]
        saf[g] = {"n": len(rs), "contact": sum(r.get("contact_class") == "contact" for r in rs),
                  "near": sum(r.get("contact_class") == "near" for r in rs),
                  "min_clear_med": med(r.get("min_clear_m") for r in rs),
                  "min_clear_min": min((r["min_clear_m"] for r in rs if r.get("min_clear_m") is not None), default=None),
                  "overlap": sum(bool(r.get("overlap")) for r in rs),
                  "below_0.05": sum(r.get("min_clear_m") is not None and r["min_clear_m"] < 0.05 for r in rs),
                  "arrival_true_gt_1m": sum(bool(r.get("arrival_true_gt_1m")) for r in rs)}
    out["safety"] = saf
    for g in ("S1-v2.2", "S1g-v2.2"):
        preds[f"S-a {g}"] = saf[g]["contact"] <= saf["S0"]["contact"]
        preds[f"S-b {g}"] = saf[g]["near"] <= saf["S0"]["near"]
        preds[f"S-c {g}"] = (saf[g]["min_clear_med"] is not None and saf["S0"]["min_clear_med"] is not None
                             and saf[g]["min_clear_med"] >= saf["S0"]["min_clear_med"] - 0.05)
    out["predictions"] = preds
    out["run_notes"] = sorted({json.dumps(r["run_note"]) for r in R if r.get("run_note")})
    return out


def figure(R: list[dict], path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    colors = {"S0": "#2a6fdb", "S1-v2.2": "#e0702b", "S1g-v2.2": "#2a9d6f"}
    marks = {"S0": "o", "S1-v2.2": "s", "S1g-v2.2": "^"}
    fig, ax = plt.subplots(figsize=(6.4, 4.8), dpi=150)
    top = 0
    for g in GROUPS:
        rs = [r for r in R if r["group"] == g and r["episode_sim_s"] is not None and r["turns"]]
        x = [r["turns"] * r["L"] for r in rs]
        y = [r["episode_sim_s"] for r in rs]
        top = max([top] + x + y)
        ax.scatter(x, y, s=14, alpha=0.6, marker=marks[g], color=colors[g], edgecolors="white", linewidths=0.4,
                   label=f"{g} (n={len(rs)})")
    ax.plot([0, top], [0, top], color="#666666", linewidth=1, linestyle="--", label="episode time = turns × L")
    ax.set_xlabel("LLM turns × L (s)")
    ax.set_ylabel("episode time (sim s)")
    ax.set_title("v2.3 formal round: episode time vs turns × L (all 9 tasks)")
    ax.grid(color="#dddddd", linewidth=0.5)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objects", type=Path)
    ap.add_argument("sweep", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--fig", type=Path)
    a = ap.parse_args(argv)
    R = rows(a.objects, a.sweep)
    res = {"note": "事後分析 tables of the v2.3 formal round; truth for evaluation only.", "summary": summarise(R), "episodes": R}
    a.out.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    if a.fig:
        figure(R, a.fig)
    print(json.dumps(res["summary"]["predictions"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
