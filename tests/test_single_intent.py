"""Single-intent mode (v2.5, round 18, user approval 2026-12-17; PROPOSAL_single_intent.md section 2).
Default mode "multi" must be unchanged; fake LLM and fake navigation only."""
from __future__ import annotations

import hashlib
import json
import unittest

from navagent import agent as AG
from navagent.agent import Agent, ContractError, parse_intent
from navagent.goals import GoalValidator
from navagent.memory import MemoryObject, SemanticMemory
from tests.test_navagent import FakeLLM, FakeNav, call, open_room

DESK = MemoryObject("desk_1", "information desk", (2.0, 2.0, 3.0, 3.0))
SOFA_START = MemoryObject("sofa_a", "sofa", (7.0, 7.5, 8.0, 8.0))
SOFA_DESK = MemoryObject("sofa_b", "sofa", (2.0, 4.0, 3.0, 4.5))
TABLE = MemoryObject("table_1", "coffee table", (2.0, 5.0, 2.5, 5.5))
OBJECTS = [DESK, SOFA_START, SOFA_DESK, TABLE]
LABELS = ["coffee table", "information desk", "sofa"]


def intent(*steps, why=None):
    return {"steps": [{"class": c, "relation": None if r is None else {"type": "near", "ref": r}} for c, r in steps],
            "unanswerable": why}


def run(replies, nav=None, mode="single-intent", strategy="S0", instruction="go to the sofa", **kw):
    nav = nav or FakeNav(pose=(8.0, 7.0, 0.0))
    llm = FakeLLM(list(replies), nav)
    events = []
    ag = Agent(llm, SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()), nav,
               log=lambda e, **d: events.append((e, d)), toolset="m1n", strategy=strategy, find_ref="committed",
               mode=mode, **kw)
    return ag.run(instruction), llm, events, ag, nav


class MultiUnchanged(unittest.TestCase):
    def test_m1n_prompt_unchanged(self):
        self.assertEqual(hashlib.sha256(AG.SYSTEM_M1N.encode()).hexdigest()[:16], "3546c93d2e23beff")

    def test_default_mode_same_messages_events_manifest(self):
        script = [call("find", label="sofa"), call("go_to", id="sofa_a"), call("wait"), call("done", id="sofa_a")]
        nav_a, nav_b = FakeNav(pose=(8.0, 7.0, 0.0)), FakeNav(pose=(8.0, 7.0, 0.0))
        la, lb, ea, eb = FakeLLM(list(script), nav_a), FakeLLM(list(script), nav_b), [], []
        mk = lambda llm, nav, ev, **kw: Agent(llm, SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()),
                                              nav, log=lambda e, **d: ev.append((e, d)), toolset="m1n",
                                              find_ref="committed", **kw)
        a, b = mk(la, nav_a, ea), mk(lb, nav_b, eb, mode="multi")
        self.assertEqual(a.run("go to the sofa"), b.run("go to the sofa"))
        self.assertEqual(la.calls, lb.calls)
        strip = lambda ev: [(e, {k: v for k, v in d.items() if not k.startswith("t_") and k not in ("sim_t", "memory_age_s")})
                            for e, d in ev]
        self.assertEqual(strip(ea), strip(eb))
        self.assertEqual(a.manifest(), b.manifest())
        self.assertNotIn("mode", a.manifest())
        self.assertNotIn("single_intent", a.manifest())

    def test_bad_options(self):
        for kw in ({"mode": "x"}, {"mode": "single-intent", "find_ref": "current"}):
            with self.assertRaises(ValueError):
                Agent(FakeLLM([]), SemanticMemory(list(OBJECTS), "test"), GoalValidator(open_room()), FakeNav(),
                      toolset="m1n", **{"find_ref": "committed", **kw})


class ParseIntent(unittest.TestCase):
    def test_valid(self):
        got = parse_intent(json.dumps(intent(("Sofa", "Coffee Table"))), LABELS)
        self.assertEqual(got, intent(("sofa", "coffee table")))
        self.assertEqual(parse_intent('{"steps": [{"class": "sofa"}]}', LABELS), intent(("sofa", None)))
        self.assertEqual(parse_intent('{"steps": [], "unanswerable": "no printer"}', LABELS),
                         {"steps": [], "unanswerable": "no printer"})

    def test_invalid(self):
        bad = ["nope", "[]", '{"tool": "find"}', '{"steps": []}', '{"steps": [{"class": "printer"}]}',
               json.dumps(intent(("sofa", "printer"))), json.dumps(intent(*[("sofa", None)] * 4)),
               '{"steps": [{"class": "sofa", "relation": {"type": "behind", "ref": "sofa"}}]}',
               '{"steps": [{"class": "sofa", "x": 1}]}', '{"steps": [{"class": "sofa"}], "unanswerable": "x"}',
               '{"steps": [{"class": "sofa"}], "unanswerable": NaN}']
        for t in bad:
            with self.subTest(t=t), self.assertRaises(ContractError):
                parse_intent(t, LABELS)


