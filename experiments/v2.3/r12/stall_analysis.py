"""Round 13 decision 1 (2026-12-16): near-goal stall, joined offline from
  - probe runs with --trace (approach_probe.py --plan stall): 4 Hz truth + AMCL pose, goals;
  - DWB evaluations and controller commands (dwb_eval_record.py);
  - Nav2 log lines "Failed to make progress" (from the line where the probes started).
Per failure: the 10 s window before it, the AMCL distance to the goal, the commands DWB sent (sign changes of w, |v|),
true rotation, and which trajectory class won (in-place rotation vs forward) and why (per-critic weighted scores of the
best rotation vs the best forward trajectory). Also, over all evaluations, the winner class by distance-to-goal band.

    python3 stall_analysis.py PROBES.jsonl EVAL.jsonl NAV.log START_LINE --out OUT.json
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import re
import statistics as st

BANDS = [(0.0, 0.10), (0.10, 0.13), (0.13, 0.2), (0.2, 0.5), (0.5, 99)]


def weighted(t):
    return {k: round(v[0] * v[1], 3) for k, v in t["scores"].items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("probes")
    ap.add_argument("eval")
    ap.add_argument("navlog")
    ap.add_argument("start_line", type=int)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    runs = [json.loads(x) for x in open(a.probes)]
    ev, cmd = [], []
    for x in open(a.eval):
        e = json.loads(x)
        (cmd if "cmd" in e else ev).append(e)
    lines = open(a.navlog, errors="replace").read().splitlines()[a.start_line:]
    fails = [float(m.group(1)) for x in lines
             for m in [re.search(r"\[(\d{10}\.\d+)\] \[carter1\.controller_server\]: Failed to make progress", x)] if m]
    # distance to the current goal at a wall time, from the probe traces
    tl = []
    for r in runs:
        for row in r["trace"]["rows"]:
            tw, x, y, yaw, ex, ey, eyaw, gn = row
            g = r["goals"][max(gn, 1) - 1] if r["goals"] else None
            if g:
                tl.append((tw, math.dist((ex, ey), (g["x"], g["y"])), r["block"], r["rep"], yaw))
    tl.sort()
    tws = [t[0] for t in tl]

    def at(tw):
        i = bisect.bisect_right(tws, tw) - 1
        return tl[i] if i >= 0 and tw - tl[i][0] < 0.6 else None

    bands = {f"{lo:.2f}-{hi:.2f}": {"n": 0, "rot": 0, "fwd": 0, "zero": 0, "other": 0} for lo, hi in BANDS}
    for e in ev:
        p = at(e["tw"])
        if not p or "best_traj" not in e:
            continue
        b = next(f"{lo:.2f}-{hi:.2f}" for lo, hi in BANDS if lo <= p[1] < hi)
        bt = e["best_traj"]
        cls = ("zero" if abs(bt["vx"]) <= 0.01 and abs(bt["wz"]) <= 0.01 else "rot" if abs(bt["vx"]) <= 0.01
               else "fwd" if bt["vx"] > 0.01 else "other")
        bands[b]["n"] += 1
        bands[b][cls] += 1
    per_fail = []
    for t in fails:
        p = at(t)
        if not p:
            continue
        w_ev = [e for e in ev if t - 10 <= e["tw"] <= t and "best_traj" in e]
        w_cmd = [c["cmd"] for c in cmd if t - 10 <= c["tw"] <= t]
        w_tr = [x for x in tl if t - 10 <= x[0] <= t]
        rot_true = sum(abs(math.atan2(math.sin(b[4] - a_[4]), math.cos(b[4] - a_[4]))) for a_, b in zip(w_tr, w_tr[1:]))
        ws = [c[1] for c in w_cmd if abs(c[1]) > 0.005]
        flips = sum(1 for u, v in zip(ws, ws[1:]) if (u > 0) != (v > 0))
        margins, why = [], []
        for e in w_ev:
            if "best_rot" in e and "best_fwd" in e:
                margins.append(round(e["best_fwd"]["total"] - e["best_rot"]["total"], 3))
        last = next((e for e in reversed(w_ev) if "best_rot" in e and "best_fwd" in e), None)
        per_fail.append({
            "probe": f"{p[2]} rep{p[3]}", "dist_to_goal_m": round(p[1], 3),
            "cmd_n": len(w_cmd), "cmd_abs_v_med": round(st.median(abs(c[0]) for c in w_cmd), 4) if w_cmd else None,
            "cmd_abs_w_med": round(st.median(abs(c[1]) for c in w_cmd), 4) if w_cmd else None,
            "w_sign_flips": flips, "true_rotation_deg": round(math.degrees(rot_true), 1),
            "winner_rot_share": round(sum(abs(e["best_traj"]["vx"]) <= 0.01 for e in w_ev) / len(w_ev), 3) if w_ev else None,
            "fwd_minus_rot_total_med": st.median(margins) if margins else None,
            "last_eval": None if last is None else {"rot": {"v": [last["best_rot"]["vx"], last["best_rot"]["wz"]],
                                                            "weighted": weighted(last["best_rot"]), "total": last["best_rot"]["total"]},
                                                    "fwd": {"v": [last["best_fwd"]["vx"], last["best_fwd"]["wz"]],
                                                            "weighted": weighted(last["best_fwd"]), "total": last["best_fwd"]["total"]}}})
    res = {"note": "round 13 stall diagnosis probes (Nav2 goals only, not experiment episodes)",
           "probes": [{"block": r["block"], "rep": r["rep"], "result": r["result"], "max_recoveries": r["max_recoveries"],
                       "wall_s": r["wall_s"], "end_est_dist_m": r["end_est_dist_m"]} for r in runs],
           "n_failures": len(fails), "failures": per_fail, "winner_by_distance_band": bands}
    open(a.out, "w").write(json.dumps(res, indent=1) + "\n")
    print(json.dumps({k: res[k] for k in ("n_failures", "winner_by_distance_band")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
