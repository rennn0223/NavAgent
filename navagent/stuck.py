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
