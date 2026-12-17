"""Round-20 analysis helpers (PREDICTIONS_v25_bank12.md B2/B4, checkb P1/P2/P7, PREDICTIONS_v25_si4b.md G1/G4).
Fake episode logs only; scoring fields come from the runner (NTB-6)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/night"))
import analyze_r20  # noqa: E402


def write(path: Path, ev: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return path


def summary(task, status, success, turns=1):
    return {"event": "summary", "task": task, "status": status, "success": success, "turns": turns, "wall_s": 1.0}


class ExtraTests(unittest.TestCase):
    def test_relation_check_block_and_next_find(self):
        """checkb P1/P2: a NEAR_MISSING block is counted and the next find is checked for near."""
        ev = [{"event": "turn", "call": {"tool": "find", "args": {"label": "sofa"}},
               "result": {"error": "NEAR_MISSING"}},
              {"event": "turn", "call": {"tool": "find", "args": {"label": "table", "near": None}}, "result": {}},
              {"event": "turn", "call": {"tool": "find", "args": {"label": "sofa", "near": "table"}}, "result": {}},
              summary("N3", "GAVE_UP", False, 3)]
        with tempfile.TemporaryDirectory() as t:
            x = analyze_r20.extra(write(Path(t) / "N3_t0.jsonl", ev))
        self.assertEqual(x["relation_check_blocks"], 1)
        self.assertFalse(x["next_find_has_near"])
        self.assertIsNone(x["first_find_near"])
        self.assertFalse(x["sent_any_goal"])

    def test_no_approach_and_goal_sent(self):
        ev = [{"event": "si_intent", "valid": True},
              {"event": "si_step", "call": {"tool": "go_to", "args": {"id": "X"}}, "result": {"error": "NO_APPROACH"}},
              {"event": "goal", "id": "Y"}, summary("B0422", "DONE", False)]
        with tempfile.TemporaryDirectory() as t:
            x = analyze_r20.extra(write(Path(t) / "B0422_t0.jsonl", ev))
        self.assertEqual(x["no_approach"], 1)
        self.assertTrue(x["si_valid"])
        self.assertTrue(x["sent_any_goal"])


def row(group, task, rep, success, status="DONE", goals=None, sent=True, turns=1, wait=None, L="4", **kw):
    r = {"group": group, "task": task, "rep": rep, "success": success, "status": status, "goals": goals or [],
         "sent_any_goal": sent, "turns": turns, "post_arrival_wait_s": wait, "L": L, "fallback": None,
         "no_approach": 0, "contact_class": "none", "episode_sim_s": 1.0, "wall_s": 1.0, "latencies_s": [0.8],
         "chosen_id": None, "first_find_near": None, "relation_check_blocks": 0, "next_find_has_near": None}
    r.update(kw)
    return r


class Bank12Tests(unittest.TestCase):
    def test_b2_counts_only_episodes_without_any_goal(self):
        """B2 (unans-1 spirit): an unanswerable episode that sent a goal is not a refusal."""
        R = []
        for g in ("SIS1g", "SIS0", "A", "AS0"):
            for rep in (1, 2, 3):
                R.append(row(g, "B1384", rep, True, "NOT_FOUND", sent=False))
                R.append(row(g, "B1431", rep, False, "DONE", goals=["D"], sent=True))
        t = analyze_r20.bank12(R)
        self.assertEqual(t["B2"]["si_refused_first_call_no_drive_of_6"], {"SIS1g": 3, "SIS0": 3})
        self.assertEqual(t["B2"]["ended_without_goal_of_6"]["A"], 3)
        self.assertFalse(t["B2"]["hit"])

    def test_b4_compares_fail_rates(self):
        R = [row("A", "B1075", 1, True), row("A", "B0422", 1, False), row("A", "B0691", 1, True),
             row("A", "B1053", 1, False)]
        t = analyze_r20.bank12(R)
        self.assertEqual(t["B4"]["fail_near_other_3_tasks"], [1, 3])
        self.assertEqual(t["B4"]["fail_control_B1053"], [1, 1])
        self.assertFalse(t["B4"]["hit"])


class CheckbTests(unittest.TestCase):
    def test_p1_p2_p7(self):
        R = [row("B4chk", "N4", 1, True, turns=5, first_find_near="barrier"),
             row("B4chk", "N4", 2, True, turns=5, relation_check_blocks=1, next_find_has_near=True),
             row("B4chk", "N3", 1, False, "GAVE_UP", turns=15, relation_check_blocks=1, next_find_has_near=False),
             row("B4chk", "N3", 2, True, turns=5, first_find_near="table")]
        t = analyze_r20.checkb(R)
        self.assertEqual((t["P1"]["first_find_missed_near_in_vocab"], t["P1"]["caught"]), (2, 2))
        self.assertTrue(t["P1"]["hit"])
        self.assertEqual((t["P2"]["blocked"], t["P2"]["next_find_has_near"]), (2, 1))
        self.assertFalse(t["P2"]["hit"])
        self.assertFalse(t["P7"]["hit"])


class Si4bTests(unittest.TestCase):
    def test_g1_upper_bound_and_g4_baseline(self):
        """G1/G4 ranges have upper bounds: 12/12 on N/K is outside 6-11."""
        R = [row("SI4B", t, 1, True, goals=["G"]) for t in ("N1", "N3", "N4", "K1", "info-desk")]
        base = {("4", t, 1): ["G"] for t in ("N1", "N3", "N4", "K1", "info-desk")}
        t = analyze_r20.si4b(R, base)["L4"]
        self.assertEqual(t["G1"]["nk"], "4/4")
        self.assertEqual(t["G4"]["same_as_r19_AS0"], {"main": [1, 1], "nk": [4, 4]})
        self.assertIsNone(t["G5"]["hit"])


if __name__ == "__main__":
    unittest.main()
