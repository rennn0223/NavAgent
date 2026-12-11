"""Headless Isaac Sim wrapper: one Nova Carter, one forward RGB camera, ground-truth pose.

Must be imported AFTER ``SimulationApp`` has been created (see run_episodes.py).

Pruning keeps memory and render cost low: the other robots, every OmniGraph
(ROS bridges, ROS differential drive) and all stock robot sensors are
deactivated; a single small pinhole camera is mounted on the chassis instead.

Motion primitives are executed closed-loop on the simulator's ground-truth
pose (a perfect wheel-odometry stand-in). The *policy* never sees that pose;
it is used only to execute a commanded step exactly and for scoring.
"""
from __future__ import annotations

import math
import time

import numpy as np
import omni.usd
from isaacsim.core.experimental.utils import app as app_utils
from isaacsim.core.simulation_manager import SimulationManager
from isaacsim.robot.experimental.wheeled_robots.controllers import DifferentialController
from isaacsim.robot.experimental.wheeled_robots.robots import WheeledRobot
from isaacsim.sensors.experimental.rtx import CameraSensor
from pxr import Gf, Usd, UsdGeom, UsdLux

ROBOT = "/World/Nova_Carter_ROS_1"
OTHER_ROBOTS = ("/World/Nova_Carter_ROS_2", "/World/Nova_Carter_ROS_3")
CAMERA = ROBOT + "/chassis_link/vision_nav_cam"
WHEELS = ["joint_wheel_left", "joint_wheel_right"]
# Nova Carter drive geometry (overridden from the stage's differential_controller node when present).
WHEEL_RADIUS, WHEEL_BASE = 0.14, 0.413


