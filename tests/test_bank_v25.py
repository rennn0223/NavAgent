"""v2.5 large bank generator (round 18 part 3 item 2; PROPOSAL_single_intent.md section 5): answer and helper rules."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.5" / "bank"))
import gen_bank as G  # noqa: E402
from navagent.memory import MemoryObject  # noqa: E402


class Helpers(unittest.TestCase):
    def test_box_dist(self):
        a = MemoryObject("a", "sofa", (0.0, 0.0, 1.0, 1.0))
        self.assertEqual(G.box_dist(a, MemoryObject("b", "plant", (1.5, 0.2, 2.0, 0.8))), 0.5)
        self.assertEqual(G.box_dist(a, MemoryObject("c", "plant", (0.5, 0.5, 2.0, 2.0))), 0.0)
        self.assertAlmostEqual(G.box_dist(a, MemoryObject("d", "plant", (4.0, 5.0, 5.0, 6.0))), 5.0)

    def test_article_and_norm(self):
        self.assertEqual(G.article("Find a information desk."), "Find an information desk.")
        self.assertEqual(G.article("Go to a sofa."), "Go to a sofa.")
        self.assertEqual(G.norm("Go to the Sofa."), G.norm("go to the sofa"))

    def test_review_sample_stratified(self):
        items = [{"id": f"B{i:04d}", "kind": k, "lang": l} for i, (k, l) in enumerate(
            [("class", "zh")] * 50 + [("rel", "en")] * 45 + [("seq", "zh")] * 5)]
        s = G.sample_review(items, n=10)
        self.assertEqual(len(s), 10)
        self.assertEqual(len({it["id"] for it in s}), 10)
        self.assertTrue(any(it["kind"] == "seq" for it in s))
        self.assertEqual(G.sample_review(items, n=10), s)


if __name__ == "__main__":
    unittest.main()
