"""E3 tables (environment v1.7 baseline, user decision 2026-12-15 round 11, step 2). 事後分析 of logs; truth for evaluation
only (NTB-6). Predictions: PREDICTIONS_E3.md (P1-P6).

Per episode: episode_table.rows (success, false arrival from classify.py, first go_to, expected, blocking, sim time),
analyze_v14.extras (along / cross over the last 1 m of the true path, minimum footprint clearance, 外框重疊), plus
  - contact class (contacts.episode_class over the episode's logged contact events: contact / near / none);
  - true distance to the arrived-at object's box at every arrival (P5): `arrival` events and `spec_arrival` events
    whose speculative goal was adopted (`spec_adopted`); the robot truth is the 10 Hz sample nearest in sim time.

    python3 experiments/v2.3/env_v1.7/analyze_e3.py OBJECTS_JSON RUNS/v17_E3 --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in ("experiments/v2.2", "experiments/v2.3/diag", "experiments/v2.3/env_v1.4", "experiments/nav2_agent"):
    sys.path.insert(0, str(ROOT / p))
import analyze_v14 as a14  # noqa: E402
import clearance as cl  # noqa: E402
import contacts  # noqa: E402
import episode_table as et  # noqa: E402
from memory_versions import floor_filter  # noqa: E402

GROUPS = ("S0", "S1-v2.2", "S1g-v2.2")
MAIN4 = ("sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3")
L1_S0_CHOICE = {"sofa-behind": "SM_Sofa9_331", "reception-from-c2": "SM_ReceptionInscription2",
                "sofa-from-c2": "SM_Sofa8_330", "sofa-from-c3": "SM_Sofa11_333"}   # PREDICTIONS_v2.2.md tie-break


def arrivals_true_dist(ev: list[dict], boxes: dict[str, list[float]]) -> list[dict]:
    """True distance (robot truth to box) at each counted arrival. Box distance as MemoryObject.dist (0 inside)."""
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), [])
    adopted = {e["id"] for e in ev if e["event"] == "spec_adopted"}
    out = []
    for e in ev:
        if e["event"] == "arrival":
            oid = e.get("target")
        elif e["event"] == "spec_arrival" and e.get("id") in adopted:
            oid = e.get("id")
        else:
            continue
        t = e.get("sim_t")
        if t is None or not smp or oid not in boxes:
            out.append({"target": oid, "true_dist_m": None})
            continue
        s = min((p for p in smp if p.get("x") is not None), key=lambda p: abs(p["sim_t"] - t))
        x0, y0, x1, y1 = boxes[oid][:4]
        dx, dy = max(x0 - s["x"], 0.0, s["x"] - x1), max(y0 - s["y"], 0.0, s["y"] - y1)
        out.append({"target": oid, "event": e["event"], "true_dist_m": round((dx * dx + dy * dy) ** 0.5, 3)})
    return out


def episode_extra(f: Path, boxes: dict) -> dict:
    ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    cev = next((e.get("events", []) for e in ev if e["event"] == "contacts"), None)
    arr = arrivals_true_dist(ev, boxes)
    return {"contact_class": None if cev is None else contacts.episode_class(cev),
            "arrivals": arr, "arrival_true_gt_1m": any((a["true_dist_m"] or 0) > 1.0 for a in arr),
            "retries": sum(e["event"] == "approach_retry" for e in ev)}


def table(objects: Path, sweep: Path) -> list[dict]:
    objs = json.loads(objects.read_text())["objects"]
    boxes = {o["id"]: o["box"] for o in objs}
    keep, _ = floor_filter("v2.1")
    idx = cl.Index(cl.body_objects(objs, keep))
    rows = [r for r in et.rows(objects, sweep) if r["group"] in GROUPS]
    ext = {}
    for run in sorted(sweep.glob("L*_rep*_*/*/")):
        for task, x in a14.extras(run, idx).items():
            ext[(run.parent.name, task)] = x
        for f in sorted(run.glob("*_t*.jsonl")):
            ext.setdefault((run.parent.name, f.name.rsplit("_t", 1)[0]), {}).update(episode_extra(f, boxes))
    for r in rows:
        r.update(ext.get((f"L{int(r['L'])}_rep{r['rep']}_{r['group']}", r["task"]), {}))
    return rows


def cell(rs: list[dict]) -> dict:
    def med(k, f=lambda v: v):
        v = [f(r[k]) for r in rs if r.get(k) is not None]
        return round(st.median(v), 3) if v else None
    cls = [r.get("contact_class") for r in rs]
    return {"n": len(rs), "success": sum(bool(r["success"]) for r in rs), "false_arrival": sum(r["false_arrival"] for r in rs),
            "blocking_med": med("blocking"), "episode_sim_s_med": med("episode_sim_s"),
            "final_amcl_err_med": med("final_amcl_err_m"), "along_med": med("along_m"), "abs_cross_med": med("cross_m", abs),
            "min_clear_min": min((r["min_clear_m"] for r in rs if r.get("min_clear_m") is not None), default=None),
            "overlap_eps": sum(bool(r.get("overlap")) for r in rs),
            "contact_eps": cls.count("contact"), "near_contact_eps": cls.count("near"),
            "arrival_true_gt_1m_eps": sum(bool(r.get("arrival_true_gt_1m")) for r in rs),
            "retries": sum(r.get("retries", 0) for r in rs)}


def summarise(rows: list[dict]) -> dict:
    out = {"cells": {}, "per_task": {}}
    by = defaultdict(list)
    for r in rows:
        by[(r["group"], "info-desk" if r["task"] == "info-desk" else "main4")].append(r)
        out["per_task"].setdefault(f"{r['group']} {r['task']}", []).append(
            {k: r.get(k) for k in ("rep", "success", "false_arrival", "first_go_to", "expected", "blocking", "episode_sim_s",
                                   "cross_m", "contact_class", "arrival_true_gt_1m", "retries", "min_clear_m")})
    out["cells"] = {f"{g} {p}": cell(v) for (g, p), v in sorted(by.items())}
    s0 = defaultdict(list)
    for r in rows:
        if r["group"] == "S0":
            s0[r["task"]].append(r["first_go_to"])
    maj = {}
    for t, v in s0.items():
        top = max(v.count(x) for x in set(v))
        tied = {x for x in set(v) if v.count(x) == top}
        maj[t] = L1_S0_CHOICE[t] if len(tied) > 1 and L1_S0_CHOICE.get(t) in tied else sorted(tied)[0]
    m4 = lambda g: [r for r in rows if r["group"] == g and r["task"] in MAIN4]  # noqa: E731
    P = {}
    P["P1"] = {g: {"success": f"{sum(bool(r['success']) for r in m4(g))}/{len(m4(g))}",
                   "false_arrival": sum(r["false_arrival"] for r in m4(g)),
                   "hit": sum(bool(r["success"]) for r in m4(g)) >= 11 and sum(r["false_arrival"] for r in m4(g)) <= 1}
               for g in GROUPS}
    s1 = m4("S1-v2.2")
    k = sum(r["first_go_to"] == maj.get(r["task"]) for r in s1)
    P["P2"] = {"S0_majority": maj, "S1-v2.2": f"{k}/{len(s1)}", "hit": k >= 11,
               "S1g-v2.2 (recorded)": f"{sum(r['first_go_to'] == maj.get(r['task']) for r in m4('S1g-v2.2'))}/{len(m4('S1g-v2.2'))}"}
    dev = {g: sum(r["first_go_to"] != r["expected"] for r in m4(g)) for g in GROUPS}
    P["P3"] = {"deviation": dev, "hit": all(v == 0 for v in dev.values())}
    idk = [abs(r["cross_m"]) for r in rows if r["task"] == "info-desk" and r.get("cross_m") is not None]
    P["P4"] = {"info_desk_abs_cross_median": round(st.median(idk), 3) if idk else None, "n": len(idk),
               "hit": bool(idk) and st.median(idk) < 0.56}
    n5 = sum(bool(r.get("arrival_true_gt_1m")) for r in rows)
    P["P5"] = {"episodes": n5, "hit": n5 == 0}
    ce = {g: sum(r.get("contact_class") == "contact" for r in rows if r["group"] == g) for g in GROUPS}
    P["P6"] = {"contact_episodes": ce, "hit": ce["S1-v2.2"] <= ce["S0"]}
    out["predictions"] = P
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objects", type=Path)
    ap.add_argument("sweep", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    rows = table(a.objects, a.sweep)
    res = {"note": "事後分析 tables of E3; truth for evaluation only.", "summary": summarise(rows), "episodes": rows}
    a.out.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({k: res["summary"][k] for k in ("cells", "predictions")}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
