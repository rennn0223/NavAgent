"""Round 17 C.1 (user request 2026-12-17): single-intent post-hoc rules (experiments/v2.4/single_intent/posthoc_si.py).
Fake logs only."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "single_intent"))
import posthoc_si as P  # noqa: E402


def ep(turns, arrivals=(), goals=(), chosen="S1", success=True):
    ev = []
    for k, (tool, args, result, t) in enumerate(turns, 1):
        ev.append({"event": "decision", "turn": k, "t_send": t, "at": t + 1})
        ev.append({"event": "turn", "turn": k, "at": t + 1, "call": {"tool": tool, "args": args}, "result": result})
    ev += [{"event": "arrival", "at": a, "target": g} for a, g in arrivals]
    ev += [{"event": "goal", "at": a, "id": g} for a, g in goals]
    ev.sort(key=lambda e: e["at"] if "at" in e else e["t_send"])
    ev.append({"event": "summary", "status": "DONE", "success": success, "chosen_id": chosen})
    return {"src": "night1", "cond": "stage 8", "rep": 1, "toolset": "m1n", "memory": "v2.1", "task": "N1", "ev": ev}


class Rules(unittest.TestCase):
    def test_typical_episode_agrees_and_every_rule_reproduces(self):
        r = P.analyse_episode(ep([("find", {"label": "sofa", "near": "table"}, {"objects": [{"id": "S1"}, {"id": "S2"}]}, 0),
                                  ("go_to", {"id": "S1"}, {}, 2), ("wait", {}, {}, 4), ("done", {"id": "S1"}, {}, 10)],
                                 arrivals=[(8, "S1")], goals=[(3, "S1")]))
        self.assertEqual(r["intent"], {"class": "sofa", "near": "table"})
        self.assertTrue(r["agree"])
        self.assertEqual([x["reproduced"] for x in r["rules"]], ["intent", True, True, True])

    def test_retarget_after_failure_disagrees(self):
        r = P.analyse_episode(ep([("find", {"label": "plant"}, {"objects": [{"id": "P10"}]}, 0),
                                  ("go_to", {"id": "P10"}, {}, 2), ("find", {"label": "plant"}, {"objects": [{"id": "P10"}, {"id": "P15"}]}, 5),
                                  ("go_to", {"id": "P15"}, {}, 7)], goals=[(3, "P10"), (8, "P15")], chosen="P15",
                                 success=False))
        self.assertFalse(r["agree"])
        self.assertEqual([x["reproduced"] for x in r["rules"]], ["intent", True, None, False])

    def test_arrival_at_another_object_is_not_arrived(self):
        """An arrival at a speculative target the LLM did not choose does not make wait wrong."""
        r = P.analyse_episode(ep([("find", {"label": "sofa"}, {"objects": [{"id": "S1"}]}, 0),
                                  ("go_to", {"id": "S1"}, {}, 2), ("wait", {}, {}, 4)],
                                 arrivals=[(1, "S9")], goals=[(3, "S1")]))
        self.assertTrue(r["rules"][2]["reproduced"])


if __name__ == "__main__":
    unittest.main()
