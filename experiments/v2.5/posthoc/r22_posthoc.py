"""Round-22 post-hoc analysis (stdlib; no model request, no simulator). Labelled 事後分析 in RESULTS_r22_posthoc.md.

1. clean pairs: (task, rep) [per L] where none of the four groups fell back or ended STUCK; recompute episode time
   and decision sameness against AS0 on those pairs only. Input: the committed per-episode CSVs.
2. contacts: per contact pair (contacts.episode_class rule: max_impulse > 0 or min_separation <= 0), the object, the
   robot pose at t_found (simulator truth, evaluation only, NTB-6), how far along the driven path it happened
   (progress = path length driven so far / total), and the distance to the goal pose. Input: raw run directory
   (not in the repo); output is derived data only.

    /usr/bin/python3 experiments/v2.5/posthoc/r22_posthoc.py clean OUT.json
    /usr/bin/python3 experiments/v2.5/posthoc/r22_posthoc.py contacts RUN_ROOT OUT.json
"""
from __future__ import annotations

import csv
import json
import math
import re
import statistics as st
import sys
from pathlib import Path

G4 = ("SIS1g", "SIS0", "A", "AS0")
HERE = Path(__file__).resolve().parent
RES = HERE.parent / "results"
CELL = re.compile(r"rep(\d)_(\w+?)_L(\w+)/")


def med(v):
    v = [x for x in v if x is not None]
    return round(st.median(v), 2) if v else None


def load(path: Path) -> list[dict]:
    out = []
    for r in csv.DictReader(path.open()):
        r["rep"] = int(r["rep"])
        r["goals"] = json.loads(r["goals"]) if r["goals"] else []
        r["success"] = r["success"] == "True"
        for k in ("episode_sim_s", "wall_s"):
            r[k] = float(r[k]) if r[k] not in ("", "None") else None
        out.append(r)
    return out


def clean_pairs(R: list[dict], answerable=None) -> dict:
    """R: one L only. A (task, rep) is clean when all four groups are present, none has a fallback, none ended STUCK.
    answerable: optional set of task ids for the answerable-only sameness count."""
    by = {}
    for r in R:
        by.setdefault((r["task"], r["rep"]), {})[r["group"]] = r
    keys = sorted(k for k, g in by.items() if set(g) >= set(G4)
                  and all(not g[x]["fallback"] and g[x]["status"] != "STUCK" for x in G4))
    dropped = sorted(f"{t}/rep{n}" for (t, n), g in by.items() if (t, n) not in keys)
    out = {"pairs": len(keys), "of": len(by), "dropped": dropped}
    out["median_sim_s"] = {g: med([by[k][g]["episode_sim_s"] for k in keys]) for g in G4}
    out["median_wall_s"] = {g: med([by[k][g]["wall_s"] for k in keys]) for g in G4}
    out["median_diff_vs_SIS1g_sim_s"] = {g: med([by[k][g]["episode_sim_s"] - by[k]["SIS1g"]["episode_sim_s"]
                                                 for k in keys]) for g in G4[1:]}
    out["median_diff_vs_SIS1g_wall_s"] = {g: med([by[k][g]["wall_s"] - by[k]["SIS1g"]["wall_s"] for k in keys])
                                          for g in G4[1:]}
    same = {}
    for g in G4[:3]:
        ks = [k for k in keys if answerable is None or k[0] in answerable]
        same[g] = [sum(by[k][g]["goals"] == by[k]["AS0"]["goals"] for k in ks), len(ks)]
    out["same_goals_vs_AS0"] = same
    out["success"] = {g: [sum(by[k][g]["success"] for k in keys), len(keys)] for g in G4}
    return out


def clean_all() -> dict:
    si9 = load(RES / "r19" / "r19_si9_episodes.csv")
    b12 = load(RES / "r21" / "r21_bank12b_episodes.csv")
    ans = {r["task"] for r in b12} - {"B1390", "B1412"}
    return {"si9_L4": clean_pairs([r for r in si9 if r["L"] == "4"]),
            "si9_L8": clean_pairs([r for r in si9 if r["L"] == "8"]),
            "bank12b": clean_pairs(b12, ans)}


