"""Round 18 part 4: check the best offline candidates of search.py with Nav2's own planner. Only the planner's
ComputePathToPose action is called, with use_start = true and an explicit start pose: no goal is sent to the
navigator, nothing moves (user: "可以向 Nav2 查詢路徑，不得讓車移動"). For each candidate the planned path is
sampled every 0.25 m and find's first result is recomputed along it, as in search.py. The live global costmap holds
the current scan marks around the robot's present pose only, so distant parts of the path are planned on the static
layers (inference; recorded).

    source /opt/ros/jazzy/setup.bash
    /usr/bin/python3 experiments/v2.4/findref_search/path_check.py OBJECTS_JSON SEARCH_JSON OUT_JSON [--top N]
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent"), str(Path(__file__).resolve().parent)]
import search as S  # noqa: E402


def plan(node, client, start, goal_xy, goal_yaw):
    from geometry_msgs.msg import PoseStamped
    from nav2_msgs.action import ComputePathToPose
    import rclpy

    def ps(x, y, yaw):
        p = PoseStamped()
        p.header.frame_id = "map"
        p.pose.position.x, p.pose.position.y = float(x), float(y)
        p.pose.orientation.z, p.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        return p
    g = ComputePathToPose.Goal()
    g.start, g.goal, g.use_start, g.planner_id = ps(*start, 0.0), ps(*goal_xy, goal_yaw), True, ""
    fut = client.send_goal_async(g)
    rclpy.spin_until_future_complete(node, fut, timeout_sec=10.0)
    gh = fut.result()
    if gh is None or not gh.accepted:
        return None, "rejected"
    rf = gh.get_result_async()
    rclpy.spin_until_future_complete(node, rf, timeout_sec=20.0)
    res = rf.result()
    if res is None:
        return None, "timeout"
    r = res.result
    pts = [(p.pose.position.x, p.pose.position.y) for p in r.path.poses]
    return (pts or None), getattr(r, "error_code", None)


def main(argv=None) -> int:
    a = list(argv or sys.argv[1:])
    top = 15
    if "--top" in a:
        i = a.index("--top")
        top = int(a[i + 1])
        del a[i:i + 2]
    objects, search_json, out = Path(a[0]), Path(a[1]), Path(a[2])
    import rclpy
    from rclpy.action import ActionClient
    from nav2_msgs.action import ComputePathToPose
    from memory_versions import floor_filter
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    keep, _ = floor_filter("v2.1")
    mem = SemanticMemory.from_sim_dump(objects, exclude_labels=STRUCTURE, include=keep)
    rows = json.loads(search_json.read_text())["rows"][:top]
    rclpy.init()
    node = rclpy.create_node("navagent_path_check")
    client = ActionClient(node, ComputePathToPose, "/carter1/compute_path_to_pose")
    if not client.wait_for_server(timeout_sec=10.0):
        raise SystemExit("planner action not available")
    res = []
    for r in rows:
        ax, ay = r["approach"]
        pts, code = plan(node, client, r["start"], (ax, ay), 0.0)
        rec = {k: r[k] for k in ("class", "start", "first_at_instruction", "spec_target")}
        rec["offline_switch"] = r["switch"]
        if not pts:
            rec.update(nav2="no_path", code=code)
        else:
            sm = S.resample(pts, S.SAMPLE_M)
            along, prev, sw = 0.0, sm[0], None
            for p in sm[1:]:
                along += math.hypot(p[0] - prev[0], p[1] - prev[1])
                prev = p
                f = S.first(mem, r["class"], p)
                if f != r["first_at_instruction"]:
                    sw = {"along_m": round(along, 2), "at": [round(p[0], 2), round(p[1], 2)], "first_there": f}
                    break
            total = sum(math.hypot(b[0] - q[0], b[1] - q[1]) for q, b in zip(pts, pts[1:]))
            rec.update(nav2="ok", nav2_path_m=round(total, 2), nav2_switch=sw,
                       nav2_path=[[round(x, 2), round(y, 2)] for x, y in S.resample(pts, 0.5)])
        res.append(rec)
        print(json.dumps({k: rec.get(k) for k in ("class", "start", "nav2", "nav2_path_m", "nav2_switch")}), flush=True)
        time.sleep(0.2)
    out.write_text(json.dumps({"note": "Nav2 ComputePathToPose (use_start, no motion)", "rows": res},
                              ensure_ascii=False) + "\n")
    node.destroy_node()
    rclpy.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
