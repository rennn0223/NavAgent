"""E1 / E2 tables (environment v1.4 baselines, user decision 2026-12-14 round 5). Logs only; truth for evaluation (NTB-6).

Per episode: episode_table.rows (success, false arrival from classify.py, first go_to, expected, final AMCL error, sim time)
plus: final AMCL error split along / across the direction of travel over the last 1 m of the true path; minimum body
clearance and 外框重疊 (footprint clearance <= 0; clearance.py, true yaw when logged, swept headings otherwise);
contact episodes (summary.contacts.contact_events > 0; absent before v1.4).

    python3 experiments/v2.3/env_v1.4/analyze_v14.py OBJECTS_JSON --e1 RUNS/v14_E1 --v22 RUNS/v22 [--e2 RUNS/v14_E2] --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "experiments" / "v2.2"))
sys.path.insert(0, str(ROOT / "experiments" / "v2.3" / "diag"))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
import clearance as cl  # noqa: E402
import episode_table as et  # noqa: E402
from memory_versions import floor_filter  # noqa: E402

GROUPS = ("S0", "S1-v2.2")


def along_cross(samples: list[dict], gt: dict, est: dict, back_m: float = 1.0) -> tuple[float, float] | tuple[None, None]:
    """Signed final error (est - truth) along the last back_m of the true path and across it (left positive)."""
    pts = [(s["x"], s["y"]) for s in samples if s.get("x") is not None]
    if len(pts) < 2 or not gt or not est:
        return None, None
    end, d, k = pts[-1], 0.0, len(pts) - 1
    while k > 0 and d < back_m:
        d += math.dist(pts[k], pts[k - 1])
        k -= 1
    if d < 0.2:
        return None, None
    h = math.atan2(end[1] - pts[k][1], end[0] - pts[k][0])
    dx, dy = est["x"] - gt["x"], est["y"] - gt["y"]
    return round(dx * math.cos(h) + dy * math.sin(h), 3), round(-dx * math.sin(h) + dy * math.cos(h), 3)


def extras(run: Path, idx: cl.Index) -> dict:
    out = {}
    for f in sorted(run.glob("*_t*.jsonl")):
        ev = {}
        for line in f.read_text().splitlines():
            if line.strip():
                e = json.loads(line)
                ev[e["event"]] = e
        if "summary" not in ev or "samples" not in ev:
            continue
        s, smp = ev["summary"], ev["samples"]["samples"]
        y0 = math.radians(ev["start"]["task"]["start"]["yaw_deg"])
        if smp and smp[0].get("yaw") is not None:
            poses = [(p["t"], p["x"], p["y"], p["yaw"]) for p in smp if p.get("x") is not None]
        else:
            poses = cl.swept_poses(smp, y0, (s.get("final_gt") or {}).get("yaw"))
        mc = cl.min_clearance(idx, poses)
        al, cr = along_cross(smp, s.get("final_gt"), s.get("final_est"))
        c = s.get("contacts")
        out[f.name.rsplit("_t", 1)[0]] = {"along_m": al, "cross_m": cr, "min_clear_m": mc["footprint"]["clearance_m"],
                                          "overlap": mc["footprint"]["clearance_m"] <= 0,
                                          "contact": None if c is None else c["contact_events"] > 0}
    return out


def table(objects: Path, sweep: Path) -> list[dict]:
    keep, _ = floor_filter("v2.1")
    idx = cl.Index(cl.body_objects(json.loads(objects.read_text())["objects"], keep))
    rows = [r for r in et.rows(objects, sweep) if r["group"] in GROUPS and r["L"] in (4.0, 8.0)]
    ext = {}
    for run in sorted(sweep.glob("L*_rep*_*/*/")):
        for task, x in extras(run, idx).items():
            ext[(run.parent.name, task)] = x
    for r in rows:
        r.update(ext.get((f"L{int(r['L'])}_rep{r['rep']}_{r['group']}", r["task"]), {}))
    return rows


def cell(rs: list[dict]) -> dict:
    def med(k):
        v = [r[k] for r in rs if r.get(k) is not None]
        return round(st.median(v), 3) if v else None
    con = [r["contact"] for r in rs if r.get("contact") is not None]
    return {"n": len(rs), "success": sum(bool(r["success"]) for r in rs), "false_arrival": sum(r["false_arrival"] for r in rs),
            "final_amcl_err_med": med("final_amcl_err_m"), "along_med": med("along_m"), "cross_med": med("cross_m"),
            "min_clear_min": min((r["min_clear_m"] for r in rs if r.get("min_clear_m") is not None), default=None),
            "min_clear_med": med("min_clear_m"), "overlap_eps": sum(bool(r.get("overlap")) for r in rs),
            "contact_eps": sum(con) if con else None, "episode_sim_s_med": med("episode_sim_s")}


def summarise(rows: list[dict]) -> dict:
    by = defaultdict(list)
    for r in rows:
        main = "info-desk" if r["task"] == "info-desk" else "main4"
        by[f"L{int(r['L'])} {r['group']} {main}"].append(r)
    out = {k: cell(v) for k, v in sorted(by.items())}
    s0 = defaultdict(list)
    for r in rows:
        if r["group"] == "S0":
            s0[r["task"]].append(r["first_go_to"])
    maj = {t: max(set(v), key=v.count) for t, v in s0.items()}
    s1 = [r for r in rows if r["group"] == "S1-v2.2" and r["task"] != "info-desk"]
    out["S1_first_eq_S0_majority_main4"] = f"{sum(r['first_go_to'] == maj.get(r['task']) for r in s1)}/{len(s1)}"
    for g in GROUPS:
        m = [r for r in rows if r["group"] == g and r["task"] != "info-desk"]
        out[f"deviation_{g}_main4"] = f"{sum(r['first_go_to'] != r['expected'] for r in m)}/{len(m)}"
    idk = [r["final_amcl_err_m"] for r in rows if r["task"] == "info-desk" and r["final_amcl_err_m"] is not None]
    out["info_desk_final_amcl_err_median"] = round(st.median(idk), 3) if idk else None
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("objects", type=Path)
    ap.add_argument("--e1", type=Path)
    ap.add_argument("--v22", type=Path)
    ap.add_argument("--e2", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    res = {"note": "事後分析 tables; truth for evaluation only."}
    for name, d in (("v2.2", a.v22), ("E1", a.e1), ("E2", a.e2)):
        if d and d.exists():
            rows = table(a.objects, d)
            res[name] = {"summary": summarise(rows), "episodes": rows}
    a.out.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n")
    for name in ("v2.2", "E1", "E2"):
        if name in res:
            print(name, json.dumps(res[name]["summary"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
