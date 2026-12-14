"""DIAGNOSTIC PROBE (user request 2026-12-14, item 2): does "sofa-behind retarget -> STUCK" depend on the start pose
being close to an obstacle, or on switching goals while moving? No LLM; Nav2 goals only. Not part of any experiment.

Each trial: converge reset at c1 (-3, -6, 180 deg) as in the v2.2 runs, send the Sofa9 approach goal, then send the
Sofa6 approach goal (same action client, so Nav2 preempts the running goal exactly like the agent does) when:
  A  the Sofa9 goal has SUCCEEDED and the robot has been still for 1 s       (start next to Sofa9, no motion)
  B  the estimated distance to the Sofa9 goal first drops below 2.0 m        (moving, > 1.5 m from Sofa9)
  C  the estimated distance to the Sofa9 goal first drops below 0.3 m        (moving, next to Sofa9: original case)
then watch for WATCH_S of simulated time. Recorded at 10 Hz: estimated and true pose, wheel speed, controller output
(cmd_vel_nav), collision-monitor output (cmd_vel) and state, NavigateToPose feedback (distance_remaining,
number_of_recoveries); behavior-tree status changes; local costmap snapshots at the switch and SNAP_AFTER_S later
(plus the global costmap around the robot at the second snapshot). Truth (gt_pose.json) is used for "did it move".

    source /opt/ros/jazzy/setup.bash && /usr/bin/python3 experiments/v2.2/diag/switch_probe.py IO_DIR OUT_DIR [A B C] [--trials 3]
"""
from __future__ import annotations

import base64
import json
import math
import sys
import threading
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))

START = (-3.0, -6.0, 180.0)
SOFA9 = (-0.35, -7.15, 1.5708)     # approach pose used by S0 / S1-v2.2 (sofa_behind_stuck.json)
SOFA6 = (-2.25, -8.2, -1.5708)     # approach pose of the v2.2 retargets
WATCH_S = 40.0                     # > the agent's 30 s NO_PROGRESS window
SNAP_AFTER_S = 10.0
TRIGGER = {"B": 2.0, "C": 0.3}
# Mitigation variants (user request 2026-12-14 round 2, item 3; probes only):
#   base     as above
#   backup   at the trigger: cancel the Sofa9 goal, BackUp 0.3 m at 0.1 m/s (behavior server), then send Sofa6
#   offset   both approach poses 0.2 m farther from their sofa (Sofa9 faces +y, Sofa6 faces -y)
#   padding  global costmap footprint_padding 0.25 -> 0.03 (set at run time by main(), restored afterwards)
OFFSET_M = 0.2
A_NEAR_M = 0.15
BACKUP_M, BACKUP_SPEED = 0.3, 0.1


def goals(variant):
    if variant == "offset":
        return (SOFA9[0], SOFA9[1] - OFFSET_M, SOFA9[2]), (SOFA6[0], SOFA6[1] + OFFSET_M, SOFA6[2])
    return SOFA9, SOFA6


def grid_blob(m):
    i = m.info
    return {"w": i.width, "h": i.height, "res": round(i.resolution, 4),
            "origin": [round(i.origin.position.x, 3), round(i.origin.position.y, 3)],
            "stamp": m.header.stamp.sec + m.header.stamp.nanosec * 1e-9,
            "data_zlib_b64": base64.b64encode(zlib.compress(bytes((v & 0xFF) for v in m.data))).decode()}


def crop(m, cx, cy, half=3.0):
    i = m.info
    r, ox, oy = i.resolution, i.origin.position.x, i.origin.position.y
    x0, x1 = max(0, int((cx - half - ox) / r)), min(i.width, int((cx + half - ox) / r))
    y0, y1 = max(0, int((cy - half - oy) / r)), min(i.height, int((cy + half - oy) / r))
    data = [m.data[y * i.width + x] for y in range(y0, y1) for x in range(x0, x1)]
    return {"w": x1 - x0, "h": y1 - y0, "res": round(r, 4), "origin": [round(ox + x0 * r, 3), round(oy + y0 * r, 3)],
            "stamp": m.header.stamp.sec + m.header.stamp.nanosec * 1e-9,
            "data_zlib_b64": base64.b64encode(zlib.compress(bytes((v & 0xFF) for v in data))).decode()}


