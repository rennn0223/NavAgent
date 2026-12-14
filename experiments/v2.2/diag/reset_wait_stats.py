"""POST-HOC (user request 2026-12-14, item 4): converge-reset records of the 240 v2.2-condition episodes
(v22, v22_L12, v22_S1g). Logs only. Per episode: reset_wait fields, the estimated position error at the start event
(est_pose_err_m) and in the first 10 Hz sample (AMCL map->base_link vs the start; yaw is not logged), the true
pose error of the first sample, and the simulator rate (resources.jsonl sim_rate) during the reset window
[start.at - total_s, start.at]. The individual C2 sub-conditions (AMCL stamp, position, yaw, std) and the C3 costmap
stamp were not logged, so they cannot be separated here.

    python3 experiments/v2.2/diag/reset_wait_stats.py RUNS_ROOT --json out.json
"""
import json
import math
import statistics as st
import sys
from pathlib import Path


def rates(run: Path):
    out = []
    f = run / "resources.jsonl"
    if f.exists():
        for line in f.read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            out.append((r["t"], r.get("sim_time"), r.get("sim_rate")))
    return out


def window_rate(rs, t0, t1):
    pts = [(t, s) for t, s, _ in rs if s is not None and t0 - 1.5 <= t <= t1 + 1.5]
    if len(pts) < 2 or pts[-1][0] - pts[0][0] < 1.0:
        return None
    return round((pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0]), 3)


def main(root, dest):
    rows = []
    for sweep in ("v22", "v22_L12", "v22_S1g"):
        for run in sorted((Path(root) / sweep).glob("*/*/")):
            rs = rates(run)
            for f in sorted(run.glob("*_t0.jsonl")):
                ev = [json.loads(x) for x in f.read_text().splitlines() if x.strip()]
                stt = next((e for e in ev if e["event"] == "start"), None)
                if stt is None or "reset_wait" not in stt:
                    continue
                rw, task = stt["reset_wait"], stt["task"]
                smp = next((e["samples"] for e in ev if e["event"] == "samples"), [])
                s0 = smp[0] if smp else {}
                sx, sy = task["start"]["x"], task["start"]["y"]
                rows.append({"sweep": sweep, "run": f"{run.parent.name}/{run.name}", "task": task["id"], **{k: rw.get(k) for k in (
                    "stop_ok", "stop_s", "localise_ok", "localise_s", "initial_pose_sends", "costmap_ok", "costmap_s", "total_s")},
                    "est_err_start_event_m": stt.get("est_pose_err_m"),
                    "est_err_first_sample_m": None if s0.get("ex") is None else round(math.hypot(s0["ex"] - sx, s0["ey"] - sy), 3),
                    "true_err_first_sample_m": None if s0.get("x") is None else round(math.hypot(s0["x"] - sx, s0["y"] - sy), 3),
                    "sim_rate_reset": window_rate(rs, stt["at"] - (rw.get("total_s") or 0), stt["at"])})
    Path(dest).write_text(json.dumps(rows, indent=1) + "\n")
    med = lambda xs: None if not xs else round(st.median(xs), 3)
    print("n", len(rows))
    for key in ("localise_ok", "costmap_ok", "stop_ok"):
        for val in (True, False):
            g = [r for r in rows if r[key] is val]
            print(f"{key}={val}: n={len(g)} localise_s med {med([r['localise_s'] for r in g])} sends {dict(sorted(__import__('collections').Counter(r['initial_pose_sends'] for r in g).items()))} "
                  f"costmap_s med {med([r['costmap_s'] for r in g])} est_err_event med/max {med([r['est_err_start_event_m'] for r in g])}/"
                  f"{max([r['est_err_start_event_m'] or 0 for r in g], default=None)} sim_rate med {med([r['sim_rate_reset'] for r in g if r['sim_rate_reset']])} "
                  f"min {min([r['sim_rate_reset'] for r in g if r['sim_rate_reset']], default=None)}")
    for sw in ("v22", "v22_L12", "v22_S1g"):
        g = [r for r in rows if r["sweep"] == sw]
        print(sw, len(g), "localise_ok", sum(r["localise_ok"] for r in g), "costmap_ok", sum(r["costmap_ok"] for r in g))
    by_task = {}
    for r in rows:
        by_task.setdefault(r["task"], []).append(r)
    for t, g in sorted(by_task.items()):
        print(t, len(g), "localise_ok", sum(r["localise_ok"] for r in g), "costmap_ok", sum(r["costmap_ok"] for r in g))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[3])