def yaw_of(q_wxyz) -> float:
    w, x, y, z = (float(v) for v in q_wxyz)
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def wrap(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


class SimEnv:
    def __init__(self, app, scene: str, resolution=(240, 320), hfov_deg: float = 90.0, cam_xyz=(0.30, 0.0, 0.55),
                 dome_intensity: float = 1000.0, label_fn=None):
        self.app = app
        self.hfov_deg = hfov_deg
        self.dome_intensity = dome_intensity
        self.oracle = label_fn is not None
        ctx = omni.usd.get_context()
        if not ctx.open_stage(scene):
            raise RuntimeError(f"cannot open {scene}")
        self._wait_loaded()
        self.stage = ctx.get_stage()
        self._read_drive_geometry()
        self._prune()
        self._add_camera(resolution, hfov_deg, cam_xyz)
        self.labeled = self._label(label_fn) if label_fn else 0
        if dome_intensity > 0:  # the stock office lighting is too dark for the detector; recorded in the manifest
            UsdLux.DomeLight.Define(self.stage, "/World/vision_nav_dome").CreateIntensityAttr(dome_intensity)
        SimulationManager.setup_simulation(dt=1.0 / 60.0, device="cpu")
        self.robot = WheeledRobot(ROBOT, wheel_dof_names=WHEELS)
        self.ctrl = DifferentialController(wheel_radius=self.wheel_radius, wheel_base=self.wheel_base)
        annotators = ["rgb", "bounding_box_2d_tight"] if self.oracle else ["rgb"]
        self.sensor = CameraSensor(CAMERA, resolution=resolution, annotators=annotators)
        app_utils.play()
        for _ in range(10):
            self.app.update()

    # ---- setup -------------------------------------------------------------------------------------------
    def _wait_loaded(self, timeout_s: float = 900):
        ctx, t0 = omni.usd.get_context(), time.time()
        while time.time() - t0 < timeout_s:
            self.app.update()
            if not ctx.get_stage_loading_status()[2]:
                return
        raise TimeoutError("stage did not finish loading")

    def _read_drive_geometry(self):
        self.wheel_radius, self.wheel_base = WHEEL_RADIUS, WHEEL_BASE
        node = self.stage.GetPrimAtPath(ROBOT + "/differential_drive/differential_controller_01")
        if node.IsValid():
            r, b = node.GetAttribute("inputs:wheelRadius"), node.GetAttribute("inputs:wheelDistance")
            if r and r.Get():
                self.wheel_radius = float(r.Get())
            if b and b.Get():
                self.wheel_base = float(b.Get())

    def _prune(self):
        for path in OTHER_ROBOTS:
            p = self.stage.GetPrimAtPath(path)
            if p.IsValid():
                p.SetActive(False)
        graphs = [p.GetPath() for p in self.stage.Traverse() if p.GetTypeName() == "OmniGraph"]
        for path in graphs:
            self.stage.GetPrimAtPath(path).SetActive(False)
        sensors = self.stage.GetPrimAtPath(ROBOT + "/chassis_link/sensors")
        if sensors.IsValid():
            sensors.SetActive(False)
        self.pruned = {"robots": len(OTHER_ROBOTS), "omnigraphs": len(graphs), "stock_sensors": sensors.IsValid()}

    def _add_camera(self, resolution, hfov_deg, xyz):
        cam = UsdGeom.Camera.Define(self.stage, CAMERA)
        h_ap = 20.955  # mm, USD default horizontal aperture
        cam.CreateHorizontalApertureAttr(h_ap)
        cam.CreateVerticalApertureAttr(h_ap * resolution[0] / resolution[1])
        cam.CreateFocalLengthAttr(h_ap / (2 * math.tan(math.radians(hfov_deg) / 2)))
        cam.CreateClippingRangeAttr(Gf.Vec2f(0.05, 100.0))
        # USD cameras look down -Z with +Y up; robot frame is +X forward, +Z up.
        m = Gf.Matrix4d((0, -1, 0, 0), (0, 0, 1, 0), (-1, 0, 0, 0), (xyz[0], xyz[1], xyz[2], 1))
        xf = UsdGeom.Xformable(cam.GetPrim())
        xf.ClearXformOpOrder()
        xf.AddTransformOp().Set(m)

    def _label(self, label_fn) -> int:
        """Apply class labels (USD semantics) to environment prims whose name label_fn recognises."""
        from isaacsim.core.experimental.utils.semantics import add_labels
        n = 0
        for prim in self.stage.Traverse():
            if not str(prim.GetPath()).startswith("/World/office/"):
                continue
            label = label_fn(prim.GetName())
            if label and not (prim.GetParent() and label_fn(prim.GetParent().GetName()) == label):
                add_labels(prim, labels=label, taxonomy="class")
                n += 1
        return n

    # ---- observation / state -----------------------------------------------------------------------------
    def observe(self, settle_frames: int = 3):
        """Returns (rgb HxWx3 uint8, oracle boxes or None, oracle info or None)."""
        for _ in range(settle_frames):
            self.app.update()
        data, _ = self.sensor.get_data("rgb")
        rgb = np.ascontiguousarray(data.numpy()[..., :3])
        if not self.oracle:
            return rgb, None, None
        boxes, info = self.sensor.get_data("bounding_box_2d_tight")
        return rgb, boxes, info

    def pose(self) -> tuple[float, float, float]:
        pos, quat = self.robot.get_world_poses()
        p, q = pos.numpy()[0], quat.numpy()[0]
        return float(p[0]), float(p[1]), yaw_of(q)

    def reset(self, x: float, y: float, yaw_deg: float):
        half = math.radians(yaw_deg) / 2
        self.robot.apply_wheel_actions(np.zeros(2))
        self.robot.set_world_poses(positions=[[x, y, 0.0]], orientations=[[math.cos(half), 0, 0, math.sin(half)]])
        self.robot.set_velocities(linear_velocities=[[0, 0, 0]], angular_velocities=[[0, 0, 0]])
        for _ in range(30):
            self.app.update()

    # ---- motion primitives (closed loop on ground truth) -------------------------------------------------
    def _drive(self, v: float, w: float):
        self.robot.apply_wheel_actions(self.ctrl.forward(command=[v, w]))
        self.app.update()

    def forward(self, dist: float, speed: float = 0.5, timeout_s: float = 6.0) -> dict:
        x0, y0, _ = self.pose()
        steps = int(timeout_s * 60)
        for _ in range(steps):
            x, y, _ = self.pose()
            done = math.hypot(x - x0, y - y0)
            if done >= dist:
                break
            self._drive(min(speed, max(0.1, (dist - done) * 2)), 0.0)
        for _ in range(20):  # let the chassis settle before measuring
            self._drive(0.0, 0.0)
        x, y, _ = self.pose()
        moved = math.hypot(x - x0, y - y0)
        return {"commanded_m": dist, "moved_m": round(moved, 3), "blocked": moved < 0.5 * dist}

    def turn(self, angle_deg: float, rate: float = 0.8, timeout_s: float = 6.0) -> dict:
        _, _, a0 = self.pose()
        target = math.radians(angle_deg)
        for _ in range(int(timeout_s * 60)):
            _, _, a = self.pose()
            rem = target - wrap(a - a0)
            if abs(rem) < math.radians(0.5):
                break
            # slow down near the target so wheel momentum does not leave a systematic under/overshoot
            self._drive(0.0, math.copysign(min(rate, max(0.05, abs(rem) * 1.5)), rem))
        for _ in range(20):  # let the chassis settle before measuring
            self._drive(0.0, 0.0)
        _, _, a = self.pose()
        return {"commanded_deg": angle_deg, "turned_deg": round(math.degrees(wrap(a - a0)), 1)}

    # ---- scoring helpers ---------------------------------------------------------------------------------
    def xy_aabb(self, prim_path: str) -> tuple[float, float, float, float]:
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        r = cache.ComputeWorldBound(self.stage.GetPrimAtPath(prim_path)).ComputeAlignedRange()
        mn, mx = r.GetMin(), r.GetMax()
        return mn[0], mn[1], mx[0], mx[1]

    @staticmethod
    def dist_to_box(x: float, y: float, box) -> float:
        dx = max(box[0] - x, 0.0, x - box[2])
        dy = max(box[1] - y, 0.0, y - box[3])
        return math.hypot(dx, dy)

    def close(self):
        app_utils.stop()
