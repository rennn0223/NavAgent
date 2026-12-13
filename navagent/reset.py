"""Episode reset that waits for conditions instead of fixed sleeps (user approval 2026-12-13: for new
experiments only, after L1 and the S1g smoke test; criteria in experiments/RESET_CONVERGE.md). Stdlib only.

The fixed reset in run_m1.py is: cancel, 1 s; teleport; 3 x (initial pose, 1 s); clear costmaps, 2 s.
The converge reset has the same steps, and each fixed sleep becomes "wait until the condition holds, at most the
old fixed time":
  C1 stopped:   |v| < STOP_V and |w| < STOP_W (wheel odometry) held for HOLD_S                      cap 1.0 s
  C2 localised: an AMCL pose stamped at or after the last initial pose, within POS_TOL / YAW_TOL of the start,
                with position std <= STD_TOL, and the map->base_link TF within the same tolerances;
                the initial pose is re-sent every RESEND_S while not converged                       cap 3.0 s
  C3 costmaps:  a global costmap published with a stamp >= (sim time of the clear + GLOBAL_PERIOD_S),
                i.e. one full global update after the clear                                           cap 2.0 s
Reaching a cap is not an error: the step ends as the fixed reset would have, and the record says so.
"""
from __future__ import annotations

import math
import time

STOP_V, STOP_W = 0.05, 0.05   # same stationary thresholds as run_m1
HOLD_S = 0.3
POS_TOL, YAW_TOL, STD_TOL = 0.05, math.radians(3.0), 0.10
RESEND_S = 1.0
GLOBAL_PERIOD_S = 1.0          # global_costmap update_frequency 1.0 Hz (nav2_carter1.yaml)
CAP = {"stop": 1.0, "localise": 3.0, "costmap": 2.0}
POLL_S = 0.05


def _yaw_err(a: float, b: float) -> float:
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def near(pose, x: float, y: float, yaw: float) -> bool:
    return pose is not None and math.hypot(pose[0] - x, pose[1] - y) <= POS_TOL and _yaw_err(pose[2], yaw) <= YAW_TOL


def converge_reset(nav, sim, x: float, y: float, yaw_deg: float, clock=time.monotonic, sleep=time.sleep) -> dict:
    """Runs the reset; returns {"reset": sim.reset result, "costmaps_cleared": bool, "reset_wait": record}.

    nav must provide: cancel(), speed (|v|, |w|), reset_state(), set_initial_pose(x, y, yaw), sim_now(),
    amcl_pose() -> (x, y, yaw, std_xy, stamp) or None, _try_pose() -> (x, y, yaw) or None,
    clear_costmaps() -> bool, global_costmap_stamp() -> float or None."""
    yaw = math.radians(yaw_deg)
    rec = {"mode": "converge", "criteria": "navagent/reset.py C1-C3"}

    t0 = clock()
    nav.cancel()
    still_since = None
    while clock() - t0 < CAP["stop"]:
        v, w = nav.speed
        if v < STOP_V and w < STOP_W:
            still_since = clock() if still_since is None else still_since
            if clock() - still_since >= HOLD_S:
                break
        else:
            still_since = None
        sleep(POLL_S)
    rec["stop_s"] = round(clock() - t0, 3)
    rec["stop_ok"] = still_since is not None and clock() - still_since >= HOLD_S

    nav.reset_state()
    done = sim.reset(x, y, yaw_deg)

    t1 = clock()
    sends, last_send = 0, None
    ok = False
    while True:
        if last_send is None or clock() - last_send >= RESEND_S:
            nav.set_initial_pose(x, y, yaw)
            sends += 1
            last_send = clock()
            sent_stamp = nav.sim_now()
        a = nav.amcl_pose()
        if (a is not None and a[4] >= sent_stamp and near(a[:3], x, y, yaw) and a[3] <= STD_TOL
                and near(nav._try_pose(), x, y, yaw)):
            ok = True
            break
        if clock() - t1 >= CAP["localise"]:
            break
        sleep(POLL_S)
    rec["localise_s"] = round(clock() - t1, 3)
    rec["localise_ok"] = ok
    rec["initial_pose_sends"] = sends

    t2 = clock()
    cleared_at = nav.sim_now()
    cleared = nav.clear_costmaps()
    ok = False
    while clock() - t2 < CAP["costmap"]:
        s = nav.global_costmap_stamp()
        if s is not None and s >= cleared_at + GLOBAL_PERIOD_S:
            ok = True
            break
        sleep(POLL_S)
    rec["costmap_s"] = round(clock() - t2, 3)
    rec["costmap_ok"] = ok
    rec["total_s"] = round(clock() - t0, 3)
    return {"reset": done, "costmaps_cleared": cleared, "reset_wait": rec}
