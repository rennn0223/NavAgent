"""Velocity-sequence baseline (SPEC §25 baseline B2), after Unitree RobotSkills g1d-r1d-navigation
(github.com/unitreerobotics/unitree_robotskills, Apache-2.0): a VLM sees camera frames and submits a few
seconds of velocity segments; the robot keeps executing while the model thinks; a lidar reflex clamps
forward speed every control tick. This deliberately breaks NTB-1 (the LLM outputs velocities): it is a
comparison condition, simulation only.

Stdlib only. The pure parts live here so they are unit-tested; the runner wires them to ROS.
"""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass

# Caps (Nova Carter; Unitree's R1D values are 1.0 m/s and 0.4 rad/s).
MAX_VX = 0.6           # m/s forward
MAX_VX_BACK = 0.2      # m/s backward (no rear reflex coverage)
MAX_VYAW = 0.5         # rad/s
MAX_SEG_S = 10.0       # s per segment
MAX_PLAN_S = 20.0      # s per submission
MAX_BLIND_M = 5.0      # m travelled without a new observation (Unitree navi.sequence.max_blind_m)
# Reflex layer (Unitree G1D: linear slow-down between stop_m and slow_m).
STOP_M = 0.45
SLOW_M = 1.2
# Carter footprint in base_link: front edge x = 0.14, half width 0.25 (nav2_carter1.yaml).
FRONT_X = 0.14
HALF_WIDTH = 0.25
CORRIDOR_PAD = 0.05


class SeqError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Segment:
    vx: float
    vyaw: float
    duration: float


def guard_segments(raw) -> list[Segment]:
    """Validate a model-supplied plan; raises SeqError. Zero segments are kept (they are pauses)."""
    if not isinstance(raw, list) or not raw:
        raise SeqError("EMPTY_PLAN")
    if len(raw) > 10:
        raise SeqError("TOO_MANY_SEGMENTS")
    segs, total, dist = [], 0.0, 0.0
    for s in raw:
        if not isinstance(s, dict):
            raise SeqError("BAD_SEGMENT")
        try:
            vx, vyaw, dur = float(s.get("vx", 0.0)), float(s.get("vyaw", 0.0)), float(s["duration"])
        except (KeyError, TypeError, ValueError):
            raise SeqError("BAD_SEGMENT") from None
        if not all(math.isfinite(v) for v in (vx, vyaw, dur)):
            raise SeqError("NOT_FINITE")
        if not 0.0 < dur <= MAX_SEG_S:
            raise SeqError("BAD_DURATION")
        if vx > MAX_VX or vx < -MAX_VX_BACK:
            raise SeqError("VX_LIMIT")
        if abs(vyaw) > MAX_VYAW:
            raise SeqError("VYAW_LIMIT")
        total += dur
        dist += abs(vx) * dur
        segs.append(Segment(vx, vyaw, dur))
    if total > MAX_PLAN_S:
        raise SeqError("PLAN_TOO_LONG")
    if dist > MAX_BLIND_M:
        raise SeqError("BLIND_DISTANCE")
    return segs


class Plan:
    def __init__(self, segments: list[Segment], t0: float):
        self.segments, self.t0 = segments, t0
        self.total = sum(s.duration for s in segments)

    def command_at(self, t: float):
        """(vx, vyaw) at time t, or None when the plan has finished."""
        e = t - self.t0
        if e < 0:
            return 0.0, 0.0
        for s in self.segments:
            if e < s.duration:
                return s.vx, s.vyaw
            e -= s.duration
        return None

    def remaining(self, t: float) -> float:
        return max(0.0, self.total - (t - self.t0))


def reflex_clamp(vx: float, clearance: float | None, stop_m: float = STOP_M, slow_m: float = SLOW_M) -> float:
    """Clamp forward speed by the free distance ahead. Unknown clearance blocks forward motion
    (Unitree R1D lidar_require). Backward and turning are not limited (no rear coverage, like theirs)."""
    if vx <= 0.0:
        return vx
    if clearance is None or clearance <= stop_m:
        return 0.0
    if clearance >= slow_m:
        return vx
    return vx * (clearance - stop_m) / (slow_m - stop_m)


def front_clearance(ranges, angle_min: float, angle_inc: float, lidar_x: float,
                    front_x: float = FRONT_X, half_width: float = HALF_WIDTH + CORRIDOR_PAD,
                    range_min: float = 0.05, range_max: float = 100.0) -> float | None:
    """Free distance from the robot's front edge along a body-wide corridor, from a planar scan whose
    frame is aligned with base_link and offset by ``lidar_x``. None if the scan has no valid points."""
    best, valid = None, False
    for i, r in enumerate(ranges):
        if not (range_min < r < range_max) or not math.isfinite(r):
            continue
        valid = True
        a = angle_min + i * angle_inc
        x, y = lidar_x + r * math.cos(a), r * math.sin(a)
        if x > front_x and abs(y) <= half_width:
            d = x - front_x
            best = d if best is None or d < best else best
    if best is None:
        return 50.0 if valid else None
    return best


class Executor(threading.Thread):
    """Runs the current plan at ``hz``: command -> reflex clamp -> send. A new plan replaces the old one
    (Unitree's 'replace' merge mode). Stops (zero) when the plan ends."""

    def __init__(self, send, clearance, hz: float = 20.0, clock=time.monotonic):
        super().__init__(daemon=True)
        self.send, self.clearance, self.dt, self.clock = send, clearance, 1.0 / hz, clock
        self._plan: Plan | None = None
        self._lock = threading.Lock()
        self.stop_flag = threading.Event()
        self.blocked_ticks = 0
        self.last_cmd = (0.0, 0.0)

    def submit(self, segments: list[Segment]) -> str:
        with self._lock:
            mode = "replace" if self._plan and self._plan.command_at(self.clock()) is not None else "fresh"
            self._plan = Plan(segments, self.clock())
        return mode

    def clear(self):
        with self._lock:
            self._plan = None

    def remaining(self) -> float:
        with self._lock:
            return self._plan.remaining(self.clock()) if self._plan else 0.0

    def tick(self):
        with self._lock:
            cmd = self._plan.command_at(self.clock()) if self._plan else None
            if cmd is None:
                self._plan = None
        vx, vyaw = cmd if cmd else (0.0, 0.0)
        clamped = reflex_clamp(vx, self.clearance())
        if clamped < vx:
            self.blocked_ticks += 1
        self.last_cmd = (clamped, vyaw)
        self.send(clamped, vyaw)

    def run(self):
        while not self.stop_flag.is_set():
            self.tick()
            time.sleep(self.dt)
        self.send(0.0, 0.0)
