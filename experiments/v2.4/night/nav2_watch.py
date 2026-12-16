"""Nav2 liveness watcher for the v2.4 nights (round 16, user decision 2026-12-16; PREDICTIONS_v24.errata.md E3).

Reason: during the stage-8 dev check the Nav2 container froze (process alive, 0 % CPU, its nodes gone from DDS
discovery); `pgrep` still saw it. One long-lived process (one DDS participant for the whole night, so the check itself
does not add participants joining and leaving) writes one JSON line every PERIOD_S:
  {"t": ISO time, "map_publishers": n, "params": {node: ok}, "ok": map_publishers >= 1 and every node answered}
Parameters are read with rcl_interfaces GetParameters ("use_sim_time") from the main container nodes. Read only.

    python3 nav2_watch.py watch OUT.jsonl            (runs until killed; ROS sourced)
    python3 nav2_watch.py status OUT.jsonl [MAX_AGE_S] -> exit 0 if the last line is ok and newer than MAX_AGE_S,
                                                          1 if it is not ok, 2 if missing or stale (watcher not running)
The supervisor declares Nav2 stalled after two failing checks 15 s apart (night_supervisor.sh).
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

NS = "carter1"
NODES = ("amcl", "map_server", "controller_server", "planner_server", "bt_navigator")
PERIOD_S = 15.0
CALL_TIMEOUT_S = 3.0


def judge(map_publishers: int, params: dict) -> bool:
    return map_publishers >= 1 and bool(params) and all(params.values())


def status(path: Path, max_age_s: float = 40.0, now: float | None = None) -> int:
    try:
        lines = [x for x in path.read_text().splitlines() if x.strip()]
        last = json.loads(lines[-1])
    except (OSError, ValueError, IndexError):
        return 2
    t = datetime.fromisoformat(last["t"].replace("Z", "+00:00")).timestamp()
    if (now if now is not None else time.time()) - t > max_age_s:
        return 2
    return 0 if last.get("ok") else 1


def watch(path: Path) -> None:
    import rclpy
    from rcl_interfaces.srv import GetParameters
    rclpy.init()
    node = rclpy.create_node("navagent_nav2_watch")
    clients = {n: node.create_client(GetParameters, f"/{NS}/{n}/get_parameters") for n in NODES}
    try:
        while rclpy.ok():
            t0 = time.monotonic()
            end = t0 + 1.0
            while time.monotonic() < end:
                rclpy.spin_once(node, timeout_sec=0.1)
            params = {}
            for n, c in clients.items():
                if not c.service_is_ready():
                    params[n] = False
                    continue
                fut = c.call_async(GetParameters.Request(names=["use_sim_time"]))
                t1 = time.monotonic()
                while not fut.done() and time.monotonic() - t1 < CALL_TIMEOUT_S:
                    rclpy.spin_once(node, timeout_sec=0.05)
                params[n] = bool(fut.done() and fut.result() is not None and fut.result().values)
            mp = node.count_publishers(f"/{NS}/map")
            rec = {"t": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "map_publishers": mp,
                   "params": params, "ok": judge(mp, params)}
            with path.open("a") as f:
                f.write(json.dumps(rec) + "\n")
            time.sleep(max(0.0, PERIOD_S - (time.monotonic() - t0)))
    except Exception:                    # SIGTERM: rclpy's handler shuts the context down under us
        if rclpy.ok():
            raise
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "watch":
        watch(Path(sys.argv[2]))
    elif len(sys.argv) >= 3 and sys.argv[1] == "status":
        sys.exit(status(Path(sys.argv[2]), float(sys.argv[3]) if len(sys.argv) > 3 else 40.0))
    else:
        sys.exit(__doc__)
