"""Wheel odometry against simulator truth, for post-hoc diagnosis only (user approval 2026-12-14, round 2 item 2).

The runner's sampler pairs, at each 10 Hz sample, the latest wheel-odometry pose (chassis/odom, odom frame) with
the simulator's true pose. Logged as a separate ``odom_samples`` event after ``samples``; the existing ``samples``
records are unchanged. Truth here is an evaluation field (NTB-6): nothing on the agent side reads this event.
Stdlib only.
"""
from __future__ import annotations


def odom_sample(gt: dict, odom) -> dict | None:
    """gt: simulator truth {"sim_time", "x", "y", "yaw"}; odom: (x, y, yaw, stamp_s) or None."""
    if odom is None:
        return None
    ox, oy, oyaw, stamp = odom
    return {"sim_t": gt.get("sim_time"), "gyaw": None if gt.get("yaw") is None else round(gt["yaw"], 4),
            "ox": round(ox, 4), "oy": round(oy, 4), "oyaw": round(oyaw, 4), "ostamp": round(stamp, 3)}
