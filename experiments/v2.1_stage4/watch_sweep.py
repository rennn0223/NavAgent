"""Stop rules for the unattended stage-4 sweep (user decision 2026-12-13). Stdlib.

Checked whenever a cell (run dir started at or after --since) gets its summary.json:
  R1  S1 success < S0 success - 2, or S1 false arrivals > S0 false arrivals + 1 (same L; checked once both exist)
  R2  a result differs from its point prediction (PREDICTIONS.md / predictions_s0_s1.json) by a factor > 2:
      S0: stop share, blocking wait share, post-arrival share, episode sim time (medians, sim time, all episodes);
      S1: blocking wait share (point estimate), episode sim time (point estimate)
  R3  an error the rules do not cover: health-check stop, an episode status outside DONE / GAVE_UP / ASKED /
      MAX_TURNS / STUCK / CONTRACT_ERROR, a NEEDS_REVIEW class, or the sweep ending with a cell unfinished.
On a hit: write <out>/STOPPED.json with the reasons, terminate the sweep (the given PIDs: the sweep script and
its run_m1 child), and exit. Exits normally when every cell is done.

    python3 experiments/v2.1_stage4/watch_sweep.py --since 20261213T1154 --sweep-pid <pid> --out <dir>
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze_s0_s1 as an  # noqa: E402

RUNS = ROOT / "experiments" / "nav2_agent" / "runs"
CELLS = [(1.0, "S0"), (1.0, "S1"), (2.0, "S1"), (2.0, "S0"), (4.0, "S0"), (4.0, "S1"), (8.0, "S1"), (8.0, "S0"),
         (4.0, "S1g")]
OK_STATUS = {"DONE", "GAVE_UP", "ASKED", "MAX_TURNS", "STUCK", "CONTRACT_ERROR"}


def ratio_bad(measured, predicted) -> bool:
    if measured is None or predicted is None or predicted <= 0:
        return False
    r = measured / predicted if measured > 0 else float("inf")
    return r > 2 or r < 0.5


def check(cells: dict, pred: dict) -> list[str]:
    why = []
    for (L, strat), r in cells.items():
        s = r["all"]["sim"]
        p = pred["cells"].get(str(L))
        if strat == "S0":
            for key, pk in (("stop_share", "stop_share"), ("blocking_share", "blocking_share"),
                            ("post_arrival_share", "post_arrival_share"), ("episode_s", "episode_sim_s")):
                if ratio_bad(s[key]["median"], p["S0"][pk]["median"]):
                    why.append(f"R2 L={L} S0 {key}: measured {s[key]['median']} vs predicted {p['S0'][pk]['median']}")
        elif strat == "S1":
            for key, pk in (("blocking_share", "blocking_share_point"), ("episode_s", "episode_sim_s_point")):
                if ratio_bad(s[key]["median"], p["S1"][pk]["median"]):
                    why.append(f"R2 L={L} S1 {key}: measured {s[key]['median']} vs predicted {p['S1'][pk]['median']}")
        if strat == "S1" and (L, "S0") in cells:
            b = cells[(L, "S0")]
            if r["success"] < b["success"] - 2:
                why.append(f"R1 L={L} success S1 {r['success']} < S0 {b['success']} - 2")
            if r["false_arrival"] > b["false_arrival"] + 1:
                why.append(f"R1 L={L} false arrivals S1 {r['false_arrival']} > S0 {b['false_arrival']} + 1")
        summ = json.loads((RUNS / r["run"] / "summary.json").read_text())
        if summ.get("stopped_by_health_check"):
            why.append(f"R3 L={L} {strat}: health check stopped the run: {summ['stopped_by_health_check']}")
        bad = sorted({x["status"] for x in summ["results"] if x["status"] not in OK_STATUS})
        if bad:
            why.append(f"R3 L={L} {strat}: episode status {bad}")
        if "NEEDS_REVIEW" in r["classes"]:
            why.append(f"R3 L={L} {strat}: NEEDS_REVIEW x{r['classes']['NEEDS_REVIEW']}")
    return why


def find_cells(since: str, truth: Path) -> tuple[dict, list]:
    done, pending = {}, []
    for d in sorted(RUNS.glob("2026*")):
        if d.name[:len(since)] < since or not (d / "manifest.json").exists():
            continue
        m = json.loads((d / "manifest.json").read_text())
        key = (m["agent"]["llm"].get("latency_control", {}).get("target_s"), m["agent"].get("strategy", "S0"))
        if key not in CELLS:
            continue
        if (d / "summary.json").exists():
            done[key] = an.summarise(d, truth)
        else:
            pending.append(d.name)
    return done, pending


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", required=True)
    ap.add_argument("--sweep-pid", type=int, required=True)
    ap.add_argument("--truth", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--poll-s", type=float, default=60.0)
    a = ap.parse_args(argv)
    pred = json.loads((Path(__file__).with_name("predictions_s0_s1.json")).read_text())
    a.out.mkdir(parents=True, exist_ok=True)
    seen = set()
    while True:
        done, pending = find_cells(a.since, a.truth)
        new = set(done) - seen
        if new:
            seen |= new
            print(time.strftime("%H:%M:%S"), "cells done:", sorted(seen), flush=True)
            why = check(done, pred)
            if why:
                (a.out / "STOPPED.json").write_text(json.dumps({"reasons": why, "cells_done": sorted(map(list, seen)),
                                                                "at": time.time()}, indent=1) + "\n")
                for pid in [a.sweep_pid] + [int(p) for p in subprocess.run(["pgrep", "-P", str(a.sweep_pid)],
                                                                           capture_output=True, text=True).stdout.split()]:
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
                subprocess.run(["pkill", "-TERM", "-f", "experiments/nav2_agent/run_m1.py"], check=False)
                print("STOPPED:", *why, sep="\n  ", flush=True)
                return 2
        if len(seen) == len(CELLS):
            print("all cells done", flush=True)
            return 0
        if not alive(a.sweep_pid):
            done, pending = find_cells(a.since, a.truth)
            if len(done) < len(CELLS):
                (a.out / "STOPPED.json").write_text(json.dumps({"reasons": [f"R3 sweep ended with cells unfinished: pending {pending}"],
                                                                "cells_done": sorted(map(list, done))}, indent=1) + "\n")
                print("STOPPED: sweep ended early", pending, flush=True)
                return 2
            print("all cells done", flush=True)
            return 0
        time.sleep(a.poll_s)


if __name__ == "__main__":
    raise SystemExit(main())
