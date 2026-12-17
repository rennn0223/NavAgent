"""Round 17 (night 3, 事後分析): analyze_v24 counted unstick BackUps from event-level keys that do not exist, so
unstick_backups / unstick_triggered were always 0. They are read from the per-goal records now."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "night"))
import analyze_v24 as A  # noqa: E402


class UnstickCounts(unittest.TestCase):
    def test_counts_from_goals(self):
        us = [{"event": "unstick", "goals": [
            {"goal_index": 3, "triggered": True, "steps": [{"error_code": 0}, {"error_code": 714}]},
            {"goal_index": 4, "triggered": False, "steps": []}]},
            {"event": "unstick", "goals": [{"goal_index": 5, "triggered": True, "steps": [{"error_code": 714}]}]}]
        self.assertEqual(A.unstick_counts(us),
                         {"unstick_backups": 3, "unstick_backups_ok": 1, "unstick_triggered": 2})

    def test_no_events(self):
        self.assertEqual(A.unstick_counts([]),
                         {"unstick_backups": 0, "unstick_backups_ok": 0, "unstick_triggered": 0})


if __name__ == "__main__":
    unittest.main()
