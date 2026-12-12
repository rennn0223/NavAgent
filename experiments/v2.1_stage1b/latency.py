"""Latency breakdown per LLM decision (B-2). Stdlib only.

Segments (wall time, from the agent's `decision` events and the backend's `nav_goal_times`):
  prompt    t_prompt -> t_send          build the request (and read the pose)
  ttft      t_send -> t_first_token     time to first token
  decode    t_first_token -> t_done     rest of the reply
  parse     t_done -> t_parsed          parse and check the reply
  validate  t_parsed -> t_validated     approach pose (go_to only)
  send      t_validated -> t_nav_sent   hand the goal to Nav2 (go_to only)
  accept    t_nav_sent -> t_accepted    Nav2 accepts the goal (go_to only)
Also: end-to-end prompt -> accepted for go_to, instruction -> first goal accepted, and the pose shift between
the request and the goal (how stale the robot pose was when the goal was sent).

    python3 experiments/v2.1_stage1b/latency.py --svg out.svg --json out.json <run dir>...
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SEGS = [("prompt", "t_prompt", "t_send"), ("ttft", "t_send", "t_first_token"), ("decode", "t_first_token", "t_done"),
        ("parse", "t_done", "t_parsed"), ("validate", "t_parsed", "t_validated"), ("send", "t_validated", "t_nav_sent"),
        ("accept", "t_nav_sent", "t_accepted")]
COLORS = {"prompt": "#999999", "ttft": "#2a6fdb", "decode": "#7fa8ec", "parse": "#d9822b", "validate": "#e3b23c",
          "send": "#2e9e5b", "accept": "#b03a8c"}


def q(xs, p):
    xs = sorted(xs)
    return None if not xs else xs[min(len(xs) - 1, int(round(p * (len(xs) - 1))))]


def decisions(run: Path) -> tuple[list[dict], list[float]]:
    out, first = [], []
    for f in sorted(run.glob("*_t*.jsonl")):
        ev = [json.loads(line) for line in f.read_text().splitlines()]
        goals = next((e["goals"] for e in ev if e["event"] == "nav_goal_times"), [])
        decs = [e for e in ev if e["event"] == "decision"]
        for d in decs:
            if d.get("t_nav_sent") is not None:
                m = [g for g in goals if g["t_sent"] is not None and abs(g["t_sent"] - d["t_nav_sent"]) < 0.5]
                d["t_accepted"] = m[0]["t_accepted"] if m else None
        go = [d for d in decs if d.get("t_accepted")]
        if go:
            first.append(go[0]["t_accepted"] - go[0]["t_instruction"])
        out += decs
    return out, first


def seg_values(decs: list[dict], tool_filter=None) -> dict:
    vals = {s: [] for s, _, _ in SEGS}
    for d in decs:
        if tool_filter and d.get("tool") not in tool_filter:
            continue
        for s, a, b in SEGS:
            if d.get(a) is not None and d.get(b) is not None:
                vals[s].append(d[b] - d[a])
    return vals


def stats(xs) -> dict:
    return {"n": len(xs), "p50": None if not xs else round(q(xs, 0.5), 3), "p90": None if not xs else round(q(xs, 0.9), 3)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--svg", type=Path)
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    res = []
    for run in a.runs:
        decs, first = decisions(run)
        allv, gov = seg_values(decs), seg_values(decs, {"go_to"})
        e2e = [d["t_accepted"] - d["t_prompt"] for d in decs if d.get("t_accepted")]
        shift = [d["pose_shift_m"] for d in decs if d.get("pose_shift_m") is not None]
        res.append({"run": run.name, "decisions": len(decs),
                    "all_decisions": {s: stats(v) for s, v in allv.items() if v},
                    "go_to": {s: stats(v) for s, v in gov.items() if v},
                    "go_to_prompt_to_accepted_s": stats(e2e), "instruction_to_first_goal_accepted_s": stats(first),
                    "pose_shift_m": stats(shift),
                    "memory_age_s": stats([d["memory_age_s"] for d in decs if d.get("memory_age_s") is not None]),
                    "models_served": sorted({d.get("model_served") for d in decs if d.get("model_served")})})
    text = json.dumps(res, indent=1)
    print(text)
    if a.json:
        a.json.write_text(text)
    if a.svg:
        W, ML, BH, scale = 820, 220, 26, None
        tot = max(sum(r["go_to"].get(s, {}).get("p50") or 0 for s, _, _ in SEGS) for r in res)
        scale = (W - ML - 40) / max(tot, 1e-6)
        h = 60 + len(res) * (BH + 14) + 50
        svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{h}" font-family="sans-serif">',
               f'<rect width="{W}" height="{h}" fill="white"/>',
               '<text x="10" y="20" font-size="14">go_to decisions: median of each segment (s), prompt to Nav2 accept</text>']
        for i, r in enumerate(res):
            y = 40 + i * (BH + 14)
            svg.append(f'<text x="10" y="{y + BH * 0.65}" font-size="12">{r["run"]}</text>')
            x = ML
            for s, _, _ in SEGS:
                v = r["go_to"].get(s, {}).get("p50") or 0
                w = v * scale
                svg.append(f'<rect x="{x:.1f}" y="{y}" width="{max(w, 0):.1f}" height="{BH}" fill="{COLORS[s]}"/>')
                if w > 28:
                    svg.append(f'<text x="{x + 3:.1f}" y="{y + BH * 0.65}" font-size="11" fill="white">{v:.2f}</text>')
                x += w
            svg.append(f'<text x="{x + 4:.1f}" y="{y + BH * 0.65}" font-size="11">{(x - ML) / scale:.2f} s</text>')
        y = 40 + len(res) * (BH + 14) + 10
        for k, (s, _, _) in enumerate(SEGS):
            svg.append(f'<rect x="{10 + 110 * k}" y="{y}" width="12" height="12" fill="{COLORS[s]}"/>'
                       f'<text x="{26 + 110 * k}" y="{y + 10}" font-size="12">{s}</text>')
        svg.append("</svg>")
        a.svg.write_text("\n".join(svg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
