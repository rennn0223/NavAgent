"""Round-23 colloquial offline test (user decision 2026-12-18): categories, answer rules, pairing, keyword baseline
pin. Fake memory and records only; no model request."""
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/colloquial"))
import colloquial as cq  # noqa: E402


class FakeMem:
    def __init__(self, objs):
        self.objs = {k: types.SimpleNamespace(id=k, label=v) for k, v in objs.items()}

    def get(self, oid):
        return self.objs.get(oid)


MEM = FakeMem({"D_ENT": "door", "D_WC": "door", "D_TOILET": "door", "T1": "table"})
ANS_DOOR = {"n": 1, "rule": "answer_id", "ids": ["D_ENT"], "question_form": False}
ANS_WC = {"n": 11, "rule": "answer_id", "ids": ["D_WC", "D_TOILET"], "ids_wc_only": ["D_WC"], "question_form": False}
ANS_TABLE = {"n": 5, "rule": "class", "classes": ["table"], "question_form": True}


def si(steps=None, unans=None, valid=True):
    return {"valid": valid, "intent": {"steps": steps or [], "unanswerable": unans}}


class CategoryTests(unittest.TestCase):
    def find_returns(self, ids):
        return mock.patch.object(cq.Agent, "_find", return_value=({}, ids))

    def test_si_goal_ok_and_wrong_by_answer_id(self):
        with self.find_returns(["D_ENT"]):
            cat, oid, _ = cq.target(si([{"class": "door", "relation": None}]), MEM, "c2")
        self.assertEqual(cq.judge(cat, oid, ANS_DOOR, MEM), "goal_ok")
        with self.find_returns(["D_TOILET"]):
            cat, oid, _ = cq.target(si([{"class": "door", "relation": None}]), MEM, "c1")
        self.assertEqual(cq.judge(cat, oid, ANS_DOOR, MEM), "goal_wrong")
        self.assertEqual(cq.judge(cat, oid, ANS_WC, MEM), "goal_ok")
        self.assertEqual(cq.judge(cat, oid, ANS_WC, MEM, wc_only=True), "goal_wrong")

    def test_si_ask_refuse_invalid(self):
        self.assertEqual(cq.target(si(unans="你是說 barrier 嗎？"), MEM, "c1")[0], "ask")
        self.assertEqual(cq.target(si(unans="No restroom label."), MEM, "c1")[0], "refuse")
        self.assertEqual(cq.target({"valid": False, "error": "not JSON"}, MEM, "c1")[0], "invalid")

    def test_mt_first_call(self):
        """Multi-turn first tool call: find/go_to -> goal, ask_user -> ask, give_up/done -> refuse."""
        with self.find_returns(["T1"]):
            cat, oid, _ = cq.target({"valid": True, "call": {"tool": "find", "args": {"label": "table"}}}, MEM, "c1")
        self.assertEqual(cq.judge(cat, oid, ANS_TABLE, MEM), "goal_ok")
        self.assertEqual(cq.target({"valid": True, "call": {"tool": "ask_user", "args": {"question": "?"}}},
                                   MEM, "c1")[0], "ask")
        self.assertEqual(cq.target({"valid": True, "call": {"tool": "give_up", "args": {"reason": "x"}}},
                                   MEM, "c1")[0], "refuse")
        cat, oid, _ = cq.target({"valid": True, "call": {"tool": "go_to", "args": {"id": "NOPE"}}}, MEM, "c1")
        self.assertEqual(cq.judge(cat, oid, ANS_TABLE, MEM), "goal_wrong")

    def test_find_without_result_is_wrong_goal(self):
        with self.find_returns(None):
            cat, oid, _ = cq.target(si([{"class": "table", "relation": None}]), MEM, "c1")
        self.assertEqual(cq.judge(cat, oid, ANS_TABLE, MEM), "goal_wrong")


class PairingTests(unittest.TestCase):
    def test_paired_and_repeat_consistency(self):
        rows = []
        for st in ("c1", "c2", "c3"):
            for rep in (1, 2, 3):
                rows.append({"n": 1, "start": st, "rep": rep, "lang": "zh", "system": "si", "cat": "goal_ok",
                             "cat_wc_only": "goal_ok", "target": "D_ENT", "question_form": False, "latency_s": 1.0})
                rows.append({"n": 1, "start": st, "rep": rep, "lang": "zh", "system": "mt",
                             "cat": "ask" if (st, rep) == ("c1", 2) else "goal_ok", "cat_wc_only": "goal_ok",
                             "target": None if (st, rep) == ("c1", 2) else "D_ENT", "question_form": False,
                             "latency_s": 1.0})
        self.assertEqual(cq.paired(rows, ("zh", "si"), ("zh", "mt")), {1: [8, 9]})
        s = cq.summarise(rows)
        self.assertEqual(s["zh:si"]["repeat_consistent_cells"], [3, 3])
        self.assertEqual(s["zh:mt"]["repeat_consistent_cells"], [2, 3])


class GuardTests(unittest.TestCase):
    def test_keyword_baseline_pinned(self):
        """The keyword baseline must be the version committed before the sentences (round 23)."""
        with mock.patch.object(cq, "kw_blobs", return_value={k: "0" for k in cq.KW_BLOBS}):
            with self.assertRaises(SystemExit):
                cq.keyword(types.SimpleNamespace(lang="zh", objects=None, out=Path("/nonexistent")))

    def test_question_marks(self):
        self.assertTrue(cq.is_question("Did you mean the barrier"))
        self.assertFalse(cq.is_question("There is no restroom in the known labels."))


if __name__ == "__main__":
    unittest.main()
