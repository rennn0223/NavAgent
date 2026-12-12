"""AMCL error along the path (stage-1 follow-up, item 4). Stdlib only; writes an SVG.

For each episode: two stacked panels against wall time since the episode start:
  top    AMCL error = |truth (x, y) - estimate (ex, ey)| from the 10 Hz samples
  bottom truth distance to the nearest object of the target class (the box)
Goal sends and arrivals are marked as vertical lines.

    python3 experiments/v2.1_stage1b/amcl_plot.py --objects <objects.json> --out plot.svg <episode.jsonl>...
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from navagent.memory import MemoryObject  # noqa: E402

COLORS = ["#2a6fdb", "#d9822b", "#2e9e5b", "#b03a8c"]
W, PH, ML, MR, MT, GAP = 760, 200, 60, 20, 30, 50


def load(path: Path, truth: list[MemoryObject]) -> dict:
    ev = [json.loads(line) for line in path.read_text().splitlines()]
    start = next(e for e in ev if e["event"] == "start")
    samples = next(e for e in ev if e["event"] == "samples")["samples"]
    targets = [o for o in truth if o.label == start["task"]["target_class"]]
    pts = []
    for s in samples:
        if None in (s.get("x"), s.get("ex")):
            continue
        pts.append((s["t"], math.hypot(s["x"] - s["ex"], s["y"] - s["ey"]), min(o.dist(s["x"], s["y"]) for o in targets)))
    t0_wall = samples[0].get("tw")
    marks = []
    if t0_wall is not None:
        for e in ev:
            if e["event"] in ("goal", "arrival"):
                marks.append((e["at"] - t0_wall, e["event"]))
    return {"name": path.stem, "pts": pts, "marks": marks}


def panel(series, key: int, y0: float, label: str, tmax: float, vmax: float) -> list[str]:
    out = [f'<rect x="{ML}" y="{y0}" width="{W - ML - MR}" height="{PH}" fill="none" stroke="#999"/>',
           f'<text x="{ML}" y="{y0 - 8}" font-size="13">{label}</text>']
    sx = lambda t: ML + (W - ML - MR) * t / tmax  # noqa: E731
    sy = lambda v: y0 + PH - PH * v / vmax  # noqa: E731
    for i in range(5):
        v = vmax * i / 4
        out.append(f'<text x="{ML - 6}" y="{sy(v) + 4:.1f}" font-size="11" text-anchor="end">{v:.2f}</text>')
        out.append(f'<line x1="{ML}" x2="{W - MR}" y1="{sy(v):.1f}" y2="{sy(v):.1f}" stroke="#eee"/>')
    for k, s in enumerate(series):
        c = COLORS[k % len(COLORS)]
        pts = " ".join(f"{sx(p[0]):.1f},{sy(p[key]):.1f}" for p in s["pts"])
        out.append(f'<polyline points="{pts}" fill="none" stroke="{c}" stroke-width="1.5"/>')
        for t, kind in s["marks"]:
            dash = "4,3" if kind == "goal" else "1,2"
            out.append(f'<line x1="{sx(t):.1f}" x2="{sx(t):.1f}" y1="{y0}" y2="{y0 + PH}" stroke="{c}" stroke-dasharray="{dash}"/>')
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("episodes", nargs="+", type=Path)
    ap.add_argument("--objects", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--title", default="AMCL error along the path")
    a = ap.parse_args(argv)
    truth = [MemoryObject(o["id"], o["label"], tuple(o["box"]), "truth")
             for o in json.loads(a.objects.read_text())["objects"]]
    series = [load(p, truth) for p in a.episodes]
    tmax = max(p[0] for s in series for p in s["pts"])
    emax = max(0.2, max(p[1] for s in series for p in s["pts"]) * 1.1)
    dmax = max(p[2] for s in series for p in s["pts"]) * 1.05
    h = MT + 2 * PH + GAP + 70
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" font-family="sans-serif">',
           f'<rect width="{W}" height="{h}" fill="white"/>', f'<text x="{ML}" y="18" font-size="15">{a.title}</text>']
    svg += panel(series, 1, MT + 20, "AMCL error (m)", tmax, emax)
    svg += panel(series, 2, MT + 20 + PH + GAP, "true distance to the target box (m)", tmax, dmax)
    yl = MT + 20 + 2 * PH + GAP + 22
    svg.append(f'<text x="{(W) / 2}" y="{yl}" font-size="12" text-anchor="middle">wall time since episode start (s); '
               f'dashed: goal sent, dotted: arrival</text>')
    for k, s in enumerate(series):
        svg.append(f'<rect x="{ML + 200 * k}" y="{yl + 14}" width="14" height="4" fill="{COLORS[k % len(COLORS)]}"/>'
                   f'<text x="{ML + 200 * k + 20}" y="{yl + 20}" font-size="12">{s["name"]}</text>')
    svg.append("</svg>")
    a.out.write_text("\n".join(svg))
    for s in series:   # numbers for the report
        e = [p[1] for p in s["pts"]]
        n = len(e)
        print(s["name"], "err first/mid/last-third mean:",
              [round(sum(x) / len(x), 3) for x in (e[: n // 3], e[n // 3: 2 * n // 3], e[2 * n // 3:])],
              "max", round(max(e), 3), "final", round(e[-1], 3))
    return 0


if __name__ == "__main__":
    sys.exit(main())
