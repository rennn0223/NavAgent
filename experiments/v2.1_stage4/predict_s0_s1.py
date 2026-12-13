"""Predictions for L1 x {S0, S1} x L in {1, 2, 4, 8} s (Qwen4, sim-time latency control), committed before the runs
(user decision 2026-12-13). Stdlib. Calibration: the B-3b Qwen4 run (same model, same latency control, env v1.3),
so nothing from the speculation runs is used.

Per episode of the calibration run, every LLM call i has a sim duration d_i, the share s_i of it the robot stood
still, and a phase: (a) sent before the first goal, (b) between the first goal and the last arrival, (c) after the
last arrival (CONDITIONS.md, blocking wait share). Projection to a fixed L (the stop-share formula, per call):
    T(L)        = T + sum_i (L - d_i) * s_i
    stopped(L)  = stopped + sum_i (L - d_i) * s_i
    blocking(L) = sum_{i in a,b} L * s_i            (LLM-still time in phases a, b)
    post(L)     = sum_{i in c} L * s_i
S0 point predictions: medians over episodes of stopped/T, blocking/T, post/T, and of T.

S1 (speculation adopted, as expected from 49/49 first go_to = nearest candidate in B-3b):
  * Upper bound on the blocking share = S0's blocking(L)/T(L) (user: "以上限分析為上界").
  * Point estimate: during phase-(a) calls the robot drives, standing still only for the share s_drive measured on
    calls made while a goal was active in the calibration run (phase b/c calls with the robot driving), until
    the drive time D (the episode's moving time) is used up; after that it waits at the target (phase c, not
    blocking). blocking_S1 = min(n_a*L, D) * s_drive; saved = min(n_a*L, D) * (1 - s_drive);
    T_S1 = T(L) - saved.
    python3 experiments/v2.1_stage4/predict_s0_s1.py --out experiments/v2.1_stage4/predictions_s0_s1.json
"""
import argparse
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
from timing import Clock, still  # noqa: E402

CALIB = "20261213T063635Z_38f0608f"   # B-3b Qwen4
LS = (1.0, 2.0, 4.0, 8.0)


def episode(path: Path):
    ev = [json.loads(x) for x in path.read_text().splitlines()]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), None)
    if not smp or len(smp) < 2:
        return None
    ck = Clock(smp)
    sim = [ck.sim(s["tw"]) for s in smp]
    T = sim[-1] - sim[0]
    stopped = sum(b - a for s, a, b in zip(smp, sim, sim[1:]) if still(s))
    moving = T - stopped
    goals = [e["at"] for e in ev if e["event"] == "goal"]
    arr = [e["at"] for e in ev if e["event"] == "arrival"]
    t_goal, t_arr = (goals[0] if goals else float("inf")), (arr[-1] if arr else float("inf"))
    calls = []
    for d in (e for e in ev if e["event"] == "decision"):
        inside = [s for s in smp if d["t_send"] <= s["tw"] <= d["t_done"]]
        sf = sum(still(s) for s in inside) / len(inside) if inside else 1.0
        phase = "a" if d["t_send"] < t_goal else ("c" if d["t_send"] >= t_arr else "b")
        driving = bool(inside) and any(s["nav"] == "active" for s in inside)
        calls.append({"d": ck.sim(d["t_done"]) - ck.sim(d["t_send"]), "s": sf, "phase": phase, "driving": driving})
    return {"name": path.stem, "T": T, "stopped": stopped, "moving": moving, "calls": calls}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=Path, default=ROOT / "experiments" / "nav2_agent" / "runs")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    eps = [e for e in (episode(p) for p in sorted((a.runs / CALIB).glob("*_t*.jsonl"))) if e]
    drive_calls = [c for e in eps for c in e["calls"] if c["driving"]]
    s_drive = sum(c["d"] * c["s"] for c in drive_calls) / sum(c["d"] for c in drive_calls)
    out = {"calibration_run": CALIB, "episodes": len(eps), "s_drive": round(s_drive, 3),
           "n_a_mean": round(st.mean(sum(c["phase"] == "a" for c in e["calls"]) for e in eps), 2), "cells": {}}
    for L in LS:
        s0 = {"T": [], "stop": [], "block": [], "post": []}
        s1 = {"T": [], "block": [], "saved": []}
        for e in eps:
            extra = sum((L - c["d"]) * c["s"] for c in e["calls"])
            T = e["T"] + extra
            block = sum(L * c["s"] for c in e["calls"] if c["phase"] in "ab")
            post = sum(L * c["s"] for c in e["calls"] if c["phase"] == "c")
            s0["T"].append(T); s0["stop"].append((e["stopped"] + extra) / T)
            s0["block"].append(block / T); s0["post"].append(post / T)
            n_a = sum(c["phase"] == "a" for c in e["calls"])
            drive = min(n_a * L, e["moving"])
            saved = drive * (1 - s_drive)
            T1 = T - saved
            # S1 blocking: still share while driving during (a), plus (b) calls as in S0
            b1 = drive * s_drive + sum(L * c["s"] for c in e["calls"] if c["phase"] == "b")
            s1["T"].append(T1); s1["block"].append(b1 / T1); s1["saved"].append(saved)
        q = lambda v: {"mean": round(st.mean(v), 3), "median": round(st.median(v), 3)}
        out["cells"][str(L)] = {
            "S0": {"episode_sim_s": q(s0["T"]), "stop_share": q(s0["stop"]), "blocking_share": q(s0["block"]),
                   "post_arrival_share": q(s0["post"])},
            "S1": {"blocking_share_upper_bound": q(s0["block"]), "blocking_share_point": q(s1["block"]),
                   "episode_sim_s_point": q(s1["T"]), "saved_sim_s_point": q(s1["saved"])}}
    a.out.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