class ParseIntentMissingSteps(unittest.TestCase):
    """si 1.1.0 (round 21, user approval 2026-12-18): unanswerable text without a steps key is a refusal."""

    def test_unanswerable_only_is_refusal(self):
        self.assertEqual(parse_intent('{"unanswerable": " desk is on another floor "}', LABELS),
                         {"steps": [], "unanswerable": "desk is on another floor"})

    def test_still_invalid_without_text_or_with_other_keys(self):
        for t in ('{"unanswerable": ""}', '{"unanswerable": null}', '{"unanswerable": true}', '{}',
                  '{"unanswerable": "x", "note": "y"}', '{"unanswerable": "x", "steps": null}'):
            with self.subTest(t=t), self.assertRaises(ContractError):
                parse_intent(t, LABELS)

    def test_episode_ends_not_found_without_driving(self):
        """The refusal takes the same path as {"steps": [], "unanswerable": ...}: NOT_FOUND, no goal, no fallback."""
        out, llm, events, ag, nav = run([{"unanswerable": "the second floor is not in memory"}])
        self.assertEqual(out["status"], "NOT_FOUND")
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(nav.goals, [])
        self.assertFalse([d for e, d in events if e == "si_fallback"])


class SingleIntent(unittest.TestCase):
    def test_one_call_one_step(self):
        out, llm, events, ag, nav = run([intent(("sofa", None))])
        self.assertEqual(out, {"status": "DONE", "turns": 1, "call": {"tool": "done", "args": {"id": "sofa_a"}}})
        self.assertEqual(len(llm.calls), 1)
        self.assertEqual(llm.calls[0][0]["content"], AG.SYSTEM_SI)
        self.assertEqual([d["call"]["tool"] for e, d in events if e == "si_step"], ["find", "go_to", "wait", "done"])
        self.assertEqual(len(nav.goals), 1)
        m = ag.manifest()
        self.assertEqual(m["mode"], "single-intent")
        self.assertEqual(m["single_intent"]["version"], "1.1.0")
        self.assertEqual(m["single_intent"]["prompt_sha256"], hashlib.sha256(AG.SYSTEM_SI.encode()).hexdigest())

    def test_two_steps_second_find_from_arrival(self):
        out, llm, events, ag, nav = run([intent(("information desk", None), ("sofa", None))],
                                        instruction="first the desk, then a sofa")
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["call"]["args"]["id"], "sofa_b")      # nearest to the desk, not to the start (sofa_a)
        self.assertEqual(len(nav.goals), 2)

    def test_relation_uses_near(self):
        out, _, events, _, _ = run([intent(("sofa", "coffee table"))])
        finds = [d for e, d in events if e == "si_step" and d["call"]["tool"] == "find"]
        self.assertEqual(finds[0]["call"]["args"], {"label": "sofa", "near": "coffee table"})
        self.assertEqual(out["call"]["args"]["id"], "sofa_b")

    def test_unanswerable_no_driving(self):
        out, llm, _, _, nav = run([intent(why="not a place")], strategy="S1")
        self.assertEqual(out["status"], "NOT_FOUND")
        self.assertEqual(len(llm.calls), 1)
        self.assertLessEqual(len(nav.goals), 1)                  # at most the speculative goal, canceled
        self.assertGreaterEqual(nav.cancels, 1)

    def test_invalid_falls_back_to_multi(self):
        out, llm, events, _, _ = run(["not json", call("find", label="sofa"), call("go_to", id="sofa_a"), call("wait"),
                                      call("done", id="sofa_a")])
        self.assertEqual(out["status"], "DONE")
        self.assertEqual(out["fallback"], "F-INVALID")
        self.assertEqual(out["turns"], 5)
        self.assertEqual(llm.calls[1][0]["content"], AG.SYSTEM_M1N)
        obs = json.loads(llm.calls[1][1]["content"])
        self.assertEqual(obs["single_intent"]["failure"], "F-INVALID")

    def test_notfound_falls_back(self):
        far = MemoryObject("box_1", "coffee table", (30.0, 30.0, 31.0, 31.0))
        nav = FakeNav(pose=(8.0, 7.0, 0.0))
        llm = FakeLLM([intent(("information desk", "coffee table")), call("give_up", reason="x")], nav)
        events = []
        ag = Agent(llm, SemanticMemory([DESK, far], "test"), GoalValidator(open_room(w=400, h=400)), nav,
                   log=lambda e, **d: events.append((e, d)), toolset="m1n", find_ref="committed", mode="single-intent")
        out = ag.run("the desk by the coffee table")
        self.assertEqual((out["status"], out["fallback"]), ("GAVE_UP", "F-NOTFOUND"))
        self.assertEqual(nav.goals, [])

    def test_failed_drive_falls_back_with_excluded(self):
        out, llm, events, _, _ = run([intent(("sofa", None)), call("give_up", reason="x")],
                                     nav=FakeNav(pose=(8.0, 7.0, 0.0), result="failed"))
        self.assertEqual(out["fallback"], "F-STUCK")
        obs = json.loads(llm.calls[1][1]["content"])
        self.assertEqual(obs["single_intent"]["excluded_ids"], ["sofa_a"])
        self.assertEqual([d["code"] for e, d in events if e == "si_fallback"], ["F-STUCK"])

    def test_speculation_adopted(self):
        out, _, events, _, nav = run([intent(("sofa", None))], strategy="S1")
        self.assertEqual(out["status"], "DONE")
        self.assertTrue(any(e == "spec_adopted" for e, _ in events))
        self.assertEqual(len(nav.goals), 1)


if __name__ == "__main__":
    unittest.main()
