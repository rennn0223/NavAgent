"""Candidates and common path prefix per task (user decision 2026-12-13, item 1). No simulation run, no strategy.

Needs the Nav2 stack up (planner_server + global costmap) but does not move the robot: approach poses come from
GoalValidator.approach on the live global costmap (as the agent does), paths from Nav2 ComputePathToPose with
use_start=True from the B-3b start pose.

Per task: rule-baseline candidates (navagent/rules.py), approach pose and Nav2 path length per candidate,
pairwise divergence point (first point on a path more than DIVERGE_M from the other path), the common prefix of
ALL candidates (shortest such prefix over pairs, measured along the shortest path), and its share of the
shortest path. Also: which object the LLM chose in each B-3b episode (its go_to), and whether S1's guess (the
nearest candidate, straight line, as SemanticMemory.find) is that object or within SAME_PLACE_M of its approach.

    source /opt/ros/jazzy/setup.bash && /usr/bin/python3 experiments/v2.1_stage4/candidates.py \
        --io-dir <io> --out experiments/v2.1_stage4/candidates.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

DIVERGE_M = 0.5        # user: paths more than 0.5 m apart = divergence point
SAME_PLACE_M = 0.5     # S1 guess counts as the LLM's target if the approach poses are this close
B3B = {"Qwen3.5-4B": "20261213T065446Z_6aa145c6", "Qwen4-35B-A3B": "20261213T063635Z_38f0608f",
       "Qwen3.5-27B": "20261213T071013Z_29638a20"}


def plen(p):
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def dist_to_path(pt, path):
    best = float("inf")
    for a, b in zip(path, path[1:]):
        ax, ay = a
        dx, dy = b[0] - ax, b[1] - ay
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((pt[0] - ax) * dx + (pt[1] - ay) * dy) / L2))
        best = min(best, math.hypot(pt[0] - ax - t * dx, pt[1] - ay - t * dy))
    return best if len(path) > 1 else math.dist(pt, path[0])


def prefix_until_diverge(p, q, step=0.05):
    """Arc length along p before p first gets more than DIVERGE_M from path q."""
    s = 0.0
    for a, b in zip(p, p[1:]):
        seg = math.dist(a, b)
        n = max(1, int(seg / step))
        for k in range(n):
            t = k / n
            pt = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            if dist_to_path(pt, q) > DIVERGE_M:
                return s + t * seg
        s += seg
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--io-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)

    import rclpy
    from rclpy.action import ActionClient
    from geometry_msgs.msg import PoseStamped
    from nav2_msgs.action import ComputePathToPose
    from navagent.labels import STRUCTURE
    from navagent.memory import SemanticMemory
    from navagent.ros_backend import RosNav
    from run_m1 import make_validator
    from navagent.rules import candidates

    tasks = json.loads((ROOT / "experiments" / "nav2_agent" / "tasks_m1.json").read_text())["tasks"]
    memory = SemanticMemory.from_sim_dump(a.io_dir / "objects.json", exclude_labels=STRUCTURE)
    nav = RosNav()
    nav.wait_ready()
    validator, _ = make_validator(nav)
    ac = ActionClient(nav.node, ComputePathToPose, f"/{nav.ns}/compute_path_to_pose")
    if not ac.wait_for_server(timeout_sec=10):
        raise SystemExit("no compute_path_to_pose")

    def pose_msg(x, y, yaw):
        m = PoseStamped()
        m.header.frame_id = "map"
        m.pose.position.x, m.pose.position.y = float(x), float(y)
        m.pose.orientation.z, m.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        return m

    def plan(start, goal):
        g = ComputePathToPose.Goal()
        g.start, g.goal, g.use_start = pose_msg(*start), pose_msg(*goal), True
        fut = ac.send_goal_async(g)
        t0 = time.time()
        while not fut.done() and time.time() - t0 < 10:
            time.sleep(0.01)
        h = fut.result()
        if h is None or not h.accepted:
            return None
        rf = h.get_result_async()
        while not rf.done() and time.time() - t0 < 20:
            time.sleep(0.01)
        r = rf.result()
        if r is None or not r.result.path.poses:
            return None
        return [(p.pose.position.x, p.pose.position.y) for p in r.result.path.poses]

    runs = ROOT / "experiments" / "nav2_agent" / "runs"
    out = {"diverge_m": DIVERGE_M, "same_place_m": SAME_PLACE_M, "memory_objects": len(memory.objects), "tasks": []}
    for t in tasks:
        ev0 = [json.loads(x) for x in (runs / B3B["Qwen4-35B-A3B"] / f"{t['id']}_t0.jsonl").read_text().splitlines()]
        rs = next(e for e in ev0 if e["event"] == "start")["reset"]
        start = (rs["x"], rs["y"], math.radians(t["start"]["yaw_deg"]))
        cands = candidates(t["instruction"], memory, start[:2])
        rows = []
        for o in cands:
            try:
                p = validator.approach(o, start[:2])
            except Exception as exc:  # GoalError NO_APPROACH / NOT_REACHABLE
                rows.append({"id": o.id, "error": getattr(exc, "code", str(exc))})
                continue
            path = plan(start, (p.x, p.y, p.yaw))
            rows.append({"id": o.id, "straight_m": round(o.dist(*start[:2]), 2), "approach": [p.x, p.y, p.yaw],
                         "path_m": round(plen(path), 2) if path else None, "_path": path})
        ok = [r for r in rows if r.get("_path")]
        ok.sort(key=lambda r: r["path_m"])
        shortest = ok[0] if ok else None
        prefix = None
        if len(ok) > 1:
            prefix = min(prefix_until_diverge(shortest["_path"], r["_path"]) for r in ok[1:])
        elif len(ok) == 1:
            prefix = shortest["path_m"]
        # distinct places: approach poses farther than SAME_PLACE_M apart
        places = []
        for r in ok:
            if not any(math.dist(r["approach"][:2], q[:2]) <= SAME_PLACE_M for q in places):
                places.append(r["approach"])
        nearest = cands[0].id if cands else None
        chosen = {}
        for model, run in B3B.items():
            for f in sorted((runs / run).glob(f"{t['id']}_t*.jsonl")):
                ev = [json.loads(x) for x in f.read_text().splitlines()]
                gid = next((e["id"] for e in ev if e["event"] == "goal"), None)
                if gid is None:
                    chosen[f"{model}/{f.stem}"] = None
                    continue
                gr = next((r for r in ok if r["id"] == gid), None)
                nr = next((r for r in ok if r["id"] == nearest), None)
                same = gid == nearest or (gr and nr and math.dist(gr["approach"][:2], nr["approach"][:2]) <= SAME_PLACE_M)
                pre = prefix_until_diverge(gr["_path"], nr["_path"]) if gr and nr else None
                chosen[f"{model}/{f.stem}"] = {"goal_id": gid, "s1_guess_right": bool(same),
                                               "s1_shared_prefix_m": round(pre, 2) if pre is not None else None}
        out["tasks"].append({
            "id": t["id"], "instruction": t["instruction"], "start": [round(v, 3) for v in start],
            "classes": sorted({o.label for o in cands}), "candidates": len(cands), "reachable": len(ok),
            "distinct_places": len(places), "nearest_straight": nearest,
            "shortest_path": {"id": shortest["id"], "path_m": shortest["path_m"]} if shortest else None,
            "common_prefix_m": round(prefix, 2) if prefix is not None else None,
            "common_prefix_share": round(prefix / shortest["path_m"], 3) if prefix is not None and shortest else None,
            "per_candidate": [{k: v for k, v in r.items() if k != "_path"} for r in sorted(rows, key=lambda r: r.get("path_m") or 1e9)],
            "llm_choice": chosen})
        print(t["id"], len(cands), "cands", len(ok), "reachable", len(places), "places",
              "shortest", shortest and shortest["path_m"], "prefix", out["tasks"][-1]["common_prefix_m"], flush=True)
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    nav.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
