"""E1 post-hoc (事後分析; truth for evaluation only, NTB-6), user request 2026-12-14 round 6: wheel odometry and AMCL,
each against truth, as functions of distance travelled.

Per sample (10 Hz, runner sampler): truth (x, y, yaw), AMCL (ex, ey, eyaw; eyaw logged from round 6), and the
odom_samples record at the same sim_t (ox, oy, oyaw in the odom frame). Odometry is put in the map frame by the rigid
transform that makes its first sample of the episode equal to truth (dead reckoning from the true start pose), so its
error is the drift accumulated since the start. Errors are est - truth, split along the true heading (順向) and across
it (橫向, left positive); heading error wrapped to (-180, 180] deg. Binned by cumulative true path length.

    python3 odom_vs_amcl.py RUNS/v14_E1 --tasks info-desk,sofa --out OUT.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics as st
from collections import defaultdict
from pathlib import Path

BIN_M = 1.0


def wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def split(dx: float, dy: float, h: float) -> tuple[float, float]:
    return dx * math.cos(h) + dy * math.sin(h), -dx * math.sin(h) + dy * math.cos(h)


def episode_series(samples: list[dict], odom: list[dict]) -> list[dict]:
    """Per truth sample: path length s, AMCL along/cross/heading error, odometry along/cross/heading error."""
    by_t = {o["sim_t"]: o for o in odom if o.get("sim_t") is not None}
    pts = [p for p in samples if p.get("x") is not None and p.get("yaw") is not None]
    T = None   # odom -> map rigid transform (dyaw, tx, ty)
    out, s, prev = [], 0.0, None
    for p in pts:
        if prev is not None:
            s += math.hypot(p["x"] - prev["x"], p["y"] - prev["y"])
        prev = p
        r = {"s": round(s, 3)}
        h = p["yaw"]
        if p.get("ex") is not None:
            a, c = split(p["ex"] - p["x"], p["ey"] - p["y"], h)
            r["amcl"] = (a, c, None if p.get("eyaw") is None else wrap(p["eyaw"] - h))
        o = by_t.get(p.get("sim_t"))
        if o is not None:
            if T is None:
                d = wrap(h - o["oyaw"])
                T = (d, p["x"] - (o["ox"] * math.cos(d) - o["oy"] * math.sin(d)),
                     p["y"] - (o["ox"] * math.sin(d) + o["oy"] * math.cos(d)))
            d, tx, ty = T
            mx = tx + o["ox"] * math.cos(d) - o["oy"] * math.sin(d)
            my = ty + o["ox"] * math.sin(d) + o["oy"] * math.cos(d)
            a, c = split(mx - p["x"], my - p["y"], h)
            r["odom"] = (a, c, wrap(o["oyaw"] + d - h))
        out.append(r)
    return out


def load(run_root: Path, tasks: set[str]) -> dict[str, list[list[dict]]]:
    eps = defaultdict(list)
    for f in sorted(run_root.glob("*/*/*_t*.jsonl")):   # <runs>/<cell>/<run id>/<task>_t0.jsonl
        ev = {}
        for line in f.read_text().splitlines():
            if line.strip():
                e = json.loads(line)
                ev[e["event"]] = e
        if "samples" not in ev or "start" not in ev:
            continue
        tid = ev["start"]["task"]["id"]
        if tid not in tasks:
            continue
        eps[tid].append(episode_series(ev["samples"]["samples"], ev.get("odom_samples", {}).get("samples", [])))
    return eps


def binned(series: list[list[dict]]) -> list[dict]:
    acc = defaultdict(lambda: defaultdict(list))
    for ser in series:
        for r in ser:
            b = int(r["s"] // BIN_M)
            for src in ("amcl", "odom"):
                if src in r:
                    a, c, hd = r[src]
                    acc[b][f"{src}_along"].append(a)
                    acc[b][f"{src}_cross"].append(c)
                    if hd is not None:
                        acc[b][f"{src}_head_deg"].append(math.degrees(hd))
    rows = []
    for b in sorted(acc):
        row = {"s_m": f"{b * BIN_M:.0f}-{(b + 1) * BIN_M:.0f}", "n_eps": None}
        for k, v in sorted(acc[b].items()):
            row[k + "_med"] = round(st.median(v), 3)
            row[k + "_absmed"] = round(st.median(abs(x) for x in v), 3)
        rows.append(row)
    for row, b in zip(rows, sorted(acc)):
        row["n_eps"] = sum(1 for ser in series if any(int(r["s"] // BIN_M) == b for r in ser))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", type=Path)
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    eps = load(a.runs, set(a.tasks.split(",")))
    out = {"label": "事後分析 (post-hoc); truth for evaluation only", "bin_m": BIN_M,
           "tasks": {t: {"episodes": len(v), "bins": binned(v)} for t, v in eps.items()}}
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(out, ensure_ascii=False, indent=1)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
