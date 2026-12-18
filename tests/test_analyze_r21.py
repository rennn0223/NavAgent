"""Round-21 bank12b analysis (PREDICTIONS_v25_bank12b.md C2, C3a, C6). Fake rows only; scoring fields come from the
runner (NTB-6)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/night"))
import analyze_r21  # noqa: E402


def row(group, task, rep, success=True, status="DONE", goals=None, sent=True, turns=1, wait=0.5, fallback=None):
    return {"group": group, "task": task, "rep": rep, "success": success, "status": status,
            "goals": goals if goals is not None else ["G"], "sent_any_goal": sent, "turns": turns,
            "post_arrival_wait_s": wait, "fallback": fallback, "no_approach": 0, "contact_class": "none",
            "episode_sim_s": 1.0, "wall_s": 1.0}


class Bank12bTests(unittest.TestCase):
    def test_c6_counts_multi_asked_while_si_pair_sent_goal(self):
        """C6: A<->SIS1g and AS0<->SIS0 pairs, same task and rep; only multi ASKED + SI goal counts."""
        R = [row("A", "B1317", 1, False, "ASKED", [], False, 2),
             row("SIS1g", "B1317", 1),
             row("AS0", "B1317", 1, False, "ASKED", [], False, 2),
             row("SIS0", "B1317", 1, False, "NOT_FOUND", [], False),
             row("AS0", "B1317", 2, False, "ASKED", [], False, 2),
             row("SIS1g", "B1317", 2)]
        c6 = analyze_r21.bank12b(R)["C6"]
        self.assertEqual(c6["multi_asked_while_si_sent_goal"], ["B1317/rep1/A-SIS1g"])
        self.assertEqual(c6["B1317"], 1)
        self.assertFalse(c6["hit"])

    def test_c2_first_call_refusal_excludes_fallback_and_goal(self):
        """C2: an SI refusal counts only if NOT_FOUND on the first call with no fallback and no goal."""
        R = [row("SIS1g", "B1390", r, True, "NOT_FOUND", [], False) for r in (1, 2, 3)]
        R += [row("SIS1g", "B1412", 1, True, "NOT_FOUND", [], False),
              row("SIS1g", "B1412", 2, False, "DONE", ["X"], True, 3, fallback="F-INVALID"),
              row("SIS1g", "B1412", 3, True, "ASKED", [], False, 2, fallback="F-INVALID")]
        c2 = analyze_r21.bank12b(R)["C2"]
        self.assertEqual(c2["si_refused_first_call_no_drive_of_6"]["SIS1g"], 4)

    def test_c3a_per_task_and_b1317_rule(self):
        """C3a: per task vs AS0; B1317 SI must be <= 1/3 same, others >= 2/3."""
        R = []
        for rep in (1, 2, 3):
            R += [row("AS0", "B1317", rep, False, "ASKED", [], False, 2), row("SIS1g", "B1317", rep, goals=["A7"]),
                  row("SIS0", "B1317", rep, goals=["A7"]), row("A", "B1317", rep, False, "ASKED", [], False, 2),
                  row("AS0", "B0006", rep, goals=["X"]), row("SIS1g", "B0006", rep, goals=["X"]),
                  row("SIS0", "B0006", rep, goals=["X"] if rep < 3 else ["Y"]), row("A", "B0006", rep, goals=["X"])]
        c3a = analyze_r21.bank12b(R)["C3a"]
        self.assertEqual(c3a["per_task_same_vs_AS0"]["B1317"]["SIS1g"], [0, 3])
        self.assertEqual(c3a["per_task_same_vs_AS0"]["B1317"]["A"], [3, 3])
        self.assertEqual(c3a["per_task_same_vs_AS0"]["B0006"]["SIS0"], [2, 3])
        self.assertTrue(c3a["hit"])

    def test_c3a_violation_when_b1317_si_matches(self):
        R = []
        for rep in (1, 2, 3):
            R += [row("AS0", "B1317", rep, goals=["A7"]), row("SIS1g", "B1317", rep, goals=["A7"])]
        c3a = analyze_r21.bank12b(R)["C3a"]
        self.assertEqual(c3a["violations"], ["B1317/SIS1g 3/3"])
        self.assertFalse(c3a["hit"])


if __name__ == "__main__":
    unittest.main()
