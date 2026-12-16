"""Round 14 (user decision 2026-12-16, item 3): decision-consistency pilot scoring."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "takeover"))
import consistency as cs  # noqa: E402


def req(task, turn, tool, args, run="r"):
    return {"run": run, "episode": f"{task}_t0", "task": task, "turn": turn, "call": {"tool": tool, "args": args},
            "contract_error": False}


class ConsistencyTests(unittest.TestCase):
    def test_categories(self):
        self.assertEqual([cs.category(t) for t in ("sofa-behind", "info-desk", "N3", "K1")],
                         ["main", "info-desk", "N", "K"])

    def test_target_definition(self):
        self.assertEqual(cs.target({"tool": "find", "args": {"label": "Plant ", "near": "sofa"}}), ("plant", "sofa"))
        self.assertEqual(cs.target({"tool": "go_to", "args": {"id": "X"}}), "X")
        self.assertIsNone(cs.target({"tool": "wait", "args": {}}))

    def test_agreement_counts_tool_and_target_separately(self):
        reqs = [req("N1", 1, "find", {"label": "plant", "near": "sofa"}), req("N1", 2, "go_to", {"id": "A"}),
                req("K1", 2, "go_to", {"id": "B"}), req("info-desk", 3, "wait", {})]
        got = {cs.key(reqs[0]): {"valid": True, "call": {"tool": "find", "args": {"label": "plant"}}},   # near dropped
               cs.key(reqs[1]): {"valid": True, "call": {"tool": "go_to", "args": {"id": "A"}}},
               cs.key(reqs[2]): {"valid": False, "error": "x"},
               cs.key(reqs[3]): {"valid": True, "call": {"tool": "wait", "args": {}}}}
        r = cs.agreement(reqs, got)
        a = r["cells"]["all"]["all"]
        self.assertEqual((a["n"], a["valid"], a["same_tool"], a["same_target"]), (4, 3, 3, 2))
        self.assertEqual(r["cells"]["go_to"]["K"]["valid"], 0)
        self.assertEqual(r["cells"]["find"]["N"]["same_tool"], 1)
        self.assertEqual(r["cells"]["find"]["N"]["same_target"], 0)
        self.assertEqual(r["disagreements"], {"find": 1, "go_to": 1, "wait": 0, "done": 0})

    def test_contract_error_points_are_skipped(self):
        r0 = req("N1", 1, "find", {"label": "plant"})
        r0["contract_error"], r0["call"] = True, None
        self.assertEqual(cs.agreement([r0], {cs.key(r0): {"valid": True, "call": {"tool": "find", "args": {}}}})["cells"], {})


if __name__ == "__main__":
    unittest.main()
