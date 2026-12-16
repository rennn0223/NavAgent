"""v2.4 ablation prerequisite (user decision 2026-12-16 round 14, item 4a): --score-memory separates the scoring
truth's floor version from the agent's oracle memory; the default behaviour is unchanged."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
import memory_versions as mv  # noqa: E402

LOWER = {"z": [-6.0, -5.0]}     # an object on the floor below (excluded by v2.1)
SAME = {"z": [0.0, 1.0]}


class ScoreMemoryTests(unittest.TestCase):
    def test_default_is_unchanged(self):
        """No --score-memory: scoring uses the memory version, for v1 and v2.1."""
        for v in ("v1", "v2.1"):
            f = mv.memory_and_score_filters(v)
            self.assertFalse(f["split"])
            self.assertEqual(f["score_version"], v)
            self.assertIs(f["score"], f["memory"])
        self.assertIsNone(mv.memory_and_score_filters("v1")["memory"][0])
        keep = mv.memory_and_score_filters("v2.1")["memory"][0]
        self.assertFalse(keep(LOWER))
        self.assertTrue(keep(SAME))

    def test_ablation_memory_v1_scored_on_v21(self):
        f = mv.memory_and_score_filters("v1", "v2.1")
        self.assertTrue(f["split"])
        self.assertIsNone(f["memory"][0])               # agent sees every object, other floors included
        self.assertFalse(f["score"][0](LOWER))          # truth: robot's floor only
        self.assertEqual(f["score"][1]["version"], "v2.1")

    def test_same_value_given_explicitly_is_not_a_split(self):
        self.assertFalse(mv.memory_and_score_filters("v2.1", "v2.1")["split"])

    def test_superseded_version_still_refused(self):
        with self.assertRaises(ValueError):
            mv.memory_and_score_filters("v1", "v2")

    def test_runner_uses_score_version_for_truth_answers_and_dropped_tasks(self):
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('ap.add_argument("--score-memory", choices=("v1", "v2.1"), default=None', s)
        self.assertIn("score_version = args.score_memory or args.memory_version", s)
        self.assertIn('spec["defaults"].get("memory_version") != score_version', s)
        self.assertIn("dropped = DROPPED_TASKS.get(score_version, {})", s)
        self.assertIn("if keep_score is None or keep_score(o)]", s)
        self.assertIn("exclude_labels=STRUCTURE, include=keep)", s)   # the agent's memory keeps its own filter


if __name__ == "__main__":
    unittest.main()
