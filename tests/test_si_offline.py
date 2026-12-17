"""v2.5 single-intent offline evaluation (round 18 part 3 item 4): keyword baseline and offline scoring rules."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.5"))
import si_offline as SI  # noqa: E402
from navagent.memory import MemoryObject, SemanticMemory  # noqa: E402

LABELS = ["sofa", "plant", "information desk", "reception desk", "table"]
MEM = SemanticMemory([MemoryObject("sofa_a", "sofa", (0.0, 0.0, 1.0, 1.0)),
                      MemoryObject("sofa_b", "sofa", (5.0, 5.0, 6.0, 6.0)),
                      MemoryObject("plant_1", "plant", (6.2, 5.0, 6.6, 5.4))], "test")


def step(c, ref=None):
    return {"class": c, "relation": None if ref is None else {"type": "near", "ref": ref}}


class Keyword(unittest.TestCase):
    def test_patterns(self):
        k = lambda t: SI.keyword_intent(t, LABELS)
        self.assertEqual(k("帶我去沙發"), {"steps": [step("sofa")], "unanswerable": None})
        self.assertEqual(k("去盆栽旁邊的沙發"), {"steps": [step("sofa", "plant")], "unanswerable": None})
        self.assertEqual(k("Take me to the sofa next to the plant."), {"steps": [step("sofa", "plant")], "unanswerable": None})
        self.assertEqual(k("先去資訊服務台，再去沙發"),
                         {"steps": [step("information desk"), step("sofa")], "unanswerable": None})
        self.assertEqual(k("去印表機")["steps"], [])
        self.assertEqual(k("Take me somewhere near a sofa."), {"steps": [step("sofa")], "unanswerable": None})


class Score(unittest.TestCase):
    def test_relation_and_class_and_unanswerable(self):
        rel = {"id": "B1", "kind": "rel", "lang": "en", "start": {"x": 0.0, "y": 0.0}, "target_class": "sofa",
               "answers": ["sofa_b"], "expect": {"steps": [{"class": "sofa", "near": "plant"}]}}
        ok = SI.score_item(rel, {"valid": True, "intent": {"steps": [step("sofa", "plant")], "unanswerable": None}}, MEM)
        self.assertTrue(ok["correct"] and ok["relation_ok"])
        miss = SI.score_item(rel, {"valid": True, "intent": {"steps": [step("sofa")], "unanswerable": None}}, MEM)
        self.assertFalse(miss["correct"])
        self.assertEqual(miss["find_first"], "sofa_a")
        cls = dict(rel, kind="class", answers=None, expect={"steps": [{"class": "sofa", "near": None}]})
        self.assertTrue(SI.score_item(cls, {"valid": True, "intent": {"steps": [step("sofa")], "unanswerable": None}},
                                      MEM)["correct"])
        un = {"id": "B2", "kind": "unanswerable", "lang": "zh", "expect": {"unanswerable": True}}
        self.assertTrue(SI.score_item(un, {"valid": True, "intent": {"steps": [], "unanswerable": "x"}}, MEM)["correct"])
        self.assertFalse(SI.score_item(un, None, MEM)["correct"])


class FinalTestGuard(unittest.TestCase):
    """Round 20 (user approval 2026-12-17): the final test part needs --final-test and runs once per output file."""

    def test_guard(self):
        import json
        import tempfile
        doc = {"part": "test", "tasks": [{"id": "B1"}, {"id": "B2"}]}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "o.jsonl"
            with self.assertRaises(SystemExit):
                SI.final_test_guard(doc, False, out)
            SI.final_test_guard(doc, True, out)
            out.write_text(json.dumps({"id": "B1"}) + "\n")
            SI.final_test_guard(doc, True, out)
            out.write_text(json.dumps({"id": "B1"}) + "\n" + json.dumps({"id": "B2"}) + "\n")
            with self.assertRaises(SystemExit):
                SI.final_test_guard(doc, True, out)
            SI.final_test_guard({"part": "tune", "tasks": []}, False, out)


if __name__ == "__main__":
    unittest.main()
