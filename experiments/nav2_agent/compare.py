"""Compare task runs across conditions (SPEC §25): oracle memory, camera memory, baseline B2.

    python3 experiments/nav2_agent/compare.py runs/<run_a> runs/<run_b> ... [--csv out.csv]

Metrics are recomputed from each episode's 10 Hz samples, identically for every condition:
- stopped_frac: share of the episode (first to last sample) with |v| < 0.05 m/s and |w| < 0.05 rad/s;
- stopped_thinking_frac: share of the episode where the robot is stationary while the LLM is generating;
- first_move_s: wall seconds until the robot first moves.
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics as st
import sys
from pathlib import Path

STOP_V, STOP_W = 0.05, 0.05


def episode_metrics(samples: list[dict]) -> dict:
    if len(samples) < 2:
        return {}
    still = [s["v"] < STOP_V and s["w"] < STOP_W for s in samples]
    n = len(samples)
    first = next((s["t"] for s, k in zip(samples, still) if not k), None)
    return {"stopped_frac": round(sum(still) / n, 3),
            "stopped_thinking_frac": round(sum(k and s["thinking"] for s, k in zip(samples, still)) / n, 3),
            "first_move_s": first}


def load(run: Path) -> tuple[dict, list[dict]]:
    man = json.loads((run / "manifest.json").read_text())
    if man.get("condition") == "B2":
        cond = "B2 velocity-seq (VLM)"
    else:
        mem = man.get("memory", {})
        cond = "v2 + " + mem.get("condition", "?") + (f" ({mem.get('detector')})" if mem.get("detector") else "")
    rows = []
    for f in sorted(run.glob("*_t*.jsonl")):
        summary, samples = None, []
        for line in f.read_text().splitlines():
            e = json.loads(line)
            if e["event"] == "summary":
                summary = e
            elif e["event"] == "samples":
                samples = e["samples"]
        if summary is None:
            continue
        rows.append({"run": run.name, "condition": cond, "task": summary["task"], "trial": summary["trial"],
                     "success": summary["success"], "status": summary["status"], "turns": summary["turns"],
                     "final_dist_m": summary["final_dist_m"], "wall_s": summary.get("wall_s"),
                     "sim_s": summary.get("sim_s"), "path_m": summary.get("path_m"),
                     "thinking_s": summary.get("thinking_s"), **episode_metrics(samples)})
    return man, rows


def med(xs):
    xs = [x for x in xs if x is not None]
    return round(st.median(xs), 3) if xs else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--csv", type=Path)
    args = ap.parse_args(argv)
    all_rows = []
    print(f"{'condition':34} {'run':34} {'succ':>6} {'wall':>6} {'turns':>5} {'stop%':>6} {'stopThink%':>10} {'1stMove':>7}")
    for run in args.runs:
        _, rows = load(run)
        all_rows += rows
        if not rows:
            continue
        ok = sum(r["success"] for r in rows)
        print(f"{rows[0]['condition']:34} {run.name:34} {ok:>3}/{len(rows):<2} {med(r['wall_s'] for r in rows):>6} "
              f"{med(r['turns'] for r in rows):>5} {100 * med(r.get('stopped_frac') for r in rows):>6.1f} "
              f"{100 * med(r.get('stopped_thinking_frac') for r in rows):>10.1f} {med(r.get('first_move_s') for r in rows):>7}")
    if args.csv and all_rows:
        with args.csv.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(all_rows[0].keys()))
            w.writeheader()
            w.writerows(all_rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())
