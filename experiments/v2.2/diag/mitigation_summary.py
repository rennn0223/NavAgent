"""Summarise the STUCK mitigation probes (user request 2026-12-14 round 2, item 3). Probes only: no LLM, Nav2 goals
only, not part of any experiment. Truth is used for diagnosis only.

Reached Sofa6 two ways: Nav2 SUCCEEDED within the watch window, and the estimated (AMCL) pose within REACH_M of the
Sofa6 goal pose (stand-in for the agent's proximity arrival, which uses the estimated pose and does not need Nav2
success; the true pose is off by ~0.3 m here, so a truth threshold undercounted arrivals Nav2 reported).
final_true_dist_m stays a truth field (diagnosis only). "arrived" = either of the two: Nav2 can report SUCCEEDED
with the estimated pose 0.38 m from the goal (navfn tolerance 0.5 moves the path end when the goal is in high cost). Times are simulated s after
the switch (for backup: including the stop and the 0.3 m back-up).

    python3 experiments/v2.2/diag/mitigation_summary.py RUN_C_DIR RUN_A_NEAR_DIR
"""
import glob
import json
import math
import statistics as st
import sys
from pathlib import Path

REACH_M = 0.4


def one(path):
    r = json.loads(Path(path).read_text())
    s = r["summary"]
    if "switch" not in r:
        return {"file": Path(path).name, "variant": r["variant"], "mode": r["mode"], "error": s.get("error")}
    g6 = r["goals"]["sofa6"]
    t_sw = r["switch"]["sim_t"]
    reach_t = next((round(x["sim_t"] - t_sw, 2) for x in r["samples"] if x["sim_t"] is not None and x["ex"] is not None
                    and x["sim_t"] >= t_sw and math.hypot(x["ex"] - g6[0], x["ey"] - g6[1]) <= REACH_M), None)
    return {"file": Path(path).name, "variant": r["variant"], "mode": r["mode"], "a_trigger": r.get("a_trigger", "succeeded"),
            "d_sofa9_at_switch": r["switch"]["d_sofa9_est"], "nav2_succeeded_s": s.get("succeeded_after_switch_s"),
            "reached_s": reach_t, "max_recoveries": s["max_recoveries"], "sofa6_status": s["sofa6_status"],
            "sofa6_error": s["sofa6_error"][0], "final_true_dist_m": s["final_true_dist_to_sofa6_m"],
            "backup": s.get("backup")}


def cell(rows):
    ok = [x for x in rows if "error" not in x]
    reach = [x["reached_s"] for x in ok if x["reached_s"] is not None]
    arr = [min(t for t in (x["reached_s"], x["nav2_succeeded_s"]) if t is not None) for x in ok
           if x["reached_s"] is not None or x["nav2_succeeded_s"] is not None]
    succ = [x["nav2_succeeded_s"] for x in ok if x["nav2_succeeded_s"] is not None]
    return {"n": len(rows), "trigger_failed": len(rows) - len(ok), "arrived": len(arr),
            "arrived_s_median": None if not arr else round(st.median(arr), 1), "reached": len(reach), "nav2_succeeded": len(succ),
            "reached_s_median": None if not reach else round(st.median(reach), 1),
            "recoveries": [x["max_recoveries"] for x in ok], "err_208": sum(1 for x in ok if x["sofa6_error"] == 208),
            "err_104": sum(1 for x in ok if x["sofa6_error"] == 104)}


def main(c_dir, a_dir):
    out = {"note": "Probes only (no LLM; not part of any experiment). Post-hoc diagnosis; truth for evaluation only.",
           "reach_m": REACH_M, "cells": {}, "trials": []}
    for d, mode in ((a_dir, "A"), (c_dir, "C")):
        for v in ("base", "backup", "offset", "padding"):
            rows = [one(f) for f in sorted(glob.glob(f"{d}/{v}_{mode}_*.json"))]
            if rows:
                out["cells"][f"{v}/{mode}"] = cell(rows)
                out["trials"] += rows
    # first-run A trials (trigger = Nav2 SUCCEEDED at Sofa9): supplementary, shows the Sofa9 goal not finishing
    sup = [one(f) for f in sorted(glob.glob(f"{c_dir}/*_A_*.json"))]
    out["supplementary_A_succeeded_trigger"] = {v: cell([x for x in sup if x["variant"] == v]) for v in ("base", "backup", "offset", "padding")
                                                if any(x["variant"] == v for x in sup)}
    dest = Path(__file__).with_name("mitigation_summary.json")
    dest.write_text(json.dumps(out, indent=1) + "\n")
    for k, c in out["cells"].items():
        print(k, c)
    print("supplementary A (Nav2-succeeded trigger):")
    for k, c in out["supplementary_A_succeeded_trigger"].items():
        print(" ", k, c)


if __name__ == "__main__":
    main(*sys.argv[1:3])
