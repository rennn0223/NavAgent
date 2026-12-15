"""Round 10 item C: summary tables of approach_probe.py output (not part of any experiment; truth for evaluation).

    python3 summarize_probe.py PROBE.jsonl --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import statistics as st
from collections import defaultdict
from pathlib import Path


def summarize(rows: list[dict]) -> dict:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        key = (r["block"], r["object"], r["rule"]) if r["block"] != "others" else ("others", "*", r["rule"])
        groups[key].append(r)
    out = []
    for (block, obj, rule), rs in groups.items():
        mc = [r["min_clearance_drive"]["clearance_m"] for r in rs if r.get("min_clearance_drive")]
        out.append({"block": block, "object": obj, "rule": rule, "n": len(rs), "reached": sum(r["reached"] for r in rs),
                    "recoveries_median": st.median(r["max_recoveries"] or 0 for r in rs),
                    "recoveries_max": max(r["max_recoveries"] or 0 for r in rs),
                    "wall_s_median": round(st.median(r["wall_s"] for r in rs), 1),
                    "min_clearance_m": min(mc) if mc else None,
                    "retries_used": sum(r["retries_used"] for r in rs),
                    "true_dist_median": round(st.median(r["end_true_dist_m"] for r in rs), 3),
                    "est_dist_median": round(st.median(r["end_est_dist_m"] for r in rs), 3),
                    "true_dist_gt_1m": sum(r["end_true_dist_m"] > 1.0 for r in rs),
                    "reached_but_true_gt_1m": sum(r["reached"] and r["end_true_dist_m"] > 1.0 for r in rs),
                    "first_goals": sorted({(g["x"], g["y"]) for r in rs for g in r["goals"][:1]}),
                    "contact_pairs_impulse_gt0": sum(1 for r in rs for c in r["contacts"]
                                                     if c["type"] == "pair" and c["max_impulse"] > 0)})
    return {"groups": out, "total_runs": len(rows),
            "true_dist_gt_1m": sum(r["end_true_dist_m"] > 1.0 for r in rows),
            "reached_but_true_gt_1m": sum(r["reached"] and r["end_true_dist_m"] > 1.0 for r in rows)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("probe", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    rows = [json.loads(l) for l in a.probe.read_text().splitlines() if l.strip()]
    s = summarize(rows)
    a.out.write_text(json.dumps(s, indent=1) + "\n")
    for g in s["groups"]:
        print(f"{g['block']:<10}{g['object'][:26]:<27}{g['rule']:<20}{g['reached']}/{g['n']}  rec med {g['recoveries_median']} "
              f"max {g['recoveries_max']}  t {g['wall_s_median']}s  minclr {g['min_clearance_m']}  retries {g['retries_used']}  "
              f"true {g['true_dist_median']} est {g['est_dist_median']}  >1m {g['true_dist_gt_1m']}  goals {g['first_goals'][:3]}")
    print("true > 1.0 m:", s["true_dist_gt_1m"], "of", s["total_runs"], "; reached but true > 1.0 m:", s["reached_but_true_gt_1m"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
