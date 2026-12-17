"""Round 18 part 1 item 2: validity check of the reworded U1 / M1 instructions (experiments/v2.4/supp11)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "supp11"))
import validity_check as V  # noqa: E402


class Validity(unittest.TestCase):
    def test_instruction_replaced_only(self):
        obs = {"instruction": "去服務台", "known_labels": ["sofa"], "robot": {"x": 1.0, "y": 2.0}}
        reqs = [{"task": "U1", "turn": 2, "messages": []},
                {"task": "U1", "turn": 1, "messages": [{"role": "system", "content": "S"},
                                                         {"role": "user", "content": json.dumps(obs)}]}]
        m = V.first_turn(reqs, "U1")
        self.assertEqual(m[0], {"role": "system", "content": "S"})
        self.assertEqual(json.loads(m[1]["content"]), dict(obs, instruction="去資訊服務台"))
        self.assertEqual(json.loads(reqs[1]["messages"][1]["content"])["instruction"], "去服務台")

    def test_verdict(self):
        self.assertTrue(V.verdict({"call": {"tool": "find", "args": {"label": "information desk"}}}))
        self.assertFalse(V.verdict({"call": {"tool": "find", "args": {"label": "reception desk"}}}))
        self.assertFalse(V.verdict({"valid": False}))


if __name__ == "__main__":
    unittest.main()
