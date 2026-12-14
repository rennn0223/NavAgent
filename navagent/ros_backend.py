"""ROS 2 adapter for the fast layer (SPEC §23): Nav2 action client, map, pose, odometry.

The only v2 module that imports rclpy (NTB-8). Run with the host's Jazzy sourced. Carter1's TF is
published on ``/<ns>/tf`` with unprefixed frames, so the node remaps ``/tf`` and ``/tf_static``.
A background executor thread keeps callbacks running while the agent thread blocks on the LLM.
"""
from __future__ import annotations

import math
import threading
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
from nav2_msgs.action import BackUp, NavigateToPose
from lifecycle_msgs.srv import GetState
from nav2_msgs.srv import ClearEntireCostmap
from std_srvs.srv import Trigger
from nav_msgs.msg import OccupancyGrid, Odometry
from sensor_msgs.msg import LaserScan
from rclpy.action import ActionClient
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

from . import unstick
from .goals import Pose
from .occupancy import Grid, snapshot

# action_msgs/GoalStatus codes
_STATUS = {4: "succeeded", 5: "canceled", 6: "failed"}


def _yaw(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class RosNav:
    def __init__(self, ns: str = "carter1"):
        if not rclpy.ok():
            rclpy.init(args=["--ros-args", "-r", f"/tf:=/{ns}/tf", "-r", f"/tf_static:=/{ns}/tf_static"])
        self.ns = ns
        self.node = Node("navagent", parameter_overrides=[Parameter("use_sim_time", value=True)])
        self.tf = Buffer()
        self._tf_listener = TransformListener(self.tf, self.node)
        self.action = ActionClient(self.node, NavigateToPose, f"/{ns}/navigate_to_pose")
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.grid: Grid | None = None
        self.node.create_subscription(OccupancyGrid, f"/{ns}/map", self._on_map, latched)
        self._costmap_msg = None  # Nav2 global costmap (always_send_full_costmap: True), for goal approach poses
        self.node.create_subscription(OccupancyGrid, f"/{ns}/global_costmap/costmap",
                                      lambda m: setattr(self, "_costmap_msg", m), latched)
        self._local_msg = None    # log extension (2026-12-14): latest local costmap, only for STUCK snapshots
        self.node.create_subscription(OccupancyGrid, f"/{ns}/local_costmap/costmap",
                                      lambda m: setattr(self, "_local_msg", m), 1)
        self.speed = (0.0, 0.0)  # (|v| m/s, |w| rad/s) from wheel odometry
        self.node.create_subscription(Odometry, f"/{ns}/chassis/odom", self._on_odom, 10)
        self.initialpose = self.node.create_publisher(PoseWithCovarianceStamped, f"/{ns}/initialpose", 10)
        # Baseline B2 only: velocity into Nav2's smoother -> collision monitor chain (same safety layer as Nav2).
        self.cmd_vel = self.node.create_publisher(Twist, f"/{ns}/cmd_vel_nav", 10)
        self.scan = None  # (stamp_monotonic, ranges, angle_min, angle_increment, range_min, range_max)
        self.node.create_subscription(LaserScan, f"/{ns}/scan", self._on_scan, qos_profile_sensor_data)  # best effort
        self._lock = threading.Lock()
        self._done = threading.Event()
        self._state, self._handle, self._seq = "idle", None, 0
        self._goal_times: list[dict] = []
        self._goal_fb: list[dict] = []   # log extension: NavigateToPose feedback summary per goal, sending order
        # unstick (navagent/unstick.py; off by default, run_m1 --unstick): BackUp before a goal sent from inside an
        # inscribed zone. Default runs never create the client or touch these fields beyond initialising them.
        self.unstick = False
        self._backup_client = None
        self._bu_handle = None
        self._unstick_log: list[dict] = []
        self.executor = MultiThreadedExecutor(num_threads=2)
        self.executor.add_node(self.node)
        self._spin = threading.Thread(target=self.executor.spin, daemon=True)
        self._spin.start()

    # ---- subscriptions ------------------------------------------------------------------------------------
    def _on_map(self, msg: OccupancyGrid):
        info = msg.info
        self.grid = Grid(info.width, info.height, info.resolution,
                         (info.origin.position.x, info.origin.position.y), list(msg.data))

    def _on_odom(self, msg: Odometry):
        t = msg.twist.twist
        self.speed = (math.hypot(t.linear.x, t.linear.y), abs(t.angular.z))
        p = msg.pose.pose   # log extension (2026-12-14): odometry pose, logged against truth for post-hoc diagnosis
        self._odom = (p.position.x, p.position.y, _yaw(p.orientation), msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9)

    def odom(self):
        """Latest wheel-odometry pose (x, y, yaw, stamp s) in the odom frame, or None. Never used by the agent."""
        return getattr(self, "_odom", None)

    def _on_scan(self, msg: LaserScan):
        self.scan = (time.monotonic(), list(msg.ranges), msg.angle_min, msg.angle_increment,
                     msg.range_min, msg.range_max)

    def send_velocity(self, vx: float, wz: float) -> None:
        t = Twist()
        t.linear.x, t.angular.z = float(vx), float(wz)
        self.cmd_vel.publish(t)

    # ---- readiness ----------------------------------------------------------------------------------------
    def costmap(self) -> Grid | None:
        """Latest Nav2 global costmap as a Grid (OccupancyGrid cost values), or None before the first message."""
        m = self._costmap_msg
        if m is None:
            return None
        i = m.info
        return Grid(i.width, i.height, i.resolution, (i.origin.position.x, i.origin.position.y), m.data)

    def wait_ready(self, timeout_s: float = 60.0) -> None:
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout_s:
            if self.grid is not None and self.action.server_is_ready() and self._try_pose() is not None:
                return
            time.sleep(0.2)
        raise TimeoutError(f"not ready: map={self.grid is not None} action={self.action.server_is_ready()} "
                           f"tf={self._try_pose() is not None}")

    # ---- pose ---------------------------------------------------------------------------------------------
    def _try_pose(self):
        try:
            t = self.tf.lookup_transform("map", "base_link", Time())
        except TransformException:
            return None
        tr = t.transform.translation
        return tr.x, tr.y, _yaw(t.transform.rotation)

    def pose_at(self, sim_time: float):
        """Estimated map pose at a past simulation time (TF buffer, ~10 s deep), or None."""
        try:
            t = self.tf.lookup_transform("map", "base_link", Time(nanoseconds=int(sim_time * 1e9)))
        except TransformException:
            return None
        tr = t.transform.translation
        return tr.x, tr.y, _yaw(t.transform.rotation)

    def pose(self) -> tuple[float, float, float]:
        p = self._try_pose()
        if p is None:
            raise RuntimeError("no map->base_link transform")
        return p

    def set_initial_pose(self, x: float, y: float, yaw: float) -> None:
        msg = PoseWithCovarianceStamped()
        msg.header.frame_id = "map"
        msg.header.stamp = self.node.get_clock().now().to_msg()
        msg.pose.pose.position.x, msg.pose.pose.position.y = x, y
        msg.pose.pose.orientation.z, msg.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        cov = [0.0] * 36
        cov[0] = cov[7] = 0.05 ** 2
        cov[35] = math.radians(3) ** 2
        msg.pose.covariance = cov
        self.initialpose.publish(msg)

    # ---- navigation ---------------------------------------------------------------------------------------
    def navigate(self, pose: Pose) -> None:
        goal = NavigateToPose.Goal()
        goal.pose.header.frame_id = "map"
        goal.pose.pose.position.x, goal.pose.pose.position.y = pose.x, pose.y
        goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = math.sin(pose.yaw / 2), math.cos(pose.yaw / 2)
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._state = "active"
            self._done.clear()
            rec = {"t_sent": round(time.time(), 3), "t_accepted": None, "accepted": None}
            self._goal_times.append(rec)
            fb = {"goal": {"x": round(pose.x, 3), "y": round(pose.y, 3)}, "n": 0, "max_recoveries": 0,
                  "dist_first": None, "dist_min": None, "dist_last": None, "nav_time_last_s": None}
            self._goal_fb.append(fb)
        if not self.unstick:
            self._send(goal, seq, rec, fb)
            return
        self._cancel_backup()
        p0 = self._try_pose()
        ru = {"goal_index": len(self._goal_times) - 1, "steps": [], "t_goal_sent": None,
              "est_at_request": None if p0 is None else [round(v, 3) for v in p0],
              "cost_at_request": None if p0 is None else unstick.cost_at(self.costmap(), *p0[:2]),
              "footprint_lethal_at_request": unstick.footprint_lethal(self.costmap(), p0),
              "speed_at_request": [round(v, 3) for v in self.speed]}   # (|v|, |w|) odometry, round 4 item 2
        with self._lock:
            self._unstick_log.append(ru)
        self._unstick_next(goal, seq, rec, fb, ru)

    def _send(self, goal, seq: int, rec: dict, fb: dict) -> None:
        fut = self.action.send_goal_async(goal, feedback_callback=lambda f, r=fb: self._on_feedback(f, r))
        fut.add_done_callback(lambda f: self._on_accepted(f, seq, rec))

    # ---- unstick (navagent/unstick.py) ----------------------------------------------------------------------
    def _odom_pose(self):
        try:
            t = self.tf.lookup_transform("odom", "base_link", Time())
        except TransformException:
            return None
        tr = t.transform.translation
        return round(tr.x, 3), round(tr.y, 3), round(_yaw(t.transform.rotation), 4)

    def _unstick_next(self, goal, seq: int, rec: dict, fb: dict, ru: dict) -> None:
        """Run the next BackUp the policy asks for, or send the goal; called again from each BackUp result."""
        with self._lock:
            if seq != self._seq:
                ru["superseded"] = True
                return
        p = self._try_pose()
        grid = self.costmap()
        d = unstick.next_step(grid, p, ru["steps"])
        if d is None:
            ru["t_goal_sent"] = round(time.time(), 3)
            self._send(goal, seq, rec, fb)
            return
        if not ru["steps"]:
            # the previous NavigateToPose (superseded by this request) would keep driving during the BackUp:
            # cancel it first (probe SC_a_2, 2026-12-14: BackUp aborted 714 after 0.04 m while it still ran)
            with self._lock:
                old = self._handle
                self._handle = None
            if old is not None:
                old.cancel_goal_async()
                ru["cancelled_previous_goal"] = True
        if self._backup_client is None:
            self._backup_client = ActionClient(self.node, BackUp, f"/{self.ns}/backup")
        lm = self._local_msg
        step = {"distance_m": d, "sim_t": round(self.now(), 3), "est": None if p is None else [round(v, 3) for v in p],
                "cost_at_est": unstick.cost_at(grid, *p[:2]) if p is not None else None,
                "footprint_lethal": unstick.footprint_lethal(grid, p), "odom": self._odom_pose(),
                "local_costmap": None if lm is None else snapshot(
                    Grid(lm.info.width, lm.info.height, lm.info.resolution,
                         (lm.info.origin.position.x, lm.info.origin.position.y), lm.data),
                    lm.header.stamp.sec + lm.header.stamp.nanosec * 1e-9, None, None),
                "status": None, "completed": False, "error_code": None, "error_msg": None, "distance_traveled_m": 0.0,
                "elapsed_sim_s": None}
        with self._lock:
            ru["steps"].append(step)
        g = BackUp.Goal()
        g.target.x, g.speed = float(d), float(unstick.SPEED)
        g.time_allowance.sec = int(unstick.TIME_ALLOWANCE_S)
        if not self._backup_client.wait_for_server(timeout_sec=2.0):
            step["status"], step["error_msg"] = "no_server", "backup action server not available"
            self._unstick_next(goal, seq, rec, fb, ru)
            return

        def on_fb(m):
            step["distance_traveled_m"] = round(float(m.feedback.distance_traveled), 3)

        def on_result(f):
            r = f.result()
            step["status"] = _STATUS.get(r.status, str(r.status))
            step["completed"] = r.status == 4
            step["error_code"] = int(getattr(r.result, "error_code", 0))
            step["error_msg"] = str(getattr(r.result, "error_msg", ""))[:200]
            step["elapsed_sim_s"] = round(self.now() - step["sim_t"], 2)
            with self._lock:
                self._bu_handle = None
            self._unstick_next(goal, seq, rec, fb, ru)

        def on_accepted(f):
            h = f.result()
            if not h.accepted:
                step["status"] = "rejected"
                self._unstick_next(goal, seq, rec, fb, ru)
                return
            with self._lock:
                self._bu_handle = h
            h.get_result_async().add_done_callback(on_result)
        self._backup_client.send_goal_async(g, feedback_callback=on_fb).add_done_callback(on_accepted)

    def _cancel_backup(self) -> None:
        with self._lock:
            h, self._bu_handle = self._bu_handle, None
        if h is not None:
            h.cancel_goal_async()

    def unstick_log(self) -> list[dict]:
        """Per goal sent with unstick on: the BackUps run in front of it (empty steps = goal sent at once)."""
        with self._lock:
            return [unstick.summarize(r) for r in self._unstick_log]

    def _on_feedback(self, msg, rec: dict) -> None:
        f = msg.feedback
        d = round(float(f.distance_remaining), 3)
        with self._lock:
            rec["n"] += 1
            rec["max_recoveries"] = max(rec["max_recoveries"], int(f.number_of_recoveries))
            rec["dist_first"] = d if rec["dist_first"] is None else rec["dist_first"]
            rec["dist_min"] = d if rec["dist_min"] is None else min(rec["dist_min"], d)
            rec["dist_last"] = d
            rec["nav_time_last_s"] = round(f.navigation_time.sec + f.navigation_time.nanosec * 1e-9, 2)

    def goal_feedback(self) -> list[dict]:
        """Log extension: per goal (sending order) the NavigateToPose feedback count, the largest
        number_of_recoveries, distance_remaining first / min / last, and the last navigation_time."""
        with self._lock:
            return [{**r, "goal": dict(r["goal"])} for r in self._goal_fb]

    def costmap_snapshot(self, half_m: float = 3.0) -> dict:
        """Log extension: the local costmap and a +-half_m square of the global costmap around the estimated pose."""
        out = {}
        for name, m in (("local", self._local_msg), ("global_crop", self._costmap_msg)):
            if m is None:
                out[name] = None
                continue
            i = m.info
            g = Grid(i.width, i.height, i.resolution, (i.origin.position.x, i.origin.position.y), m.data)
            stamp = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9
            p = self._try_pose() if name == "global_crop" else None
            out[name] = snapshot(g, stamp, None if p is None else p[:2], None if p is None else half_m)
        return out

    def goal_times(self) -> list[dict]:
        """Wall time each goal was sent and accepted by Nav2 (B-2 latency trace), in sending order."""
        with self._lock:
            return [dict(r) for r in self._goal_times]

    def _on_accepted(self, fut, seq: int, rec: dict | None = None):
        handle = fut.result()
        if rec is not None:
            with self._lock:
                rec["t_accepted"], rec["accepted"] = round(time.time(), 3), bool(handle.accepted)
        with self._lock:
            if seq != self._seq:
                return  # superseded by a newer goal (Nav2 preempts the old one)
            if not handle.accepted:
                self._state = "failed"
                self._done.set()
                return
            self._handle = handle
        handle.get_result_async().add_done_callback(lambda f: self._on_result(f, seq))

    def _on_result(self, fut, seq: int):
        with self._lock:
            if seq != self._seq:
                return
            res = fut.result()
            self._state = _STATUS.get(res.status, "failed")
            if self._state == "failed":   # Nav2 >= Jazzy reports why; kept for STUCK logs
                r = res.result
                self._last_error = {"code": int(getattr(r, "error_code", 0)), "msg": str(getattr(r, "error_msg", ""))}
            self._done.set()

    def nav_state(self) -> str:
        with self._lock:
            return self._state

    def last_error(self) -> dict | None:
        """Error code and message of the last failed Nav2 goal."""
        return getattr(self, "_last_error", None)

    def now(self) -> float:
        """Simulated time (s), from the node's sim clock."""
        return self.node.get_clock().now().nanoseconds / 1e9

    def wait_result(self, timeout_s: float) -> str:
        self._done.wait(timeout_s)
        return self.nav_state()

    def cancel(self) -> None:
        with self._lock:
            handle, active = self._handle, self._state == "active"
            self._seq += 1
            self._state = "canceled" if active else self._state
            self._done.set()
        if handle is not None and active:
            handle.cancel_goal_async()
        if self.unstick:
            self._cancel_backup()

    # ---- converge reset (navagent/reset.py; only with run_m1 --reset-mode converge) ------------------------------
    def enable_amcl_pose(self) -> None:
        """Subscribe to AMCL's pose estimate. Not called in the fixed reset, so default runs are unchanged."""
        self._amcl = None
        q = QoSProfile(depth=1, durability=DurabilityPolicy.VOLATILE, reliability=ReliabilityPolicy.RELIABLE)
        self.node.create_subscription(PoseWithCovarianceStamped, f"/{self.ns}/amcl_pose", self._on_amcl, q)

    def _on_amcl(self, m: PoseWithCovarianceStamped) -> None:
        p, c = m.pose.pose, m.pose.covariance
        self._amcl = (p.position.x, p.position.y, _yaw(p.orientation), math.sqrt(max(c[0], c[7], 0.0)),
                      m.header.stamp.sec + m.header.stamp.nanosec * 1e-9)

    def amcl_pose(self):
        """(x, y, yaw, position std m, stamp s) of the latest AMCL pose, or None."""
        return getattr(self, "_amcl", None)

    def sim_now(self) -> float:
        return self.node.get_clock().now().nanoseconds * 1e-9

    def global_costmap_stamp(self):
        m = self._costmap_msg
        return None if m is None else m.header.stamp.sec + m.header.stamp.nanosec * 1e-9

    def clear_costmaps(self, timeout_s: float = 5.0) -> bool:
        ok = True
        for name in ("global_costmap/clear_entirely_global_costmap", "local_costmap/clear_entirely_local_costmap"):
            cli = self.node.create_client(ClearEntireCostmap, f"/{self.ns}/{name}")
            if not cli.wait_for_service(timeout_sec=timeout_s):
                ok = False
                continue
            fut = cli.call_async(ClearEntireCostmap.Request())
            t0 = time.monotonic()
            while not fut.done() and time.monotonic() - t0 < timeout_s:
                time.sleep(0.05)
            ok = ok and fut.done()
            self.node.destroy_client(cli)
        return ok

    # ---- health check (navagent/health.py) -------------------------------------------------------------
    def _call(self, srv_type, name: str, req, timeout_s: float, discover_s: float = 10.0, tries: int = 2):
        """One service call: up to discover_s to find the service (a new client needs discovery), then timeout_s
        for the answer; one retry. Returns (response or None, seconds spent)."""
        t_start = time.monotonic()
        cli = self.node.create_client(srv_type, f"/{self.ns}/{name}")
        try:
            if not cli.wait_for_service(timeout_sec=discover_s):
                return None, round(time.monotonic() - t_start, 3)
            for _ in range(tries):
                fut = cli.call_async(req)
                t0 = time.monotonic()
                while not fut.done() and time.monotonic() - t0 < timeout_s:
                    time.sleep(0.02)
                if fut.done():
                    return fut.result(), round(time.monotonic() - t_start, 3)
            return None, round(time.monotonic() - t_start, 3)
        finally:
            self.node.destroy_client(cli)

    def health_probe(self, accept_timeout_s: float = 5.0, cancel_timeout_s: float = 5.0, srv_timeout_s: float = 3.0) -> dict:
        """Raw answers for health.evaluate(): lifecycle managers, node states, a test goal accepted and canceled.

        The test goal is the current estimated pose; it goes through its own action call, outside the agent's
        goal bookkeeping (no _seq / _state change)."""
        from .health import MANAGERS, NODES
        managers, nodes, call_s = {}, {}, {}
        for m in MANAGERS:
            r, call_s[m] = self._call(Trigger, f"{m}/is_active", Trigger.Request(), srv_timeout_s)
            managers[m] = None if r is None else bool(r.success)
        for n in NODES:
            r, call_s[n] = self._call(GetState, f"{n}/get_state", GetState.Request(), srv_timeout_s)
            nodes[n] = None if r is None else r.current_state.label
        goal = {"accepted": None, "accept_s": None, "ended": None, "end_s": None}
        p = self._try_pose()
        if p is not None and self.action.wait_for_server(timeout_sec=accept_timeout_s):
            g = NavigateToPose.Goal()
            g.pose.header.frame_id = "map"
            g.pose.pose.position.x, g.pose.pose.position.y = p[0], p[1]
            g.pose.pose.orientation.z, g.pose.pose.orientation.w = math.sin(p[2] / 2), math.cos(p[2] / 2)
            t0 = time.monotonic()
            fut = self.action.send_goal_async(g)
            while not fut.done() and time.monotonic() - t0 < accept_timeout_s:
                time.sleep(0.02)
            if fut.done():
                h = fut.result()
                goal["accepted"], goal["accept_s"] = bool(h.accepted), round(time.monotonic() - t0, 3)
                if h.accepted:
                    t1 = time.monotonic()
                    res = h.get_result_async()
                    cf = h.cancel_goal_async()
                    # acknowledged = cancel response received or the goal already ended (it may succeed at once)
                    while not (cf.done() or res.done()) and time.monotonic() - t1 < cancel_timeout_s:
                        time.sleep(0.02)
                    if cf.done() or res.done():
                        goal["ended"], goal["end_s"] = True, round(time.monotonic() - t1, 3)
                    else:
                        goal["ended"] = False
            else:
                goal["accepted"] = False
        return {"managers": managers, "nodes": nodes, "goal": goal, "service_s": call_s}

    def reset_state(self) -> None:
        with self._lock:
            self._seq += 1
            self._state, self._handle = "idle", None
            self._done.clear()

    def close(self) -> None:
        self.executor.shutdown()
        self.node.destroy_node()
        rclpy.shutdown()
