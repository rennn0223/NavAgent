"""DIAGNOSTIC PROBE (user request 2026-12-14 round 3, item 2): the unstick option (navagent/unstick.py) against the
current behaviour, through the real backend (RosNav.navigate with nav.unstick on/off). No LLM; Nav2 goals only; not
part of any experiment. Does not change any Nav2 parameter.

Scenarios (start = converge reset as in the v2.2 runs):
  SA  c1 -> Sofa9; when the robot has settled at Sofa9 (Nav2 SUCCEEDED, or estimated pose within 0.15 m of the goal),
      and is still for 1 s -> send Sofa6
  SC  c1 -> Sofa9; when the estimated distance to the Sofa9 goal first drops below 0.3 m -> send Sofa6 (moving)
  BA  c1 -> barrier A_238 (the N4 speculation target); settled as in SA -> send Plant8
Arms: "current" (unstick off) and "a" (unstick on), interleaved trial by trial (ABAB..., the order flips every
repetition) so that time-of-run effects are shared.

Recorded per trial: the second goal's outcome (Nav2 status / error), arrival (Nav2 SUCCEEDED or estimated pose within
REACH_M of the goal), time from the switch, max number_of_recoveries, the unstick log (each BackUp: distance, status,
error code/message, distance travelled, costmap cost at the estimated pose, odom-frame pose, local costmap), the true
final distance, and the true pose (x, y, yaw) at up to 10 Hz over the whole trial (diagnosis only: body clearance
during the back-up, experiments/v2.3/diag/clearance.py; added 2026-12-14 for item 6).

    source /opt/ros/jazzy/setup.bash && /usr/bin/python3 experiments/v2.3/diag/unstick_probe.py IO_DIR OUT_DIR [--trials 10] [SA SC BA]
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))

START = (-3.0, -6.0, 180.0)                     # c1, as in the v2.2 runs
SOFA9 = (-0.35, -7.15, 1.5708)
SOFA6 = (-2.25, -8.2, -1.5708)
BARRIER = (-3.6, -5.05, 2.1487)                 # experiments/tasks/approach_check.json, N4 guess
PLANT8 = (2.9, -4.75, 0.0)                      # same file, N4 answer from c1
SCEN = {"SA": (SOFA9, SOFA6, "settled"), "SC": (SOFA9, SOFA6, 0.3), "BA": (BARRIER, PLANT8, "settled")}
SETTLE_M = 0.15
REACH_M = 0.4
WATCH_S = 40.0
FIRST_TIMEOUT_S = 60.0


def run_trial(nav, sim, scen: str, arm: str) -> dict:
    from navagent.goals import Pose
    from navagent.reset import converge_reset
    g1, g2, trig = SCEN[scen]
    nav.unstick = False                         # the first goal never backs up (start is free anyway)
    r = converge_reset(nav, sim, *START)
    rec = {"scenario": scen, "arm": arm, "reset_ok": r["reset_wait"].get("localise_ok"), "samples": 0}
    n_goals0 = len(nav.goal_times())
    nav.navigate(Pose(*g1))
    t0 = nav.now()
    still = None
    truth = []                                  # (sim_t, x, y, yaw) at <= 10 Hz, diagnosis only (clearance, item 6)

    def log_truth():
        g = sim.gt()
        if g and g.get("x") is not None and (not truth or g["sim_time"] - truth[-1][0] >= 0.09):
            truth.append((round(g["sim_time"], 3), round(g["x"], 4), round(g["y"], 4), round(g["yaw"], 4)))
    while True:
        log_truth()
        p = nav._try_pose()
        d1 = None if p is None else math.hypot(p[0] - g1[0], p[1] - g1[1])
        v, w = nav.speed
        now = nav.now()
        if trig == "settled":
            ok = nav.nav_state() == "succeeded" or (d1 is not None and d1 < SETTLE_M)
            if ok and v < 0.05 and w < 0.05:
                still = still or now
                if now - still >= 1.0:
                    break
            else:
                still = None
        elif d1 is not None and d1 < trig:
            break
        if now - t0 > FIRST_TIMEOUT_S:
            rec["error"] = "first goal: trigger never fired"
            nav.cancel()
            return rec
        time.sleep(0.05)
    from navagent import unstick
    g = nav.costmap()
    rec["switch"] = {"t_from_start": round(now - t0, 2), "d_goal1_est": round(d1, 3), "first_state": nav.nav_state(),
                     "est": None if p is None else [round(x, 3) for x in p],
                     "cost_at_est": None if p is None else unstick.cost_at(g, *p[:2]),
                     "footprint_lethal": unstick.footprint_lethal(g, p)}   # logged for both arms
    nav.unstick = arm == "a"
    t_sw = nav.now()
    nav.navigate(Pose(*g2))
    arrived, t_arr, moved_from = None, None, p
    rec["truth_switch_index"] = len(truth)
    while nav.now() - t_sw < WATCH_S:
        log_truth()
        st = nav.nav_state()
        p = nav._try_pose()
        if p is not None and math.hypot(p[0] - g2[0], p[1] - g2[1]) <= REACH_M and t_arr is None:
            t_arr, arrived = round(nav.now() - t_sw, 2), "est_within"
        if st == "succeeded" and arrived != "nav2":
            t_arr = t_arr if t_arr is not None else round(nav.now() - t_sw, 2)
            arrived = arrived or "nav2"
        if st in ("succeeded", "failed") and nav.now() - t_sw > 2.0:
            break
        time.sleep(0.1)
    rec["second_state"] = nav.nav_state()
    rec["second_error"] = nav.last_error() if nav.nav_state() == "failed" else None
    rec["arrived"] = t_arr is not None
    rec["arrived_s"] = t_arr
    fbs = nav.goal_feedback()[n_goals0:]
    rec["max_recoveries_second"] = fbs[-1]["max_recoveries"] if len(fbs) >= 2 else None
    rec["unstick"] = [u for u in nav.unstick_log() if u["goal_index"] >= n_goals0 + 1]
    gt = sim.gt() or {}
    rec["final_true_dist_m"] = None if gt.get("x") is None else round(math.hypot(gt["x"] - g2[0], gt["y"] - g2[1]), 2)
    rec["watch_s"] = round(nav.now() - t_sw, 1)
    rec["truth"] = truth
    nav.cancel()
    nav.unstick = False
    return rec


def main(argv):
    from navagent.ros_backend import RosNav
    from run_m1 import SimIO
    io_dir, out = Path(argv[0]), Path(argv[1])
    trials = int(argv[argv.index("--trials") + 1]) if "--trials" in argv else 10
    scens = [s for s in argv[2:] if s in SCEN] or list(SCEN)
    out.mkdir(parents=True, exist_ok=True)
    nav = RosNav()
    nav.enable_amcl_pose()
    nav.wait_ready()
    sim = SimIO(io_dir)
    for k in range(trials):
        for s in scens:
            arms = ("current", "a") if (k + scens.index(s)) % 2 == 0 else ("a", "current")
            for arm in arms:
                rec = run_trial(nav, sim, s, arm)
                (out / f"{s}_{arm}_{k}.json").write_text(json.dumps(rec) + "\n")
                u = rec.get("unstick") or []
                steps = [(st["distance_m"], st["status"], st["error_code"], st["distance_traveled_m"]) for x in u for st in x["steps"]]
                print(s, arm, k, rec.get("error"), rec.get("arrived"), rec.get("arrived_s"), rec.get("second_state"),
                      rec.get("second_error"), rec.get("max_recoveries_second"), steps, flush=True)
    nav.close()


if __name__ == "__main__":
    main(sys.argv[1:])
