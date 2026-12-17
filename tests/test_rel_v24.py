"""Round 16 check (b) held-out relation set (user decision 2026-12-16): frozen before check (b) was implemented."""
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
F = ROOT / "experiments/tasks/tasks_rel_v24.json"
SHA = "3dbd22731cd7679e2950059a3eca3ddea0106956417bd3aed18e4e4fb9b19210"


class FrozenRelSet(unittest.TestCase):
    def test_file_unchanged(self):
        self.assertEqual(hashlib.sha256(F.read_bytes()).hexdigest(), SHA)

    def test_six_tasks_both_languages_distinct_pairs(self):
        t = json.loads(F.read_text())["tasks"]
        self.assertEqual(len(t), 6)
        self.assertEqual(len({(x["relation"]["target"], x["relation"]["reference"]) for x in t}), 6)
        self.assertTrue(any(x["instruction"].isascii() for x in t) and any(not x["instruction"].isascii() for x in t))
        for x in t:
            self.assertIn(x["offline_first"]["near"], x["answers"])
            self.assertNotIn(x["offline_first"]["no_near"], x["answers"])


if __name__ == "__main__":
    unittest.main()