class Probe:
    a_near = False

    def __init__(self, io_dir: Path):
        from rclpy.action import ActionClient
        from geometry_msgs.msg import Twist
        from nav2_msgs.action import NavigateToPose
        from nav2_msgs.msg import BehaviorTreeLog, CollisionMonitorState
        from nav_msgs.msg import OccupancyGrid, Path as NavPath
        from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
        from navagent.ros_backend import RosNav
        from run_m1 import SimIO
        self.NavigateToPose = NavigateToPose
        self.nav = RosNav()
        self.nav.enable_amcl_pose()
        self.nav.wait_ready()
        self.sim = SimIO(io_dir)
        n, ns = self.nav.node, self.nav.ns
        self.ac = ActionClient(n, NavigateToPose, f"/{ns}/navigate_to_pose")
        self.ac.wait_for_server(timeout_sec=10)
        self.lock = threading.Lock()
        self.fb = {}
        self.cmd_nav = self.cmd_out = (0.0, 0.0)
        self.cm_state = None
        self.bt: list[dict] = []
        self.local = None
        self.plan_len = None
        n.create_subscription(Twist, f"/{ns}/cmd_vel_nav", lambda m: setattr(self, "cmd_nav", (m.linear.x, m.angular.z)), 10)
        n.create_subscription(Twist, f"/{ns}/cmd_vel", lambda m: setattr(self, "cmd_out", (m.linear.x, m.angular.z)), 10)
        n.create_subscription(CollisionMonitorState, f"/{ns}/collision_monitor_state",
                              lambda m: setattr(self, "cm_state", (int(m.action_type), m.polygon_name)), 10)
        n.create_subscription(BehaviorTreeLog, f"/{ns}/behavior_tree_log", self._on_bt, 50)
        n.create_subscription(OccupancyGrid, f"/{ns}/local_costmap/costmap", lambda m: setattr(self, "local", m), 5)
        n.create_subscription(NavPath, f"/{ns}/plan", self._on_plan, 5)
        self._bt_on = False
        self._handles = []

    def _on_bt(self, m):
        if not self._bt_on:
            return
        with self.lock:
            for e in m.event_log:
                self.bt.append({"sim_t": e.timestamp.sec + e.timestamp.nanosec * 1e-9, "node": e.node_name,
                                "from": e.previous_status, "to": e.current_status})

    def _on_plan(self, m):
        pts = [(p.pose.position.x, p.pose.position.y) for p in m.poses]
        self.plan_len = (round(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])), 2) if pts else 0.0,
                         m.header.stamp.sec + m.header.stamp.nanosec * 1e-9)

    def send(self, pose, tag):
        g = self.NavigateToPose.Goal()
        g.pose.header.frame_id = "map"
        g.pose.pose.position.x, g.pose.pose.position.y = pose[0], pose[1]
        g.pose.pose.orientation.z, g.pose.pose.orientation.w = math.sin(pose[2] / 2), math.cos(pose[2] / 2)
        st = {"tag": tag, "status": None, "error_code": None, "error_msg": None, "accepted": None}

        def on_fb(f):
            fb = f.feedback
            self.fb = {"goal": tag, "dist_rem": round(fb.distance_remaining, 2), "recoveries": int(fb.number_of_recoveries),
                       "nav_time": fb.navigation_time.sec + fb.navigation_time.nanosec * 1e-9}

        def on_res(fut):
            r = fut.result()
            st["status"] = int(r.status)
            st["error_code"] = int(getattr(r.result, "error_code", 0))
            st["error_msg"] = str(getattr(r.result, "error_msg", "")) or None

        def on_acc(fut):
            h = fut.result()
            st["accepted"] = bool(h.accepted)
            if h.accepted:
                self._handles.append(h)
                h.get_result_async().add_done_callback(on_res)

        self.ac.send_goal_async(g, feedback_callback=on_fb).add_done_callback(on_acc)
        return st

    def sample(self):
        g = self.sim.gt() or {}
        e = self.nav._try_pose()
        v, w = self.nav.speed
        return {"sim_t": g.get("sim_time"), "x": g.get("x"), "y": g.get("y"),
                "ex": None if e is None else round(e[0], 3), "ey": None if e is None else round(e[1], 3),
                "eyaw": None if e is None else round(e[2], 3), "v": round(v, 3), "w": round(w, 3),
                "cmd_nav": [round(c, 3) for c in self.cmd_nav], "cmd_out": [round(c, 3) for c in self.cmd_out],
                "cm": self.cm_state, **({"fb": dict(self.fb)} if self.fb else {}),
                "plan_m": None if self.plan_len is None else self.plan_len[0]}

    def backup(self, rec) -> None:
        """Cancel the running goal, wait until still (<= 3 s sim), then BackUp BACKUP_M; blocks, sampling."""
        from nav2_msgs.action import BackUp
        from rclpy.action import ActionClient
        for h in self._handles:
            h.cancel_goal_async()
        self._handles = []
        t0 = self.nav.now()
        while self.nav.now() - t0 < 3.0:
            rec["samples"].append(self.sample())
            if self.nav.speed[0] < 0.05 and self.nav.speed[1] < 0.05:
                break
            time.sleep(0.1)
        if not hasattr(self, "_bu"):
            self._bu = ActionClient(self.nav.node, BackUp, f"/{self.nav.ns}/backup")
            self._bu.wait_for_server(timeout_sec=10)
        g = BackUp.Goal()
        g.target.x, g.speed = BACKUP_M, BACKUP_SPEED
        g.time_allowance.sec = 10
        res = {"status": None}
        t1 = self.nav.now()

        def on_acc(fut):
            h = fut.result()
            if h.accepted:
                h.get_result_async().add_done_callback(lambda f: res.update(status=int(f.result().status)))
            else:
                res["status"] = -1
        self._bu.send_goal_async(g).add_done_callback(on_acc)
        while res["status"] is None and self.nav.now() - t1 < 15.0:
            rec["samples"].append(self.sample())
            time.sleep(0.1)
        rec["backup"] = {"status": res["status"], "stop_wait_s": round(t1 - t0, 2), "backup_s": round(self.nav.now() - t1, 2)}

    def trial(self, mode: str, variant: str = "base") -> dict:
        from navagent.reset import converge_reset
        r = converge_reset(self.nav, self.sim, *START)
        self.fb, self.bt, self._bt_on = {}, [], True
        sofa9, sofa6 = goals(variant)
        rec = {"mode": mode, "variant": variant, "a_trigger": "near" if self.a_near else "succeeded", "goals": {"sofa9": sofa9, "sofa6": sofa6},
               "reset_wait": r["reset_wait"], "samples": [], "snapshots": {}}
        g9 = self.send(sofa9, "sofa9")
        t_start = self.nav.now()
        still_since, switched, g6, t_sw = None, False, None, None
        while True:
            s = self.sample()
            rec["samples"].append(s)
            now = self.nav.now()
            d9 = None if s["ex"] is None else math.hypot(s["ex"] - sofa9[0], s["ey"] - sofa9[1])
            if not switched:
                fire = False
                if mode == "A":
                    # A (default): Nav2 reported SUCCEEDED and the robot is still. A_NEAR (--a-near): estimated pose
                    # within A_NEAR_M of the Sofa9 goal and still, whatever Nav2 reports (the agent's arrival does
                    # not need Nav2 success either); added 2026-12-14 because under offset/padding the Sofa9 goal
                    # stayed active for 60 s next to its pose.
                    reached = (d9 is not None and d9 < A_NEAR_M) if self.a_near else g9["status"] == 4
                    if reached and s["v"] < 0.05 and s["w"] < 0.05:
                        still_since = still_since or now
                        fire = now - still_since >= 1.0
                    else:
                        still_since = None
                elif d9 is not None and d9 < TRIGGER[mode]:
                    fire = True
                if fire:
                    rec["switch"] = {"sim_t": now, "t_from_start": round(now - t_start, 2), "est": [s["ex"], s["ey"], s["eyaw"]],
                                     "true": [s["x"], s["y"]], "v": s["v"], "w": s["w"], "d_sofa9_est": round(d9, 3),
                                     "sofa9_status_at_switch": g9["status"]}
                    if self.local is not None:
                        rec["snapshots"]["local_at_switch"] = grid_blob(self.local)
                    if variant == "backup":
                        self.backup(rec)
                    g6 = self.send(sofa6, "sofa6")
                    switched, t_sw = True, now
                    t_done = None
                elif now - t_start > 60.0:
                    rec["error"] = "trigger never fired within 60 s sim"
                    break
            else:
                if g6["status"] == 4 and t_done is None:
                    t_done = now
                    rec["sofa6_succeeded_after_switch_s"] = round(now - t_sw, 2)
                if "local_after" not in rec["snapshots"] and now - t_sw >= SNAP_AFTER_S:
                    if self.local is not None:
                        rec["snapshots"]["local_after"] = grid_blob(self.local)
                    gm = self.nav._costmap_msg
                    if gm is not None and s["ex"] is not None:
                        rec["snapshots"]["global_after_crop"] = crop(gm, s["ex"], s["ey"])
                if now - t_sw >= WATCH_S or (g6["status"] in (4, 5, 6) and now - t_sw >= 2.0):
                    break
            time.sleep(0.1)
        self._bt_on = False
        for h in self._handles:            # stop whatever is still running before the next reset
            h.cancel_goal_async()
        self._handles = []
        rec["sofa9_goal"], rec["sofa6_goal"] = g9, g6
        rec["bt_events"] = list(self.bt)
        rec["summary"] = summarise(rec)
        return rec


