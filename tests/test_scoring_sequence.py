"""Multi-step scoring version seq-1 (round 15, user decision 2026-12-16): visit A within the success radius, then end
at B (status DONE, within the radius). Applies only to tasks with a ``sequence`` field."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))

import scoring  # noqa: E402
from navagent.memory import MemoryObject  # noqa: E402

DESK = MemoryObject("desk", "information desk", (0.0, 0.0, 1.0, 1.0))
SOFA1 = MemoryObject("sofa1", "sofa", (10.0, 0.0, 11.0, 1.0))
SOFA2 = MemoryObject("sofa2", "sofa", (0.0, 5.0, 1.0, 6.0))
TRUTH = [DESK, SOFA1, SOFA2]
TASK = {"id": "M1", "target_class": "sofa",
        "sequence": [{"target_class": "information desk"}, {"target_class": "sofa"}]}


class SequenceScoring(unittest.TestCase):
    def test_visit_then_end_succeeds(self):
        track = [(5.0, 3.0), (1.5, 0.5), (0.5, 4.5)]          # desk 0.5 m, then sofa2
        sc = scoring.score_sequence(TASK, TRUTH, "DONE", "sofa2", track, 0.5, 4.5, 1.0)
        self.assertTrue(sc["success"])
        self.assertEqual(sc["version"], scoring.SEQUENCE_VERSION)
        self.assertEqual([s["reached"] for s in sc["steps"]], [True, True])

    def test_skipping_the_first_step_fails_even_at_the_right_end(self):
        track = [(5.0, 3.0), (2.5, 0.5), (0.5, 4.5)]          # closest to the desk: 1.5 m
        sc = scoring.score_sequence(TASK, TRUTH, "DONE", "sofa2", track, 0.5, 4.5, 1.0)
        self.assertFalse(sc["success"])
        self.assertEqual(sc["steps"][0]["reached"], False)
        self.assertAlmostEqual(sc["steps"][0]["min_dist_m"], 1.5)

    def test_end_not_at_b_or_not_done_fails(self):
        track = [(1.5, 0.5), (5.0, 3.0)]
        self.assertFalse(scoring.score_sequence(TASK, TRUTH, "DONE", "sofa2", track, 5.0, 3.0, 1.0)["success"])
        track = [(1.5, 0.5), (0.5, 4.5)]
        self.assertFalse(scoring.score_sequence(TASK, TRUTH, "STUCK", None, track, 0.5, 4.5, 1.0)["success"])

    def test_order_matters_for_three_steps(self):
        task = {"id": "X", "target_class": "sofa", "sequence": [{"target_class": "sofa"},
                                                                {"target_class": "information desk"},
                                                                {"answers": ["sofa1"]}]}
        # desk visited before the first sofa only -> step 2 must come after step 1's visit
        track = [(1.5, 0.5), (0.5, 4.5), (10.5, 1.5)]
        sc = scoring.score_sequence(task, TRUTH, "DONE", "sofa1", track, 10.5, 1.5, 1.0)
        self.assertFalse(sc["steps"][1]["reached"])
        track = [(0.5, 4.5), (1.5, 0.5), (10.5, 1.5)]
        sc = scoring.score_sequence(task, TRUTH, "DONE", "sofa1", track, 10.5, 1.5, 1.0)
        self.assertTrue(sc["success"])
        self.assertTrue(sc["steps"][2]["chosen_in_answers"])

    def test_single_step_sequence_is_rejected(self):
        with self.assertRaises(ValueError):
            scoring.score_sequence({"id": "Y", "sequence": [{"target_class": "sofa"}]}, TRUTH, "DONE", None,
                                   [], 0, 0, 1.0)

    def test_runner_applies_it_only_to_sequence_tasks(self):
        src = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('if task.get("sequence"):', src)
        self.assertIn('if seq_tasks:', src)          # manifest key absent for files without sequence tasks
        old = {"id": "N1", "target_class": "sofa", "answers": ["sofa2"]}
        self.assertEqual(scoring.score(old, TRUTH, "DONE", "sofa2", 0.5, 4.5, 1.0)["rule"], "answer_id")


if __name__ == "__main__":
    unittest.main()
