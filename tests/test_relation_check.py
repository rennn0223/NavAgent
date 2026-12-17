"""Check (b) (round 16, user decision 2026-12-16): relation word list and the --relation-check option (default off).

The word list may come only from the relation instructions of the development set (tasks_m3.json l2-*) and of Gate 1
(relations_v2.json); a find without near under a relation instruction gets the fixed correction once per episode.
Fake LLM and fake navigation only."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from navagent import rules
from navagent.agent import RELATION_CHECK_RESULT, Agent
from navagent.goals import GoalValidator
from navagent.memory import SemanticMemory
from tests.test_find_ref_committed import OBJECTS, norm
from tests.test_navagent import FakeLLM, FakeNav, call, open_room

ROOT = Path(__file__).resolve().parents[1]
REL = "go to the sofa next to the coffee table"


def run(script, relation_check, instruction=REL, toolset="m1n", strategy="S0"):
    nav = FakeNav(pose=(8.0, 7.0, 0.0))
    llm = FakeLLM(list(script), nav)
    events = []
    ag = Agent(llm, SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()), nav,
               log=lambda e, **d: events.append((e, d)), toolset=toolset, strategy=strategy,
               relation_check=relation_check)
    return ag.run(instruction), llm.calls, events, ag


class WordList(unittest.TestCase):
    def test_every_word_comes_from_dev_or_gate1_relation_instructions(self):
        dev = [t["instruction"] for t in json.loads((ROOT / "experiments/nav2_agent/tasks_m3.json").read_text())["tasks"]
               if t["id"].startswith("l2-")]
        g1 = [t["instruction"] for t in json.loads((ROOT / "experiments/gate1/relations_v2.json").read_text())["tasks"]]
        src = " | ".join(dev + g1).lower()
        for w in rules.RELATION_WORDS_ZH + rules.RELATION_WORDS_EN:
            self.assertIn(w, src, w)

    def test_every_source_instruction_is_detected(self):
        dev = [t["instruction"] for t in json.loads((ROOT / "experiments/nav2_agent/tasks_m3.json").read_text())["tasks"]
               if t["id"].startswith("l2-")]
        g1 = [t["instruction"] for t in json.loads((ROOT / "experiments/gate1/relations_v2.json").read_text())["tasks"]]
        for s in dev + g1:
            self.assertTrue(rules.relation_words(s), s)

    def test_not_detected_on_v23_main_tasks(self):
        """sofa-behind's 那邊 and the other non-relation instructions are not relation words here (PROPOSAL_checks)."""
        keep = {"sofa-behind", "reception-from-c2", "sofa-from-c2", "sofa-from-c3", "info-desk"}
        for t in json.loads((ROOT / "experiments/nav2_agent/tasks_m1.json").read_text())["tasks"]:
            if t["id"] in keep:
                self.assertEqual(rules.relation_words(t["instruction"]), [], t["instruction"])

    def test_english_whole_words(self):
        self.assertEqual(rules.relation_words("Go to the nearest sofa."), [])
        self.assertEqual(rules.relation_words("the plant near the desk"), ["near"])


class Option(unittest.TestCase):
    def test_default_off_identical_and_no_manifest_key(self):
        script = [call("find", label="sofa"), call("go_to", id="sofa_a"), call("wait"), call("done", id="sofa_a")]
        a = run(script, False)
        b = run(script, False)
        self.assertEqual(a[0], b[0])
        self.assertEqual(norm(a[2]), norm(b[2]))
        self.assertNotIn("relation_check", a[3].manifest())
        self.assertFalse(any(e == "relation_check" for e, _ in a[2]))

    def test_blocks_first_find_without_near_once(self):
        script = [call("find", label="sofa"), call("find", label="sofa"), call("go_to", id="sofa_a"), call("wait"),
                  call("done", id="sofa_a")]
        out, calls, events, ag = run(script, True)
        turns = [d for e, d in events if e == "turn"]
        self.assertEqual(turns[0]["result"], RELATION_CHECK_RESULT)
        self.assertIn("objects", turns[1]["result"])          # second find runs normally (once per episode)
        self.assertEqual([d["words"] for e, d in events if e == "relation_check"], [["next to"]])
        self.assertIn("relation_check", ag.manifest())

    def test_find_with_near_not_blocked(self):
        script = [call("find", label="sofa", near="coffee table"), call("go_to", id="sofa_b"), call("wait"),
                  call("wait"), call("done", id="sofa_b")]
        out, calls, events, _ = run(script, True)
        self.assertFalse(any(e == "relation_check" for e, _ in events))
        self.assertIn("objects", [d for e, d in events if e == "turn"][0]["result"])

    def test_non_relation_instruction_not_blocked_and_identical_to_off(self):
        script = [call("find", label="sofa"), call("go_to", id="sofa_a"), call("wait"), call("done", id="sofa_a")]
        on = run(script, True, instruction="go to the sofa")
        off = run(script, False, instruction="go to the sofa")
        self.assertEqual(on[0], off[0])
        self.assertEqual(norm(on[2]), norm(off[2]))

    def test_m1_rejected(self):
        with self.assertRaises(ValueError):
            run([], True, toolset="m1")

    def test_block_resets_per_episode(self):
        nav = FakeNav(pose=(8.0, 7.0, 0.0))
        script = [call("find", label="sofa"), call("ask_user", question="?"),
                  call("find", label="sofa"), call("ask_user", question="?")]
        llm = FakeLLM(script, nav)
        events = []
        ag = Agent(llm, SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()), nav,
                   log=lambda e, **d: events.append((e, d)), toolset="m1n", relation_check=True)
        ag.run(REL)
        ag.run(REL)
        self.assertEqual(sum(e == "relation_check" for e, _ in events), 2)


if __name__ == "__main__":
    unittest.main()
