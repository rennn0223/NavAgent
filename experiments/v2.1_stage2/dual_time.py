"""Wall vs simulation time for the v1.2 baselines (2026-12-13 decision 2). Stdlib only.

Per episode: mean sim rate, stop fractions and durations in both clocks (timing.dual_metrics); per decision: the
B-2 latency segments in both clocks (timing.Clock). Flags follow timing.py.

    python3 experiments/v2.1_stage2/dual_time.py --json out.json --md out.md <run dir>...
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
sys.path.insert(0, str(ROOT / "experiments" / "v2.1_stage1b"))
from latency import SEGS, decisions  # noqa: E402,F401
from timing import Clock, dual_metrics  # noqa: E402

SPANS = [("ttft", "t_send", "t_first_token"), ("decode", "t_first_token", "t_done"),
         ("llm_total", "t_send", "t_done"), ("prompt_to_accept", "t_prompt", "t_accepted")]


def episode(path: Path) -> dict:
    ev = [json.loads(line) for line in path.read_text().splitlines()]
    samples = next(e for e in ev if e["event"] == "samples")["samples"]
    goals = next((e["goals"] for e in ev if e["event"] == "nav_goal_times"), [])
    clock = Clock(samples)
    decs = []
    for d in (e for e in ev if e["event"] == "decision"):
        if d.get("t_nav_sent") is not None:
            m = [g for g in goals if g["t_sent"] is not None and abs(g["t_sent"] - d["t_nav_sent"]) < 0.5]
            d["t_accepted"] = m[0]["t_accepted"] if m else None
        row = {"tool": d.get("tool")}
        for name, a, b in SPANS:
            if d.get(a) is not None and d.get(b) is not None:
                row[name] = clock.span(d[a], d[b])
        decs.append(row)
    return {"episode": path.stem, "time": dual_metrics(samples), "decisions": decs}


def med(xs):
    return round(st.median(xs), 3) if xs else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", type=Path, required=True)
    ap.add_argument("--md", type=Path, required=True)
    a = ap.parse_args(argv)
    out, md = {}, []
    for run in a.runs:
        eps = [episode(p) for p in sorted(run.glob("*_t*.jsonl"))]
        rates = [e["time"]["sim_rate_mean"] for e in eps if e["time"]["sim_rate_mean"]]
        agg = {"episodes": len(eps), "sim_rate_mean": {"median": med(rates), "min": min(rates), "max": max(rates)}}
        for k in ("stopped_while_active_frac", "stopped_in_drive_window_frac"):
            agg[k] = {c: med([e["time"][k][c] for e in eps if e["time"][k][c] is not None]) for c in ("wall", "sim")}
            agg[k]["flagged_episodes"] = [e["episode"] for e in eps if e["time"][k]["flag"]]
        for k in ("episode_s", "thinking_s", "nav_active_s"):
            agg[k] = {c: med([e["time"][k][c] for e in eps]) for c in ("wall", "sim")}
            agg[k]["flagged_episodes"] = [e["episode"] for e in eps if e["time"][k]["flag"]]
        for name, _, _ in SPANS:
            spans = [d[name] for e in eps for d in e["decisions"] if d.get(name)]
            agg[name] = {"n": len(spans), "wall_p50": med([s["wall"] for s in spans]),
                         "sim_p50": med([s["sim"] for s in spans]), "flagged": sum(s["flag"] for s in spans)}
        out[run.name] = {"aggregate": agg, "episodes": eps}
        md.append(f"### {run.name}\n")
        md.append(f"sim rate per episode: median {agg['sim_rate_mean']['median']}, range "
                  f"{agg['sim_rate_mean']['min']}–{agg['sim_rate_mean']['max']}\n")
        md.append("| metric (median over episodes / decisions) | wall | sim | flagged |\n|---|---|---|---|")
        for k in ("stopped_while_active_frac", "stopped_in_drive_window_frac", "episode_s", "thinking_s", "nav_active_s"):
            md.append(f"| {k} | {agg[k]['wall']} | {agg[k]['sim']} | {len(agg[k]['flagged_episodes'])}/{len(eps)} |")
        for name, _, _ in SPANS:
            md.append(f"| {name} (n={agg[name]['n']}) | {agg[name]['wall_p50']} | {agg[name]['sim_p50']} | "
                      f"{agg[name]['flagged']}/{agg[name]['n']} |")
        md.append("")
        md.append("| episode | sim rate | stopped/active wall | sim | episode s wall | sim |\n|---|---|---|---|---|---|")
        for e in eps:
            t = e["time"]
            f = " ⚑" if t["stopped_while_active_frac"]["flag"] else ""
            md.append(f"| {e['episode']} | {t['sim_rate_mean']} | {t['stopped_while_active_frac']['wall']} | "
                      f"{t['stopped_while_active_frac']['sim']}{f} | {t['episode_s']['wall']} | {t['episode_s']['sim']} |")
        md.append("")
    a.json.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    a.md.write_text("\n".join(md) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