def summarise(rec):
    if "switch" not in rec:
        return {"error": rec.get("error")}
    t_sw = rec["switch"]["sim_t"]
    after = [s for s in rec["samples"] if s["sim_t"] is not None and s["x"] is not None]
    sw = min(after, key=lambda s: abs(s["sim_t"] - t_sw)) if after else None
    post = [s for s in after if sw and s["sim_t"] >= sw["sim_t"]]
    path = sum(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(post, post[1:]))
    last = post[-1] if post else None
    rec_max = max((s.get("fb", {}).get("recoveries", 0) for s in post if s.get("fb", {}).get("goal") == "sofa6"), default=None)
    cmd_nonzero = sum(1 for s in post if abs(s["cmd_nav"][0]) > 0.02 or abs(s["cmd_nav"][1]) > 0.05)
    out_nonzero = sum(1 for s in post if abs(s["cmd_out"][0]) > 0.02 or abs(s["cmd_out"][1]) > 0.05)
    bt_nodes = sorted({e["node"] for e in rec["bt_events"] if e["sim_t"] >= t_sw})
    disp = None if not post else round(max(math.hypot(s["x"] - post[0]["x"], s["y"] - post[0]["y"]) for s in post), 2)
    return {"sofa6_status": rec["sofa6_goal"]["status"], "sofa6_error": [rec["sofa6_goal"]["error_code"], rec["sofa6_goal"]["error_msg"]],
            "true_path_after_switch_m": round(path, 2), "max_displacement_m": disp, "moved": bool(disp and disp > 0.5),
            "final_true_dist_to_sofa6_m": None if not last else round(math.hypot(last["x"] - rec.get("goals", {}).get("sofa6", SOFA6)[0],
                                                                                    last["y"] - rec.get("goals", {}).get("sofa6", SOFA6)[1]), 2),
            "succeeded_after_switch_s": rec.get("sofa6_succeeded_after_switch_s"), "backup": rec.get("backup"),
            "watch_s": None if not last else round(last["sim_t"] - post[0]["sim_t"], 1),
            "max_recoveries": rec_max, "samples_after": len(post), "cmd_nav_nonzero": cmd_nonzero, "cmd_out_nonzero": out_nonzero,
            "collision_monitor_states": sorted({str(s["cm"]) for s in post}), "bt_nodes_after_switch": bt_nodes}


