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

cap_clock="sim" (v2.3, user approval 2026-12-14 round 3; PROPOSAL_v2.3 §c): the C2 and C3 caps are simulated seconds
(CAP_SIM; the simulator ran at ~0.68x real time, so the wall-clock C3 cap cut off 85/240 v2.2 resets), and the record
adds the value of every sub-condition when the step ended (``localise_last``, ``costmap_last``) and the sim rate.
C1 and the resend period are unchanged. The default ("wall") is the reset as before, record included.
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
CAP_SIM = {"localise": 4.0, "costmap": 2.5}   # simulated s (cap_clock="sim")
POLL_S = 0.05


def _yaw_err(a: float, b: float) -> float:
    return abs((a - b + math.pi) % (2 * math.pi) - math.pi)


def near(pose, x: float, y: float, yaw: float) -> bool:
    return pose is not None and math.hypot(pose[0] - x, pose[1] - y) <= POS_TOL and _yaw_err(pose[2], yaw) <= YAW_TOL


def _sub(a, tf, x: float, y: float, yaw: float, sent_stamp: float) -> dict:
    """Values of every C2 sub-condition (cap_clock="sim" record)."""
    out = {"amcl": a is not None, "tf": tf is not None}
    if a is not None:
        out.update(stamp_minus_send_s=round(a[4] - sent_stamp, 3), pos_err_m=round(math.hypot(a[0] - x, a[1] - y), 4),
                   yaw_err_deg=round(math.degrees(_yaw_err(a[2], yaw)), 2), std_xy=round(a[3], 4))
    if tf is not None:
        out.update(tf_pos_err_m=round(math.hypot(tf[0] - x, tf[1] - y), 4),
                   tf_yaw_err_deg=round(math.degrees(_yaw_err(tf[2], yaw)), 2))
    return out


def converge_reset(nav, sim, x: float, y: float, yaw_deg: float, clock=time.monotonic, sleep=time.sleep,
                   cap_clock: str = "wall") -> dict:
    """Runs the reset; returns {"reset": sim.reset result, "costmaps_cleared": bool, "reset_wait": record}.

    nav must provide: cancel(), speed (|v|, |w|), reset_state(), set_initial_pose(x, y, yaw), sim_now(),
    amcl_pose() -> (x, y, yaw, std_xy, stamp) or None, _try_pose() -> (x, y, yaw) or None,
    clear_costmaps() -> bool, global_costmap_stamp() -> float or None."""
    if cap_clock not in ("wall", "sim"):
        raise ValueError(cap_clock)
    simcap = cap_clock == "sim"
    yaw = math.radians(yaw_deg)
    rec = {"mode": "converge", "criteria": "navagent/reset.py C1-C3"}
    if simcap:
        rec.update(cap_clock="sim", caps_sim_s=dict(CAP_SIM))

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
    s1 = nav.sim_now() if simcap else None
    sends, last_send = 0, None
    a_last = None
    ok = False
    while True:
        if last_send is None or clock() - last_send >= RESEND_S:
            nav.set_initial_pose(x, y, yaw)
            sends += 1
            last_send = clock()
            sent_stamp = nav.sim_now()
        a = nav.amcl_pose()
        tf = nav._try_pose()
        if a is not None:
            a_last = a
        if (a is not None and a[4] >= sent_stamp and near(a[:3], x, y, yaw) and a[3] <= STD_TOL
                and near(tf, x, y, yaw)):
            ok = True
            break
        if (nav.sim_now() - s1 >= CAP_SIM["localise"]) if simcap else (clock() - t1 >= CAP["localise"]):
            break
        sleep(POLL_S)
    if simcap:
        rec["localise_last"] = _sub(a_last, tf, x, y, yaw, sent_stamp)   # last AMCL pose seen (None right after a resend)
        rec["localise_last"]["amcl_now"] = a is not None
        rec["localise_sim_s"] = round(nav.sim_now() - s1, 3)
    rec["localise_s"] = round(clock() - t1, 3)
    rec["localise_ok"] = ok
    rec["initial_pose_sends"] = sends

    t2 = clock()
    cleared_at = nav.sim_now()
    cleared = nav.clear_costmaps()
    ok = False
    st = None
    while ((nav.sim_now() - cleared_at < CAP_SIM["costmap"]) if simcap else (clock() - t2 < CAP["costmap"])):
        st = nav.global_costmap_stamp()
        if st is not None and st >= cleared_at + GLOBAL_PERIOD_S:
            ok = True
            break
        sleep(POLL_S)
    if simcap:
        rec["costmap_last"] = {"stamp_minus_clear_s": None if st is None else round(st - cleared_at, 3),
                               "needed_s": GLOBAL_PERIOD_S}
        rec["costmap_sim_s"] = round(nav.sim_now() - cleared_at, 3)
    rec["costmap_s"] = round(clock() - t2, 3)
    rec["costmap_ok"] = ok
    rec["total_s"] = round(clock() - t0, 3)
    if simcap:
        wall = clock() - t1
        rec["sim_rate"] = None if wall <= 0 else round((nav.sim_now() - s1) / wall, 3)
    return {"reset": done, "costmaps_cleared": cleared, "reset_wait": rec}
