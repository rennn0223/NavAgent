"""Mock navigation backend and a small built-in scene for the chat front end (no ROS, no simulator). Stdlib.

Not an experiment condition: nothing here is used by run_m1.py or by any thesis result. ``MockNav`` drives in a
straight line at a fixed speed in wall-clock time and always arrives; it ignores obstacles. The demo scene is a
made-up 16 m x 10 m room, not the Office scene of the experiments.
"""
from __future__ import annotations

import math
import threading
import time

from .goals import GoalValidator, Pose
from .memory import MemoryObject, SemanticMemory
from .occupancy import FREE, OCCUPIED, Grid

DEMO_SIZE = (16.0, 10.0)
DEMO_RES = 0.1
DEMO_START = (2.0, 2.0, 0.0)
# id, label, box (xmin, ymin, xmax, ymax) in metres. Layout:
#   south-west: entrance door; north-west: lobby (sofa, coffee table, two plants);
#   middle: meeting room table with four chairs; east: reception desk, water cooler, cabinet, shelf, desk.
DEMO_OBJECTS = [
    ("door_entrance", "door", (0.0, 4.0, 0.15, 5.2)),
    ("sofa_lobby", "sofa", (1.0, 8.6, 3.2, 9.5)),
    ("table_coffee", "table", (1.6, 7.0, 2.6, 7.6)),
    ("plant_by_sofa", "plant", (3.6, 8.9, 4.0, 9.3)),
    ("plant_corridor", "plant", (5.0, 1.0, 5.4, 1.4)),
    ("table_meeting", "table", (7.0, 4.5, 9.0, 5.7)),
    ("chair_meeting_1", "chair", (7.2, 3.8, 7.7, 4.2)),
    ("chair_meeting_2", "chair", (8.3, 3.8, 8.8, 4.2)),
    ("chair_meeting_3", "chair", (7.2, 6.0, 7.7, 6.4)),
    ("chair_meeting_4", "chair", (8.3, 6.0, 8.8, 6.4)),
    ("reception_main", "reception desk", (12.0, 1.0, 14.0, 1.8)),
    ("water_cooler_1", "water cooler", (15.4, 4.0, 15.8, 4.4)),
    ("cabinet_files", "cabinet", (15.3, 6.0, 15.8, 7.2)),
    ("shelf_books", "shelf", (12.0, 9.4, 14.0, 9.8)),
    ("desk_office", "desk", (11.5, 6.5, 13.0, 7.3)),
]


def demo_memory() -> SemanticMemory:
    """The demo scene as a semantic memory (source "demo": never simulator truth)."""
    return SemanticMemory([MemoryObject(i, lab, box, "demo") for i, lab, box in DEMO_OBJECTS], "demo")


def demo_grid() -> Grid:
    """Occupancy grid of the demo room: walls on the border, every object box occupied."""
    w, h = round(DEMO_SIZE[0] / DEMO_RES), round(DEMO_SIZE[1] / DEMO_RES)
    data = [FREE] * (w * h)
    for r in range(h):
        for c in range(w):
            if r in (0, h - 1) or c in (0, w - 1):
                data[r * w + c] = OCCUPIED
    for _, _, (x0, y0, x1, y1) in DEMO_OBJECTS:
        for r in range(max(0, math.floor(y0 / DEMO_RES)), min(h, math.ceil(y1 / DEMO_RES))):
            for c in range(max(0, math.floor(x0 / DEMO_RES)), min(w, math.ceil(x1 / DEMO_RES))):
                data[r * w + c] = OCCUPIED
    return Grid(w, h, DEMO_RES, (0.0, 0.0), data)


def demo_validator() -> GoalValidator:
    """Approach poses on the static demo grid (no costmap: straight-line order, as GoalValidator documents)."""
    return GoalValidator(demo_grid())


class MockNav:
    """NavBackend stand-in: one goal at a time, straight line at ``speed`` m/s of wall time, then "succeeded".
    ``cancel`` stops where the robot is. ``fail_after_s``: a goal that has driven that long fails instead (tests)."""

    def __init__(self, start=DEMO_START, speed: float = 1.0, fail_after_s: float | None = None):
        if speed <= 0:
            raise ValueError("speed must be positive")
        self.speed, self.fail_after_s = speed, fail_after_s
        self._lock = threading.Lock()
        self._x, self._y, self._yaw = start
        self._goal: Pose | None = None
        self._from = (self._x, self._y)
        self._t0 = 0.0
        self._state = "idle"
        self.goals: list[Pose] = []

    def now(self) -> float:
        return time.monotonic()

    def _update(self) -> None:
        if self._state != "active" or self._goal is None:
            return
        g, (fx, fy) = self._goal, self._from
        total = math.hypot(g.x - fx, g.y - fy)
        moved = (time.monotonic() - self._t0) * self.speed
        if self.fail_after_s is not None and time.monotonic() - self._t0 >= self.fail_after_s:
            k = min(1.0, moved / total) if total > 0 else 1.0
            self._x, self._y = fx + k * (g.x - fx), fy + k * (g.y - fy)
            self._state = "failed"
            return
        if moved >= total:
            self._x, self._y, self._yaw = g.x, g.y, g.yaw
            self._state = "succeeded"
            return
        k = moved / total
        self._x, self._y = fx + k * (g.x - fx), fy + k * (g.y - fy)
        self._yaw = math.atan2(g.y - fy, g.x - fx)

    def navigate(self, pose: Pose) -> None:
        with self._lock:
            self._update()
            self._goal, self._from, self._t0, self._state = pose, (self._x, self._y), time.monotonic(), "active"
            self.goals.append(pose)

    def nav_state(self) -> str:
        with self._lock:
            self._update()
            return self._state

    def wait_result(self, timeout_s: float) -> str:
        end = time.monotonic() + max(0.0, timeout_s)
        while True:
            state = self.nav_state()
            left = end - time.monotonic()
            if state != "active" or left <= 0:
                return state
            time.sleep(min(0.05, left))

    def pose(self) -> tuple[float, float, float]:
        with self._lock:
            self._update()
            return self._x, self._y, self._yaw

    def cancel(self) -> None:
        with self._lock:
            self._update()
            if self._state == "active":
                self._state = "canceled"

    def last_error(self) -> dict | None:
        return None