def short(prim: str) -> str:
    """Object prim path -> the scene object it belongs to (the /World/office child), e.g.
    /World/office/SM_DoorEntrance_door_L/SM_DoorEntrance -> SM_DoorEntrance_door_L."""
    p = prim.split("/")
    return p[3] if len(p) > 3 and p[2] == "office" else prim


def pose_at(samples: list[dict], t: float):
    """Nearest sample (by sim_t) and path length driven up to it."""
    best, dist, d = None, 0.0, 0.0
    prev = None
    for s in samples:
        if prev is not None:
            d += math.hypot(s["x"] - prev["x"], s["y"] - prev["y"])
        if best is None or abs(s["sim_t"] - t) < abs(best[0]["sim_t"] - t):
            best = (s, d)
        prev = s
    return best


def path_len(samples):
    return sum(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(samples, samples[1:]))


def episode_contacts(ev: list[dict]) -> list[dict]:
    samples = next((e["samples"] for e in ev if e["event"] == "samples"), [])
    goals = [e for e in ev if e["event"] in ("goal", "spec_goal") and e.get("pose")]
    pairs = [p for e in ev if e["event"] == "contacts" for p in e["events"]
             if p.get("type") == "pair" and (p.get("max_impulse", 0.0) > 0 or p.get("min_separation", 1.0) <= 0)]
    if not samples or not pairs:
        return []
    total = path_len(samples) or 1.0
    seen = {}
    for p in pairs:
        p["t_found"] = p["t_found"] if p.get("t_found") is not None else p["sim_t"]
    for p in sorted(pairs, key=lambda p: p["t_found"]):
        obj = short(p["other"])
        if obj in seen:
            continue
        s, d = pose_at(samples, p["t_found"])
        g = None
        for e in goals:
            if e.get("sim_t") is None or e["sim_t"] <= p["t_found"]:
                g = e["pose"]
        g = g or (goals[-1]["pose"] if goals else None)
        seen[obj] = {"object": obj, "t_rel_s": round(p["t_found"] - samples[0]["sim_t"], 2),
                     "x": round(s["x"], 2), "y": round(s["y"], 2), "progress": round(d / total, 2),
                     "driven_m": round(d, 1), "path_m": round(total, 1),
                     "to_goal_m": round(math.hypot(s["x"] - g["x"], s["y"] - g["y"]), 1) if g else None}
    return list(seen.values())


def contacts_all(root: Path) -> dict:
    eps = []
    for f in sorted(root.glob("rep*/*/*/*_t0.jsonl")):
        m = CELL.search(str(f.relative_to(root)) + "/")
        if not m:
            continue
        ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
        summ = next(e for e in ev if e["event"] == "summary")
        eps.append({"task": summ["task"], "group": m.group(2), "rep": int(m.group(1)),
                    "class": (summ.get("contacts") or {}).get("episode_class"), "contacts": episode_contacts(ev)})
    per = {}
    for e in eps:
        c = per.setdefault(e["task"], {}).setdefault(e["group"], {"contact": 0, "near": 0, "n": 0})
        c["n"] += 1
        if e["class"] in ("contact", "near"):
            c[e["class"]] += 1
    objs = {}
    for e in eps:
        for c in e["contacts"]:
            o = objs.setdefault(c["object"], {"episodes": 0, "tasks": set(), "x": [], "y": [], "progress": [],
                                               "to_goal_m": []})
            o["episodes"] += 1
            o["tasks"].add(e["task"])
            for k in ("x", "y", "progress", "to_goal_m"):
                o[k].append(c[k])
    objs = {k: {"episodes": v["episodes"], "tasks": sorted(v["tasks"]), "x_med": med(v["x"]), "y_med": med(v["y"]),
                "progress_med": med(v["progress"]), "progress_min": min(v["progress"]),
                "progress_max": max(v["progress"]), "to_goal_m_med": med(v["to_goal_m"])}
            for k, v in sorted(objs.items())}
    return {"episodes": len(eps), "per_task_group": per, "objects": objs,
            "episode_list": [e for e in eps if e["contacts"]]}


def main(argv=None) -> int:
    a = argv or sys.argv[1:]
    if a[0] == "clean":
        out, data = Path(a[1]), clean_all()
    else:
        out, data = Path(a[2]), contacts_all(Path(a[1]))
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({k: v for k, v in data.items() if k not in ("episode_list", "per_task_group")},
                     ensure_ascii=False)[:5000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
