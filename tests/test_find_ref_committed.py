"""find_ref "committed" (round 15, user decision 2026-12-16; PROPOSAL_ablation §7 option (a)).

The find reference starts at the estimated pose at the instruction (as "instruction") and moves to the estimated pose
at every confirmed arrival. Single-instruction episodes must be word-for-word identical to "instruction".
Fake LLM and fake navigation only."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from navagent.agent import Agent
from navagent.goals import GoalValidator
from navagent.memory import MemoryObject, SemanticMemory
from tests.test_navagent import DriftNav, FakeLLM, FakeNav, call, open_room

DESK = MemoryObject("desk_1", "information desk", (2.0, 2.0, 3.0, 3.0))
SOFA_START = MemoryObject("sofa_a", "sofa", (7.0, 7.5, 8.0, 8.0))      # next to the instruction pose (8, 7)
SOFA_DESK = MemoryObject("sofa_b", "sofa", (2.0, 4.0, 3.0, 4.5))       # next to the desk
TABLE = MemoryObject("table_1", "coffee table", (2.0, 5.0, 2.5, 5.5))
OBJECTS = [DESK, SOFA_START, SOFA_DESK, TABLE]


def run(script, find_ref, nav=None, strategy="S0", instruction="go to the sofa", objects=OBJECTS):
    nav = nav or FakeNav(pose=(8.0, 7.0, 0.0))
    llm = FakeLLM(list(script), nav)
    events = []
    ag = Agent(llm, SemanticMemory(list(objects), "test"), GoalValidator(open_room()), nav,
               log=lambda e, **d: events.append((e, d)), toolset="m1n", strategy=strategy, find_ref=find_ref)
    out = ag.run(instruction)
    return out, llm.calls, events, ag


def norm(events):
    """Events without the fields that name the option: find_ref, and the extra "committed" / "committed_pose" shadow
    entries that only "committed" logs (they repeat the shown ranking; checked equal to it below), and wall-clock stamps
    (t_*, memory_age_s, and sim_t, which falls back to the monotonic clock with a fake backend: never compared field by field,
    CLAUDE.md lesson 2896e67)."""
    return [(e, {k: v for k, v in d.items()
                 if k not in ("find_ref", "committed", "committed_pose", "sim_t", "memory_age_s")
                 and not k.startswith("t_")})
            for e, d in events]


SINGLE = [
    [call("find", label="sofa"), call("go_to", id="sofa_a"), call("wait"), call("done", id="sofa_a")],
    [call("find", label="sofa", near="coffee table"), call("go_to", id="sofa_b"), call("wait"), call("wait"),
     call("done", id="sofa_b")],
    [call("go_to", id="sofa_b"), call("wait"), call("done", id="sofa_b")],
    [call("find", label="sofa"), call("find", label="sofa", near="table_1"), call("ask_user", question="which?")],
]


class SingleInstructionIdentical(unittest.TestCase):
    """Round 15 item 3: on single-instruction episodes "committed" gives exactly the output of "instruction"."""

    def test_llm_messages_outcome_and_logs_identical(self):
        for strategy in ("S0", "S1", "S1g"):
            for nav_cls in (FakeNav, DriftNav):
                for script in SINGLE:
                    with self.subTest(strategy=strategy, nav=nav_cls.__name__, script=script[0]):
                        a = run(script, "instruction", nav_cls(pose=(8.0, 7.0, 0.0)), strategy)
                        b = run(script, "committed", nav_cls(pose=(8.0, 7.0, 0.0)), strategy)
                        self.assertEqual(a[0], b[0])                      # outcome
                        self.assertEqual(a[1], b[1])                      # every message sent to the LLM, verbatim
                        self.assertEqual(norm(a[2]), norm(b[2]))          # every log event except the option name
                        self.assertEqual(a[3].arrivals, b[3].arrivals)
                        for (e, d) in b[2]:                               # committed shadow == instruction shadow
                            if e == "find_shadow":
                                self.assertEqual(d["committed"], d["instruction"])

    def test_failed_goal_does_not_move_the_reference(self):
        script = [call("go_to", id="sofa_b"), call("wait"), call("find", label="sofa"), call("ask_user", question="?")]
        a = run(script, "instruction", FakeNav(pose=(8.0, 7.0, 0.0), result="failed"))
        b = run(script, "committed", FakeNav(pose=(8.0, 7.0, 0.0), result="failed"))
        self.assertEqual(a[1], b[1])


class MultiStep(unittest.TestCase):
    SCRIPT = [call("find", label="information desk"), call("go_to", id="desk_1"), call("wait"),
              call("find", label="sofa"), call("ask_user", question="stop")]

    def shown(self, calls, k):
        return [o["id"] for o in json.loads(calls[k][-1]["content"])["objects"]]

    def test_second_find_ranks_from_the_first_arrival(self):
        _, calls, events, ag = run(self.SCRIPT, "committed", instruction="first the desk, then a sofa")
        self.assertEqual(ag.arrivals[0]["how"], "SUCCEEDED")
        self.assertEqual(self.shown(calls, 4)[0], "sofa_b")              # nearest to the desk
        _, calls_i, _, _ = run(self.SCRIPT, "instruction", instruction="first the desk, then a sofa")
        self.assertEqual(self.shown(calls_i, 4)[0], "sofa_a")            # old rule: nearest to the start
        sh = [d for e, d in events if e == "find_shadow"]
        self.assertEqual(sh[0]["committed_pose"], {"x": 8.0, "y": 7.0})   # before the arrival: instruction pose
        goal = [d for e, d in events if e == "goal"][0]["pose"]
        self.assertEqual(sh[1]["committed_pose"], {"x": round(goal["x"], 3), "y": round(goal["y"], 3)})
        self.assertEqual(sh[1]["committed"]["ids"], self.shown(calls, 4))
        self.assertEqual(sh[1]["instruction"]["ids"][0], "sofa_a")

    def test_instruction_and_current_logs_have_no_committed_fields(self):
        for ref in ("instruction", "current"):
            _, _, events, ag = run(self.SCRIPT, ref)
            sh = [d for e, d in events if e == "find_shadow"]
            self.assertTrue(sh)
            self.assertTrue(all("committed" not in d and "committed_pose" not in d for d in sh))

    def test_proximity_arrival_also_commits(self):
        ag = Agent(FakeLLM([], None), SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()),
                   FakeNav(pose=(8.0, 7.0, 0.0)), find_ref="committed")
        ag._ref_pose = (8.0, 7.0)
        ag._commit_ref(2.5, 3.6)
        self.assertEqual(ag._find_ref(9.0, 9.0), (2.5, 3.6))
        ag2 = Agent(FakeLLM([], None), SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()),
                    FakeNav(pose=(8.0, 7.0, 0.0)), find_ref="instruction")
        ag2._ref_pose = (8.0, 7.0)
        ag2._commit_ref(2.5, 3.6)                                        # no effect outside "committed"
        self.assertEqual(ag2._find_ref(9.0, 9.0), (8.0, 7.0))
        src = (Path(__file__).resolve().parents[1] / "navagent/agent.py").read_text()
        self.assertEqual(src.count("self._commit_ref(x, y)"), 3)        # SUCCEEDED, proximity, adopted speculation


class Options(unittest.TestCase):
    def test_manifest_runner_choice_and_default(self):
        ag = Agent(FakeLLM([], None), SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()), FakeNav(),
                   find_ref="committed")
        self.assertEqual(ag.manifest()["find_ref"], "committed")
        with self.assertRaises(ValueError):
            Agent(FakeLLM([], None), SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()), FakeNav(),
                  find_ref="last")
        src = (Path(__file__).resolve().parents[1] / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('choices=("current", "instruction", "committed"), default="current"', src)


if __name__ == "__main__":
    unittest.main()
