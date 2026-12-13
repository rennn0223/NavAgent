"""Gate 1 expansion (user decision 2026-12-13, MODEL_PREDICTION.md gate 1): prompt set and screening summary."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "gate1"))
import build_prompts as bp  # noqa: E402
import screen  # noqa: E402

LABELS = ["sofa", "plant", "reception desk"]


class Gate1PromptTests(unittest.TestCase):
    def test_at_least_60_distinct_first_turn_prompts_no_formal_items(self):
        """User 2026-12-13: >= 60 different first-turn prompts; formal-set (DRAFT N/K) items never included."""
        ps = bp.build(LABELS, LABELS)
        keys = {str(p["messages"]) for p in ps}
        self.assertGreaterEqual(len(keys), 60)
        self.assertEqual(len(keys), len(ps))
        for p in ps:
            self.assertNotIn(p["messages"][1]["content"], bp.FORMAL)
            self.assertNotEqual(p["task"], "water-cooler-far")
            self.assertEqual(p["messages"][0]["content"], bp.SYSTEM_M3 if p["toolset"] == "m3" else bp.SYSTEM)

    def test_identical_label_lists_merge_memory_conditions(self):
        ps = bp.build(LABELS, LABELS)
        self.assertTrue(all(p["memory"] == ["oracle_v2.1", "camera"] for p in ps))
        self.assertEqual(len(bp.build(LABELS, LABELS[:2])), 2 * len(ps))


class Gate1SummaryTests(unittest.TestCase):
    def test_three_consecutive_invalid_flags_prompt_and_wilson(self):
        """Episode-level estimate: >= 3 consecutive invalid replies (MAX_CONTRACT_ERRORS) flags a prompt."""
        rows = [{"id": "a", "valid": v, "error": None if v else "x"} for v in (True, False, False, False, True)]
        rows += [{"id": "b", "valid": v, "error": None if v else "x"} for v in (False, True, False, True, False)]
        s = screen.summarise(rows)
        self.assertEqual(s["prompts_with_3_consecutive_invalid"], 1)
        self.assertEqual(s["flagged"], ["a"])
        self.assertEqual(screen.wilson(0, 75)[0], 0.0)
        self.assertAlmostEqual(screen.wilson(0, 75)[1], 0.0487, places=3)


if __name__ == "__main__":
    unittest.main()
