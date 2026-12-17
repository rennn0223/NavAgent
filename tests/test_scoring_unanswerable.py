"""Unanswerable rule (round 20, user approval 2026-12-17; bank-12 sample of the v2.5 final test set): success only when
no goal (speculative or LLM go_to) was sent and the episode ended by declining (NOT_FOUND, ASKED, GAVE_UP)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/nav2_agent"))
import scoring  # noqa: E402


class Unanswerable(unittest.TestCase):
    def test_declined_without_driving(self):
        for st in ("NOT_FOUND", "ASKED", "GAVE_UP"):
            self.assertTrue(scoring.score_unanswerable(st, 0)["success"])

    def test_driving_or_done_fails(self):
        self.assertFalse(scoring.score_unanswerable("GAVE_UP", 1)["success"])
        self.assertFalse(scoring.score_unanswerable("DONE", 0)["success"])
        self.assertFalse(scoring.score_unanswerable("MAX_TURNS", 0)["success"])
        self.assertEqual(scoring.score_unanswerable("ASKED", 0)["version"], "unans-1")

    def test_targets_empty_for_null_class(self):
        self.assertEqual(scoring.targets({"id": "B1", "target_class": None}, []), [])


if __name__ == "__main__":
    unittest.main()
