"""POST-HOC probe (overnight item 2a): can Nav2 plan to the Sofa6 approach poses from the retarget / stuck poses?
ComputePathToPose with use_start=True: the robot is not moved. Run only while no episode is running. Answers
"plannable", not "followable by the controller". Records path length and the planner's error code / message.

    source /opt/ros/jazzy/setup.bash && /usr/bin/python3 experiments/v2.2/diag/sofa6_planner_probe.py OUT_JSON
"""
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
DIAG = json.loads((Path(__file__).parent / "sofa_behind_stuck.json").read_text())


def main(out):
    from rclpy.action import ActionClient
    from geometry_msgs.msg import PoseStamped
    from nav2_msgs.action import ComputePathToPose
    from navagent.ros_backend import RosNav
    nav = RosNav()
    nav.wait_ready()
    ac = ActionClient(nav.node, ComputePathToPose, f"/{nav.ns}/compute_path_to_pose")
    if not ac.wait_for_server(timeout_sec=10):
        raise SystemExit("no compute_path_to_pose")

    def msg(x, y, yaw):
        m = PoseStamped()
        m.header.frame_id = "map"
        m.pose.position.x, m.pose.position.y = float(x), float(y)
        m.pose.orientation.z, m.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        return m

    def plan(s, g):
        goal = ComputePathToPose.Goal()
        goal.start, goal.goal, goal.use_start = msg(*s), msg(*g), True
        fut = ac.send_goal_async(goal)
        t0 = time.time()
        while not fut.done() and time.time() - t0 < 10:
            time.sleep(0.01)
        h = fut.result()
        if h is None or not h.accepted:
            return {"accepted": False}
        rf = h.get_result_async()
        while not rf.done() and time.time() - t0 < 20:
            time.sleep(0.01)
        r = rf.result()
        if r is None:
            return {"accepted": True, "result": None}
        pts = [(p.pose.position.x, p.pose.position.y) for p in r.result.path.poses]
        return {"accepted": True, "status": r.status, "error_code": getattr(r.result, "error_code", None),
                "error_msg": getattr(r.result, "error_msg", None) or None,
                "path_m": round(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])), 2) if pts else None, "n_poses": len(pts)}

    rows = []
    for rec in DIAG:
        if "retarget" not in rec:
            continue
        g = rec["goals"][0]["pose"]
        goal = (g["x"], g["y"], g["yaw"])
        rt = rec["retarget"]["est"]
        starts = {"retarget_pose": (rt["x"], rt["y"], 0.0)}
        if "stuck_summary" in rec:
            p = rec["stuck_summary"]["pose"]
            starts["stuck_pose"] = (p["x"], p["y"], p["yaw"])
        for name, s in starts.items():
            rows.append({"episode": rec["episode"], "status": rec["status"], "from": name, "start": s, "goal": goal, **plan(s, goal)})
    rows.append({"episode": "reference", "from": "c1_start", "start": (-3.0, -6.0, math.pi), "goal": (-2.25, -8.2, -math.pi / 2),
                 **plan((-3.0, -6.0, math.pi), (-2.25, -8.2, -math.pi / 2))})
    Path(out).write_text(json.dumps(rows, indent=1) + "\n")
    for r in rows:
        print(r["episode"][:40], r["from"], r.get("status"), r.get("error_code"), r.get("path_m"))
    nav.close()


if __name__ == "__main__":
    main(sys.argv[1])
