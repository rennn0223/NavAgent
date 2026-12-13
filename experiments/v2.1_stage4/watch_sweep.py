"""Stop rules for the unattended stage-4 sweep (user decision 2026-12-13). Stdlib.

Checked whenever a cell (run dir started at or after --since) gets its summary.json:
  R1  S1 success < S0 success - 2, or S1 false arrivals > S0 false arrivals + 1 (same L; checked once both exist)
      With --r1-log-only (user decision 2026-12-13, after manual review of the R1 stop at L = 4 s: resume the
      sweep unchanged): R1 hits are recorded in the log and in R1_RECORDED.json but do not stop the sweep.
  R2  (revised by the user 2026-12-13, before the first S1 cell finished): the blocking wait share (median, sim,
      all episodes) differs from its point prediction by more than 0.10 in absolute terms (S0: blocking_share;
      S1: blocking_share_point). The earlier factor-of-2 rule on all predicted quantities is withdrawn.
      This changes only when the sweep stops; whether each prediction held is still judged by PREDICTIONS.md.
      With --r2-log-only (user decision 2026-12-13, after the R2 stop at L = 8 s was traced to arrival-detection lag,
      STOP_L8.md): R2 hits are recorded (R2_RECORDED.json) but do not stop the sweep.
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


R2_ABS = 0.10   # user decision 2026-12-13


def abs_bad(measured, predicted) -> bool:
    return measured is not None and predicted is not None and abs(measured - predicted) > R2_ABS


def check(cells: dict, pred: dict) -> list[str]:
    why = []
    for (L, strat), r in cells.items():
        s = r["all"]["sim"]
        p = pred["cells"].get(str(L))
        pk = {"S0": ("S0", "blocking_share"), "S1": ("S1", "blocking_share_point")}.get(strat)
        if pk and abs_bad(s["blocking_share"]["median"], p[pk[0]][pk[1]]["median"]):
            why.append(f"R2 L={L} {strat} blocking_share: measured {s['blocking_share']['median']} vs predicted "
                       f"{p[pk[0]][pk[1]]['median']} (|diff| > {R2_ABS})")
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
    ap.add_argument("--r2-log-only", action="store_true",
                    help="record R2 (blocking vs prediction) without stopping (user decision 2026-12-13)")
    ap.add_argument("--r1-log-only", action="store_true",
                    help="record R1 (success / false arrivals) without stopping (user decision 2026-12-13)")
    a = ap.parse_args(argv)
    pred = json.loads((Path(__file__).with_name("predictions_s0_s1.json")).read_text())
    a.out.mkdir(parents=True, exist_ok=True)
    seen = set()
    print(time.strftime("%Y-%m-%d %H:%M:%S"), f"watcher start; R2 = |blocking measured - predicted point| > {R2_ABS} "
          "(user revision 2026-12-13; factor-of-2 rule withdrawn); R3 unchanged; "
          + ("R1 LOG ONLY (user decision 2026-12-13 after manual review of the R1 stop at L = 4 s)" if a.r1_log_only
             else "R1 stops") + "; " + ("R2 LOG ONLY (user decision 2026-12-13 after the R2 stop at L = 8 s, arrival-"
                                       "detection lag)" if a.r2_log_only else "R2 stops"), flush=True)
    while True:
        done, pending = find_cells(a.since, a.truth)
        new = set(done) - seen
        if new:
            seen |= new
            print(time.strftime("%H:%M:%S"), "cells done:", sorted(seen), flush=True)
            why = check(done, pred)
            for rule, on in (("R1", a.r1_log_only), ("R2", a.r2_log_only)):
                if not on:
                    continue
                rec = [w for w in why if w.startswith(rule)]
                why = [w for w in why if not w.startswith(rule)]
                if rec:
                    print(f"{rule} recorded (not stopping, --{rule.lower()}-log-only):", *rec, sep="\n  ", flush=True)
                    (a.out / f"{rule}_RECORDED.json").write_text(json.dumps({"recorded": rec, "at": time.time()},
                                                                             indent=1) + "\n")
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
