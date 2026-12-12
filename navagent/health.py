"""Nav2 pre-episode health check (2026-12-13; after Nav2 hung for ~2 h between runs, stage-1b report).

Before every episode the runner checks that
  1. every Nav2 lifecycle manager reports is_active, and every core lifecycle node is in state "active"
     (each service: up to 10 s to be discovered, then 3 s to answer, one retry; the times are logged);
  2. Nav2 accepts a test goal (the robot's current estimated pose) and acknowledges its cancel, each
     within a time limit.
If any check fails the whole run stops and the failure is logged; no further episodes run.

The ROS calls live in RosNav.health_probe(); this module only decides, so it is testable without ROS.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

MANAGERS = ("lifecycle_manager_localization", "lifecycle_manager_navigation", "lifecycle_manager_costmap_filters")
NODES = ("map_server", "amcl", "planner_server", "controller_server", "behavior_server", "bt_navigator",
         "velocity_smoother", "collision_monitor", "global_costmap/global_costmap", "local_costmap/local_costmap",
         "filter_mask_server", "costmap_filter_info_server")
ACCEPT_TIMEOUT_S = 5.0   # wall seconds for the test goal to be accepted
CANCEL_TIMEOUT_S = 5.0   # wall seconds for the cancel to be acknowledged (or the goal to end)


def evaluate(probe: dict) -> dict:
    """probe = {"managers": {name: bool|None}, "nodes": {name: label|None},
                "goal": {"accepted": bool|None, "accept_s": float|None, "ended": bool|None, "end_s": float|None}}
    None means no answer in time. Returns {"ok": bool, "failures": [str, ...], **probe}."""
    fail = []
    for name in MANAGERS:
        if probe.get("managers", {}).get(name) is not True:
            fail.append(f"manager {name}: {probe.get('managers', {}).get(name)}")
    for name in NODES:
        if probe.get("nodes", {}).get(name) != "active":
            fail.append(f"node {name}: {probe.get('nodes', {}).get(name)}")
    g = probe.get("goal") or {}
    if g.get("accepted") is not True:
        fail.append(f"test goal not accepted: {g.get('accepted')}")
    elif g.get("ended") is not True:
        fail.append("test goal cancel not acknowledged")
    return {"ok": not fail, "failures": fail, **probe}


def preflight(nav, emit=None) -> dict:
    """Run the probe on ``nav`` (RosNav or a fake with health_probe()), log a ``health`` event, return the verdict."""
    res = evaluate(nav.health_probe(ACCEPT_TIMEOUT_S, CANCEL_TIMEOUT_S))
    if emit is not None:
        emit("health", **res)
    return res


class HealthFailed(Exception):
    pass


def health_gate(nav, emit, out: Path, episode: str) -> dict:
    """Runner hook before each episode: on failure write HEALTH_FAILED.json in the run dir and raise HealthFailed,
    so the runner stops the whole run instead of continuing."""
    res = preflight(nav, emit)
    if not res["ok"]:
        (Path(out) / "HEALTH_FAILED.json").write_text(json.dumps({"episode": episode, "at": round(time.time(), 3), **res},
                                                                  ensure_ascii=False, indent=1))
        print(f"Nav2 health check failed before {episode}: {res['failures']} -> run stopped", flush=True)
        raise HealthFailed(episode)
    return res
