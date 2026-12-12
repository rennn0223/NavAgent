"""STUCK detection (environment v1.1, user decision 2026-12-12). Stdlib only.

An episode ends as STUCK when either
  1. navigation has been active for WINDOW_S of simulated time and the robot stayed within MIN_MOVE_M of where
     it is now for that whole window (time inside the agent's ``wait`` counts; time without an active goal
     does not), or
  2. MAX_FAILED goals in a row failed and the robot has not moved MIN_MOVE_M since the first of them.
Once a robot is pinned, every later drive fails; this keeps those failures from being counted separately.
"""
from __future__ import annotations

import math

WINDOW_S = 30.0
MIN_MOVE_M = 0.15
MAX_FAILED = 3


class StuckDetector:
    def __init__(self, window_s: float = WINDOW_S, min_move_m: float = MIN_MOVE_M, max_failed: int = MAX_FAILED):
        self.window_s, self.min_move_m, self.max_failed = window_s, min_move_m, max_failed
        self._samples: list[tuple[float, float, float]] = []   # (t, x, y) while navigation is active
        self._fail_anchor: tuple[float, float] | None = None
        self._fails = 0
        self.reason: str | None = None

    def params(self) -> dict:
        return {"window_s": self.window_s, "min_move_m": self.min_move_m, "max_failed": self.max_failed}

    def update(self, t: float, x: float, y: float, nav_active: bool) -> str | None:
        """Feed one sample; returns "NO_PROGRESS" once rule 1 fires."""
        if not nav_active:
            self._samples.clear()
            return None
        self._samples.append((t, x, y))
        while len(self._samples) > 2 and self._samples[1][0] <= t - self.window_s:
            self._samples.pop(0)   # keep exactly one sample at or before the window start
        t0 = self._samples[0][0]
        if t - t0 >= self.window_s and all(math.hypot(sx - x, sy - y) < self.min_move_m for _, sx, sy in self._samples):
            self.reason = "NO_PROGRESS"
        return self.reason if self.reason == "NO_PROGRESS" else None

    def goal_ended(self, result: str, x: float, y: float) -> str | None:
        """Feed the outcome of one navigation goal; returns "GOALS_FAILED" once rule 2 fires."""
        if result != "failed":
            self._fails, self._fail_anchor = 0, None
            return None
        if self._fail_anchor is None or math.hypot(x - self._fail_anchor[0], y - self._fail_anchor[1]) >= self.min_move_m:
            self._fails, self._fail_anchor = 0, (x, y)
        self._fails += 1
        if self._fails >= self.max_failed:
            self.reason = "GOALS_FAILED"
        return self.reason if self.reason == "GOALS_FAILED" else None


# ---- arrival by proximity (condition v1.2, user decision 2026-12-13) ------------------------------------------
PROX_M = 0.6        # m: estimated pose to the target's memory box
STILL_S = 5.0       # s of simulated time with a goal active ...
STILL_M = 0.05      # ... and every sample within this distance of the current one


class ProximityArrival:
    """A goal still active while the robot has stood still for STILL_S, within PROX_M of its target object,
    counts as arrived: the agent cancels the Nav2 goal and reports "succeeded" exactly as for a Nav2 success
    (the LLM cannot tell them apart; only the log records ARRIVED_BY_PROXIMITY). Farther stalls are left to
    StuckDetector (30 s). Samples come from the agent's ticks, so detection can lag by one LLM call."""

    def __init__(self, prox_m: float = PROX_M, still_s: float = STILL_S, still_m: float = STILL_M):
        self.prox_m, self.still_s, self.still_m = prox_m, still_s, still_m
        self._samples: list[tuple[float, float, float]] = []

    def params(self) -> dict:
        return {"prox_m": self.prox_m, "still_s": self.still_s, "still_m": self.still_m}

    def reset(self) -> None:
        self._samples.clear()

    def update(self, t: float, x: float, y: float, nav_active: bool, dist_to_target: float | None) -> bool:
        if not nav_active:
            self._samples.clear()
            return False
        self._samples.append((t, x, y))
        while len(self._samples) > 2 and self._samples[1][0] <= t - self.still_s:
            self._samples.pop(0)   # keep one sample at or before the window start
        if dist_to_target is None or dist_to_target > self.prox_m:
            return False
        return t - self._samples[0][0] >= self.still_s and \
            all(math.hypot(sx - x, sy - y) < self.still_m for _, sx, sy in self._samples)
