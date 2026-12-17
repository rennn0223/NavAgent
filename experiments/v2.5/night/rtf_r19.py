"""Round-20 post-hoc analysis of the round-19 'real' segment (user request 2026-12-17, part 1 item 2): the real-time
factor (sim seconds / wall seconds) while a model call is in flight and while none is, per group, and the GPU
utilisation in the same two windows.

A call window is [t_send, t_done] of a 'decision' event (wall clock). Episode samples carry both clocks ('tw' wall,
'sim_t' sim); each interval between two consecutive samples is assigned to 'call' when its wall midpoint lies in a call
window, else 'idle'. resources.jsonl (one row per ~1 s, wall 't') is assigned the same way, using all call windows of
the run directory; rows outside every episode's sample span are dropped.

    /usr/bin/python3 experiments/v2.5/night/rtf_r19.py RUN_ROOT OUT.json
"""
from __future__ import annotations

import json
import re
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

CELL = re.compile(r"rep(\d)_(\w+?)_L(\w+)/(\w+)$")


def inside(t: float, wins: list[tuple[float, float]]) -> bool:
    return any(a <= t <= b for a, b in wins)


def episode(f: Path) -> dict:
    ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
    wins = [(e["t_send"], e["t_done"]) for e in ev if e["event"] == "decision" and e.get("t_send") and e.get("t_done")]
    smp = next((e["samples"] for e in ev if e["event"] == "samples"), [])
    acc = {"call": [0.0, 0.0], "idle": [0.0, 0.0]}
    for p, q in zip(smp, smp[1:]):
        dw, ds = q["tw"] - p["tw"], q["sim_t"] - p["sim_t"]
        if dw <= 0:
            continue
        k = "call" if inside((p["tw"] + q["tw"]) / 2, wins) else "idle"
        acc[k][0] += ds
        acc[k][1] += dw
    span = (smp[0]["tw"], smp[-1]["tw"]) if smp else None
    return {"acc": acc, "wins": wins, "span": span,
            "sim_s": (smp[-1]["sim_t"] - smp[0]["sim_t"]) if smp else None,
            "wall_s": (smp[-1]["tw"] - smp[0]["tw"]) if smp else None}


def analyse(root: Path) -> dict:
    by = defaultdict(lambda: {"call": [0.0, 0.0], "idle": [0.0, 0.0], "ratio": [], "gpu": {"call": [], "idle": []},
                              "episodes": 0})
    for run in sorted(root.glob("rep*/*/*/")):
        m = CELL.search(str(run.parent.relative_to(root)))
        if not m or "_interrupted_" in str(run) or "_startup_failed_" in str(run):
            continue
        g = by[m.group(2)]
        eps = [episode(f) for f in sorted(run.glob("*_t0.jsonl"))]
        wins, spans = [], []
        for e in eps:
            g["episodes"] += 1
            for k in ("call", "idle"):
                g[k][0] += e["acc"][k][0]
                g[k][1] += e["acc"][k][1]
            if e["sim_s"]:
                g["ratio"].append(e["wall_s"] / e["sim_s"])
            wins += e["wins"]
            if e["span"]:
                spans.append(e["span"])
        res = run / "resources.jsonl"
        if res.exists():
            for line in res.read_text().splitlines():
                r = json.loads(line)
                if r.get("gpu_util_pct") is None or not inside(r["t"], spans):
                    continue
                g["gpu"]["call" if inside(r["t"], wins) else "idle"].append(r["gpu_util_pct"])
    out = {}
    for name, g in sorted(by.items()):
        out[name] = {
            "episodes": g["episodes"],
            "rtf_call": round(g["call"][0] / g["call"][1], 3) if g["call"][1] else None,
            "rtf_idle": round(g["idle"][0] / g["idle"][1], 3) if g["idle"][1] else None,
            "wall_in_call_s": round(g["call"][1], 1), "wall_idle_s": round(g["idle"][1], 1),
            "sim_in_call_s": round(g["call"][0], 1), "sim_idle_s": round(g["idle"][0], 1),
            "call_share_of_wall": round(g["call"][1] / (g["call"][1] + g["idle"][1]), 3),
            "median_wall_over_sim": round(st.median(g["ratio"]), 3) if g["ratio"] else None,
            "gpu_util_median_call": st.median(g["gpu"]["call"]) if g["gpu"]["call"] else None,
            "gpu_util_median_idle": st.median(g["gpu"]["idle"]) if g["gpu"]["idle"] else None,
            "gpu_samples": {k: len(v) for k, v in g["gpu"].items()},
        }
    return out


def main(argv=None) -> int:
    a = argv or sys.argv[1:]
    out = analyse(Path(a[0]))
    Path(a[1]).write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