def padding(value=None):
    """Get (and optionally set) the live global costmap footprint_padding via the ros2 CLI."""
    import subprocess
    node = "/carter1/global_costmap/global_costmap"
    if value is not None:
        subprocess.run(["ros2", "param", "set", node, "footprint_padding", str(value)], check=True, capture_output=True, timeout=30)
    out = subprocess.run(["ros2", "param", "get", node, "footprint_padding"], check=True, capture_output=True, text=True, timeout=30)
    return float(out.stdout.strip().split()[-1])


def main(argv):
    io_dir, out = Path(argv[0]), Path(argv[1])
    trials = 3
    if "--trials" in argv:
        trials = int(argv[argv.index("--trials") + 1])
    variants = argv[argv.index("--variants") + 1].split(",") if "--variants" in argv else ["base"]
    modes = [m for m in argv[2:] if m in ("A", "B", "C")] or ["A", "B", "C"]
    out.mkdir(parents=True, exist_ok=True)
    p = Probe(io_dir)
    p.a_near = "--a-near" in argv
    plain = [v for v in variants if v != "padding"]
    for k in range(trials):            # interleaved: modes and the non-padding variants rotate every repetition
        order = [(m, v) for v in plain for m in modes]
        for m, v in order[k % len(order):] + order[:k % len(order)]:
            rec = p.trial(m, v)
            (out / f"{v}_{m}_{k}.json").write_text(json.dumps(rec) + "\n")
            print(v, m, k, json.dumps(rec.get("switch", {}).get("d_sofa9_est")), json.dumps(rec["summary"]), flush=True)
    if "padding" in variants:          # one block, then the stock value is restored and checked
        before = padding()
        try:
            rec_set = padding(0.03)
            print("padding", before, "->", rec_set, flush=True)
            for k in range(trials):
                for m in modes[k % len(modes):] + modes[:k % len(modes)]:
                    rec = p.trial(m, "padding")
                    rec["footprint_padding"] = rec_set
                    (out / f"padding_{m}_{k}.json").write_text(json.dumps(rec) + "\n")
                    print("padding", m, k, json.dumps(rec.get("switch", {}).get("d_sofa9_est")), json.dumps(rec["summary"]), flush=True)
        finally:
            print("padding restored:", padding(before), flush=True)
    p.nav.close()


if __name__ == "__main__":
    main(sys.argv[1:])
