"""v2.4 ablation night tables (PREDICTIONS_v24.md; round 16). 事後分析 of logs; simulator truth for evaluation only
(NTB-6).

Layout: RUNS/rep{r}_stage{s}/{m1|nk}/<run_id>/ ; directories with "_interrupted_" are excluded. Per episode: success,
false report (classify.py false_arrival: done with the robot not next to a correct object), episode sim time
(analyze_s0_s1.episode), turns, recoveries (approach retries, unstick backups, STUCK), contact class
(contacts.episode_class via analyze_e3.episode_extra) and minimum footprint clearance (analyze_v14.extras).
Per stage: the A1-A7 tables and the prediction checks.

    python3 experiments/v2.4/night/analyze_v24.py OBJECTS_JSON RUNS --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import re
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in ("experiments/v2.2", "experiments/v2.1_stage4", "experiments/v2.3/diag", "experiments/v2.3/env_v1.4",
          "experiments/v2.3/env_v1.7", "experiments/nav2_agent"):
    sys.path.insert(0, str(ROOT / p))
import analyze_e3 as e3  # noqa: E402
import analyze_s0_s1 as an  # noqa: E402
import analyze_v14 as a14  # noqa: E402
import classify  # noqa: E402
import clearance as cl  # noqa: E402
from memory_versions import floor_filter  # noqa: E402

STAGES = ("0", "1", "2", "3", "4", "5", "6", "7", "8", "8g")
MAIN4 = ("sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3")
NK = ("N1", "N3", "N4", "K1")
# PREDICTIONS_v24.md A1: (main lo, hi), (nk lo, hi), (info lo, hi)
A1 = {"0": ((13, 16), (4, 6), (3, 4)), "3": ((15, 16), (15, 16), (3, 4)), "7": ((15, 16), (14, 16), (3, 4)),
      "8": ((15, 16), (14, 16), (3, 4)), "8g": ((15, 16), (15, 16), (3, 4))}


def unstick_counts(us: list[dict]) -> dict:
    """Unstick events carry {"goals": [{"triggered", "steps": [{"error_code", ...}]}]}. Round 17 (night 3, 事後分析):
    the earlier count read "steps"/"triggered" at the event level, which do not exist, so it was always 0.
    unstick_backups = BackUp requests sent; unstick_backups_ok = those answered with error code 0."""
    goals = [g for u in us for g in u.get("goals") or []]
    steps = [s for g in goals for s in g.get("steps") or []]
    return {"unstick_backups": len(steps), "unstick_backups_ok": sum(s.get("error_code") == 0 for s in steps),
            "unstick_triggered": sum(bool(g.get("triggered")) for g in goals)}


def rows(objects: Path, runs: Path) -> list[dict]:
    objs = json.loads(objects.read_text())["objects"]
    boxes = {o["id"]: o["box"] for o in objs}
    keep, _ = floor_filter("v2.1")
    idx = cl.Index(cl.body_objects(objs, keep))
    out = []
    for man in sorted(runs.glob("rep*_stage*/*/*/manifest.json")):
        run = man.parent
        if "_interrupted_" in str(run.relative_to(runs)):
            continue
        m = re.match(r"rep(\d+)_stage(\w+)", run.parent.parent.name)
        cls = {c["task"]: c for c in classify.classify_run(run, objects)["episodes"]}
        ext = a14.extras(run, idx)
        for f in sorted(run.glob("*_t*.jsonl")):
            ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
            if not ev or ev[-1].get("event") != "summary":
                continue
            s, task = ev[-1], f.name.rsplit("_t", 1)[0]
            e = an.episode(f)
            us = [x for x in ev if x["event"] == "unstick"]
            r = {"stage": m.group(2), "rep": int(m.group(1)), "part": run.parent.name, "task": task,
                 "status": s["status"], "success": bool(s["success"]),
                 "false_report": bool(cls.get(task, {}).get("false_arrival")),
                 "episode_sim_s": round(e["T"]["sim"], 2) if e else None, "turns": s.get("turns"),
                 "first_go_to": next((x["id"] for x in ev if x["event"] == "goal"), None),
                 **unstick_counts(us),
                 "stuck": s["status"] == "STUCK"}
            r.update(ext.get(task, {}))
            r.update(e3.episode_extra(f, boxes))
            out.append(r)
    return out


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None


def per_stage(R: list[dict]) -> dict:
    out = {}
    for g in STAGES:
        rs = [r for r in R if r["stage"] == g]
        if not rs:
            continue
        part = lambda ts: [r for r in rs if r["task"] in ts]
        mc = [r.get("min_clear_m") for r in rs if r.get("min_clear_m") is not None]
        out[g] = {"n": len(rs), "success": sum(r["success"] for r in rs),
                  "main4": sum(r["success"] for r in part(MAIN4)), "nk": sum(r["success"] for r in part(NK)),
                  "info_desk": sum(r["success"] for r in part(("info-desk",))),
                  "reception": sum(r["success"] for r in part(("reception-from-c2",))),
                  "false_reports": sum(r["false_report"] for r in rs),
                  "episode_sim_s_median": med([r["episode_sim_s"] for r in rs]),
                  "turns_median": med([r["turns"] for r in rs]),
                  "retries": sum(r.get("retries") or 0 for r in rs),
                  "unstick_backups": sum(r["unstick_backups"] for r in rs),
                  "unstick_backups_ok": sum(r.get("unstick_backups_ok") or 0 for r in rs),
                  "unstick_triggered": sum(r.get("unstick_triggered") or 0 for r in rs), "stuck": sum(r["stuck"] for r in rs),
                  "contact_episodes": sum(r.get("contact_class") == "contact" for r in rs),
                  "near_contact_episodes": sum(r.get("contact_class") == "near" for r in rs),
                  "min_clear_median_m": med(mc), "min_clear_min_m": min(mc) if mc else None,
                  "status": {k: sum(r["status"] == k for r in rs) for k in sorted({r["status"] for r in rs})}}
    return out


def checks(T: dict, R: list[dict]) -> dict:
    """PREDICTIONS_v24.md first-night items (computed only when the stages involved are complete: 36 episodes)."""
    full = {g for g, v in T.items() if v["n"] == 36}
    c = {}
    for g, ((ml, mh), (nl, nh), (il, ih)) in A1.items():
        if g in full:
            v = T[g]
            c[f"A1 stage {g}"] = ml <= v["main4"] <= mh and nl <= v["nk"] <= nh and il <= v["info_desk"] <= ih
    for a, b in (("1", "0"), ("2", "1"), ("4", "3"), ("5", "4"), ("6", "5")):
        if {a, b} <= full:
            if a == "2":
                c["A1 stage 2 nk 15-16"] = 15 <= T["2"]["nk"] <= 16
            else:
                c[f"A1 stage {a} = stage {b} (|diff| <= 1)"] = abs(T[a]["success"] - T[b]["success"]) <= 1
    if {"0", "8g"} <= full:
        c["A1s 8g - 0 >= 8"] = T["8g"]["success"] - T["0"]["success"] >= 8
    if "0" in full:
        later = [g for g in STAGES[2:] if g in full]
        c["A3s false reports stage 0 >= every stage >= 2"] = all(T["0"]["false_reports"] >= T[g]["false_reports"] for g in later)
        nk_fail = [r for r in R if r["stage"] in ("0", "1") and r["task"] in ("N1", "N3", "N4") and not r["success"]]
        if nk_fail:
            c["A3 >= 3/4 of stage 0-1 N1/N3/N4 failures are false reports"] = \
                sum(r["false_report"] for r in nk_fail) >= 0.75 * len(nk_fail)
        c["A6 no stage has more contact episodes than stage 0"] = all(
            T[g]["contact_episodes"] <= T["0"]["contact_episodes"] for g in full)
    for g in ("0", "1", "2"):
        if g in full:
            c[f"A2 reception stage {g} <= 3/4"] = T[g]["reception"] <= 3
    for g in STAGES[3:]:
        if g in full:
            c[f"A2 reception stage {g} >= 3/4"] = T[g]["reception"] >= 3
    for a, b in (("6", "5"), ("7", "6")):
        if {a, b} <= full:
            c[f"A4 time stage {a} < stage {b}"] = T[a]["episode_sim_s_median"] < T[b]["episode_sim_s_median"]
    if {"6", "5"} <= full:
        c["A4 stage 5 - 6 <= 3 s"] = T["5"]["episode_sim_s_median"] - T["6"]["episode_sim_s_median"] <= 3
    if {"8", "7"} <= full:
        c["A4 time stage 8 <= stage 7"] = T["8"]["episode_sim_s_median"] <= T["7"]["episode_sim_s_median"]
    return c


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("objects", type=Path)
    ap.add_argument("runs", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    R = rows(a.objects, a.runs)
    T = per_stage(R)
    C = checks(T, R)
    a.out.write_text(json.dumps({"note": "事後分析; simulator truth for evaluation only", "stages": T,
                                 "prediction_checks": C, "episodes": R}, ensure_ascii=False, indent=1) + "\n")
    for g, v in T.items():
        print(g, {k: v[k] for k in ("n", "success", "main4", "nk", "info_desk", "false_reports", "episode_sim_s_median",
                                     "retries", "unstick_backups", "stuck", "contact_episodes", "near_contact_episodes",
                                     "min_clear_median_m")})
    for k, v in C.items():
        print("PRED", "OK  " if v else "MISS", k)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
