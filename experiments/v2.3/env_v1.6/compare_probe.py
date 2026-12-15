"""Round 11: v1.6 (and v1.7 check g) pure-navigation probes next to the round 10 v1.5 runs of the same targets.
Not part of any experiment; truth for evaluation only (NTB-6).

Per (task, object): reached, recoveries (median / max), time median, min footprint clearance, true / AMCL distance
to the box at the end, contact and near-contact runs (CONDITIONS.md definition, contacts.episode_class), and the end
AMCL error (estimate - truth) along / across the true heading and in heading.
v1.5 rows: reception P2 + retry 2 (5 runs); info-desk P2 without retry (3; round 10 ran no retry variant there, and
no retry was used by any P2 + retry 2 run); Sofa11 / Sofa9 / Sofa8 P2 (1 each).

    python3 compare_probe.py --v15 R10.jsonl --new NEW.jsonl [--new-label v1.6] --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "nav2_agent"))
import contacts  # noqa: E402

KEYS = [("reception-from-c2", "SM_ReceptionInscription2"), ("info-desk", "SM_InformationDesk_A_232"),
        ("sofa-from-c3", "SM_Sofa11_333"), ("sofa-behind", "SM_Sofa9_331"), ("sofa-from-c2", "SM_Sofa8_330")]
V15_RULE = {"reception-from-c2": "path-binned+retry2"}   # others: path-binned


def end_error(gt: list[float], est: list[float]) -> dict:
    """Estimate minus truth, split along / across the true heading (m) and heading (deg, wrapped)."""
    dx, dy = est[0] - gt[0], est[1] - gt[1]
    c, s = math.cos(gt[2]), math.sin(gt[2])
    dh = math.degrees(math.atan2(math.sin(est[2] - gt[2]), math.cos(est[2] - gt[2])))
    return {"along": round(dx * c + dy * s, 3), "cross": round(-dx * s + dy * c, 3), "head": round(dh, 2)}


def row_summary(rs: list[dict]) -> dict:
    mc = [r["min_clearance_drive"]["clearance_m"] for r in rs if r.get("min_clearance_drive")]
    cls = [contacts.episode_class(r.get("contacts", [])) for r in rs]
    errs = [end_error(r["end_gt"], r["end_est"]) for r in rs]
    med = lambda k: round(st.median(e[k] for e in errs), 3) if errs else None  # noqa: E731
    return {"n": len(rs), "reached": sum(r["reached"] for r in rs),
            "recoveries_median": st.median(r["max_recoveries"] or 0 for r in rs),
            "recoveries_max": max(r["max_recoveries"] or 0 for r in rs),
            "wall_s_median": round(st.median(r["wall_s"] for r in rs), 1),
            "min_clearance_m": round(min(mc), 3) if mc else None,
            "true_dist_median": round(st.median(r["end_true_dist_m"] for r in rs), 3),
            "est_dist_median": round(st.median(r["end_est_dist_m"] for r in rs), 3),
            "true_dist_gt_1m": sum(r["end_true_dist_m"] > 1.0 for r in rs),
            "contact_runs": cls.count("contact"), "near_contact_runs": cls.count("near"),
            "retries_used": sum(r["retries_used"] for r in rs),
            "end_err_median": {"along": med("along"), "cross": med("cross"), "head": med("head")},
            "end_err_runs": errs}


def compare(v15: list[dict], new: list[dict]) -> list[dict]:
    old_by, new_by = defaultdict(list), defaultdict(list)
    for r in v15:
        if r["rule"] == V15_RULE.get(r["task"], "path-binned"):
            old_by[(r["task"], r["object"])].append(r)
    for r in new:
        new_by[(r["task"], r["object"])].append(r)
    return [{"task": t, "object": o, "v1.5": row_summary(old_by[(t, o)]) if old_by[(t, o)] else None,
             "new": row_summary(new_by[(t, o)]) if new_by[(t, o)] else None} for t, o in KEYS if new_by[(t, o)]]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--v15", type=Path, required=True)
    ap.add_argument("--new", type=Path, required=True)
    ap.add_argument("--new-label", default="v1.6")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    load = lambda p: [json.loads(x) for x in p.read_text().splitlines() if x.strip()]  # noqa: E731
    rows = compare(load(a.v15), load(a.new))
    a.out.write_text(json.dumps({"new_label": a.new_label, "rows": rows}, indent=1) + "\n")
    for r in rows:
        for lab, s in (("v1.5", r["v1.5"]), (a.new_label, r["new"])):
            if s:
                print(f"{r['task']:<18}{lab:<5} {s['reached']}/{s['n']} rec {s['recoveries_median']}({s['recoveries_max']}) "
                      f"t {s['wall_s_median']} clr {s['min_clearance_m']} dist {s['true_dist_median']}/{s['est_dist_median']} "
                      f">1m {s['true_dist_gt_1m']} c/n {s['contact_runs']}/{s['near_contact_runs']} err {s['end_err_median']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
