"""Bank-12b sampling rule (round 21, user approval 2026-12-18): target and at least one answer-set object must have
an approach pose; unanswerable items need none; first-sample items are excluded. Fakes only (no map, no numpy)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/v2.5/bank12")]
import sample_bank12b as B  # noqa: E402
from navagent.goals import GoalError  # noqa: E402
from navagent.memory import MemoryObject, SemanticMemory  # noqa: E402

MEM = SemanticMemory([MemoryObject("p1", "plant", (0, 0, 1, 1), "t"), MemoryObject("p2", "plant", (5, 5, 6, 6), "t"),
                      MemoryObject("s1", "sofa", (9, 9, 10, 10), "t")], "test")


class FakeValidator:
    def __init__(self, bad):
        self.bad = bad

    def approach(self, obj, xy):
        if obj.id in self.bad:
            raise GoalError("NO_APPROACH")
        return (0, 0, 0)


def task(i, kind="class", **kw):
    t = {"id": i, "kind": kind, "lang": "zh", "start_name": "c1", "start": {"x": 0, "y": 0}, "instruction": i,
         "target_class": "plant", "find_first": "p1"}
    t.update(kw)
    return t


class CheckTests(unittest.TestCase):
    def test_target_must_pass(self):
        r = B.check(task("T1"), MEM, FakeValidator({"p1"}))
        self.assertEqual(r["target"], "NO_APPROACH")
        self.assertFalse(r["pass"])

    def test_class_answer_set_is_all_objects_of_class(self):
        self.assertEqual(B.answer_set(task("T1"), MEM), ["p1", "p2"])
        self.assertTrue(B.check(task("T1"), MEM, FakeValidator({"p2"}))["pass"])

    def test_rel_needs_one_answer(self):
        t = task("T2", "rel", answers=["p2"])
        self.assertFalse(B.check(t, MEM, FakeValidator({"p2"}))["pass"])
        self.assertTrue(B.check(t, MEM, FakeValidator(set()))["pass"])

    def test_missing_object(self):
        self.assertEqual(B.check(task("T3", find_first="zz"), MEM, FakeValidator(set()))["target"], "NOT_IN_MEMORY")


class EligibleTests(unittest.TestCase):
    def test_rules(self):
        self.assertTrue(B.eligible(task("U1", "unanswerable"), set(), {}))
        self.assertFalse(B.eligible(task("U1", "unanswerable"), {"U1"}, {}))
        self.assertFalse(B.eligible(task("T1"), set(), {"T1": False}))
        self.assertTrue(B.eligible(task("T1"), set(), {"T1": True}))
        self.assertFalse(B.eligible(task("T1", start_name="x9"), set(), {"T1": True}))

    def test_seed_differs_from_first_sample(self):
        self.assertEqual(B.SEED, 20261218)
        self.assertNotEqual(B.SEED, B.S.SEED)


if __name__ == "__main__":
    unittest.main()
