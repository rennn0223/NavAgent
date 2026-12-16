"""v2.4 ablation proposal, task coverage (user decision 2026-12-16 round 14, item 4b): per-episode module use."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4"))
import coverage as cv  # noqa: E402
from navagent.memory import MemoryObject, SemanticMemory  # noqa: E402


def mem(objs):
    return SemanticMemory([MemoryObject(i, lab, box, "oracle") for i, lab, box in objs], "oracle")


SAME = [("P1", "plant", (0.0, 2.0, 0.4, 2.4)), ("B1", "barrier", (0.0, 0.0, 0.4, 0.4)),
        ("P2", "plant", (5.0, 5.0, 5.4, 5.4))]
LOWER = [("B9", "barrier", (5.0, 3.5, 5.4, 3.9))]   # a barrier on another floor, 1.1 m from P2


class CoverageTests(unittest.TestCase):
    def test_floor_effect_through_near_reference(self):
        """K1/N4: memory v1 holds an other-floor barrier, so "plant near barrier" shows one more plant."""
        mems = {"v1": mem(SAME + LOWER), "v2.1": mem(SAME)}
        ev = [{"event": "find_shadow", "find_ref": "current", "current_pose": {"x": 0.0, "y": 0.0},
               "instruction_pose": {"x": 0.0, "y": 0.0}, "instruction": {"ids": ["P1"]}, "current": {"ids": ["P1"]}},
              {"event": "turn", "call": {"tool": "find", "args": {"label": "plant", "near": "barrier"}}}]
        c = cv.episode(ev, "m1n", mems)
        self.assertEqual((c["floor"], c["near"], c["ref"]), (1, 1, 0))

    def test_ref_retry_unstick_poll(self):
        mems = {"v1": mem(SAME), "v2.1": mem(SAME)}
        ev = [{"event": "decision", "t_send": 10.0, "t_done": 12.0},
              {"event": "find_shadow", "find_ref": "instruction", "current_pose": {"x": 0.0, "y": 0.0},
               "instruction_pose": {"x": 5.0, "y": 5.0}, "instruction": {"ids": ["P2", "P1"]},
               "current": {"ids": ["P1", "P2"]}},
              {"event": "turn", "call": {"tool": "find", "args": {"label": "plant"}}},
              {"event": "approach_retry"},
              {"event": "unstick", "goals": [{"triggered": True}, {"triggered": False}]},
              {"event": "arrival", "at": 11.0}, {"event": "arrival", "at": 13.0}]
        c = cv.episode(ev, "m1n", mems)
        self.assertEqual((c["ref"], c["retry"], c["unstick"], c["poll"], c["floor"]), (1, 1, 1, 1, 0))


if __name__ == "__main__":
    unittest.main()
