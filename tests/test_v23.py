"""v2.3 preparation (user decisions 2026-12-14 round 3; experiments/v2.2/PROPOSAL_v2.3.md):
C2 reset caps in simulated seconds, m1n toolset, answer-id scoring, unstick policy."""
import json
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from navagent import reset as rst  # noqa: E402
from navagent import unstick  # noqa: E402
from navagent.memory import MemoryObject  # noqa: E402
from navagent.occupancy import Grid  # noqa: E402
import scoring  # noqa: E402
from test_navagent import _Clk, _ResetNav, _Sim  # noqa: E402


class _SlowSimNav(_ResetNav):
    """Simulated time runs at ``rate`` x wall time; AMCL and the costmap live on simulated time."""

    def __init__(self, clk, rate=0.5, **kw):
        super().__init__(clk, **kw)
        self.rate = rate

    def sim_now(self):
        return self.c.t * self.rate

    def set_initial_pose(self, x, y, yaw):
        self.sends += 1
        self.sent_at, self.goal = self.sim_now(), (x + self.loc_err, y, yaw)

    def amcl_pose(self):
        if self.sent_at is None or self.sim_now() < self.sent_at + self.loc_after:
            return None
        return (*self.goal, self.std, self.sent_at + self.loc_after)

    def global_costmap_stamp(self):
        return (self.sim_now() // self.period) * self.period


class ResetSimCapTests(unittest.TestCase):
    """PROPOSAL_v2.3 §c: caps in simulated seconds, sub-condition values recorded; default unchanged."""

    def test_wall_cap_cuts_costmap_at_half_rate_sim_cap_does_not(self):
        c = _Clk()
        r = rst.converge_reset(_SlowSimNav(c, rate=0.5, period=1.0), _Sim(), 0, 0, 0, clock=c, sleep=c.sleep)["reset_wait"]
        self.assertFalse(r["costmap_ok"])            # 2 s wall = 1 s sim: the next global update can be missed
        c = _Clk()
        r = rst.converge_reset(_SlowSimNav(c, rate=0.5, period=1.0), _Sim(), 0, 0, 0, clock=c, sleep=c.sleep,
                               cap_clock="sim")["reset_wait"]
        self.assertTrue(r["costmap_ok"])
        self.assertEqual(r["cap_clock"], "sim")
        self.assertAlmostEqual(r["sim_rate"], 0.5, places=2)

    def test_localise_cap_is_simulated_seconds_and_values_are_recorded(self):
        c = _Clk()
        r = rst.converge_reset(_SlowSimNav(c, rate=0.5, loc_err=0.2), _Sim(), 1.0, 2.0, 90, clock=c, sleep=c.sleep,
                               cap_clock="sim")["reset_wait"]
        self.assertFalse(r["localise_ok"])
        self.assertAlmostEqual(r["localise_sim_s"], rst.CAP_SIM["localise"], delta=0.06)
        self.assertAlmostEqual(r["localise_s"], rst.CAP_SIM["localise"] / 0.5, delta=0.11)
        last = r["localise_last"]
        self.assertAlmostEqual(last["pos_err_m"], 0.2, places=3)     # the failing sub-condition is visible
        self.assertLessEqual(last["yaw_err_deg"], 0.01)
        self.assertIn("stamp_minus_send_s", last)
        self.assertIn("std_xy", last)

    def test_default_record_has_no_new_fields(self):
        c = _Clk()
        r = rst.converge_reset(_ResetNav(c), _Sim(), 0, 0, 0, clock=c, sleep=c.sleep)["reset_wait"]
        self.assertEqual(set(r), {"mode", "criteria", "stop_s", "stop_ok", "localise_s", "localise_ok",
                                  "initial_pose_sends", "costmap_s", "costmap_ok", "total_s"})

    def test_unknown_cap_clock_rejected(self):
        with self.assertRaises(ValueError):
            rst.converge_reset(_ResetNav(_Clk()), _Sim(), 0, 0, 0, cap_clock="cpu")


class AnswerIdScoringTests(unittest.TestCase):
    """PROPOSAL_v2.3 §b: answer-id rule; tasks without answers keep the class rule."""
    TRUTH = [MemoryObject("sofa_a", "sofa", (0, 0, 1, 1), "truth"), MemoryObject("sofa_b", "sofa", (5, 0, 6, 1), "truth")]

    def test_class_rule_unchanged(self):
        t = {"id": "x", "target_class": "sofa"}
        r = scoring.score(t, self.TRUTH, "DONE", "sofa_b", 1.5, 0.5, 1.0)   # done on the far one, standing at a
        self.assertEqual((r["rule"], r["success"]), ("class", True))
        self.assertEqual([o.id for o in scoring.targets(t, self.TRUTH)], ["sofa_a", "sofa_b"])

    def test_answer_rule_needs_the_chosen_id_in_answers(self):
        t = {"id": "n", "target_class": "sofa", "answers": ["sofa_b"]}
        wrong = scoring.score(t, self.TRUTH, "DONE", "sofa_a", 1.5, 0.5, 1.0)  # next to a non-answer sofa
        self.assertFalse(wrong["success"])
        self.assertFalse(wrong["chosen_in_answers"])
        self.assertAlmostEqual(wrong["final_dist_m"], 3.5)                    # measured to the nearest answer
        ok = scoring.score(t, self.TRUTH, "DONE", "sofa_b", 4.5, 0.5, 1.0)
        self.assertTrue(ok["success"])
        far = scoring.score(t, self.TRUTH, "DONE", "sofa_b", 3.0, 0.5, 1.0)
        self.assertFalse(far["success"])                                     # right id, outside the radius
        self.assertFalse(scoring.score(t, self.TRUTH, "GAVE_UP", "sofa_b", 4.5, 0.5, 1.0)["success"])

    def test_unknown_answer_id_is_an_error(self):
        with self.assertRaises(ValueError):
            scoring.targets({"id": "n", "answers": ["nope"]}, self.TRUTH)

    def test_tasks_nk_file(self):
        spec = json.loads((ROOT / "experiments/tasks/tasks_nk.json").read_text())
        # Round 11 (user decision 2026-12-15, item 1): 0.3.0 retires N2 by the CONDITIONS.md N2 rule (Plant10 0/3 under
        # P2 + retry 2); it is kept under "retired", not run. Formal N/K set = N1, N3, N4, K1.
        self.assertEqual(spec["version"], "0.3.0")
        self.assertEqual(spec["defaults"]["memory_version"], "v2.1")
        self.assertEqual([t["id"] for t in spec["tasks"]], ["N1", "N3", "N4", "K1"])
        self.assertTrue(all(t["answers"] for t in spec["tasks"]))
        self.assertEqual([t["id"] for t in spec["tasks"] if t.get("report_separately")], [])
        self.assertEqual([r["task"]["id"] for r in spec["retired"]], ["N2"])
        self.assertEqual(spec["retired"][0]["reason"], "接近點物理上不可達,v1.5 純導航複查")
        dev = json.loads((ROOT / "experiments/nav2_agent/tasks_m3.json").read_text())
        dev_instr = {t["instruction"] for t in dev["tasks"]}
        self.assertFalse(dev_instr & {t["instruction"] for t in spec["tasks"]})   # not in the development set

    def test_runner_uses_scoring_only_for_answer_tasks(self):
        src = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('if task.get("answers"):   # answer-id rule', src)
        self.assertIn("targets = scoring.targets(task, truth)", src)
        self.assertIn("answer ids are defined on memory", src)
        self.assertIn('task files with \\"answers\\" are not supported',
                      (ROOT / "experiments/nav2_agent/run_seq_baseline.py").read_text())


def _grid(lethal_cells, w=60, h=60, res=0.05, origin=(-1.5, -1.5)):
    data = [0] * (w * h)
    for c, r in lethal_cells:
        data[r * w + c] = 100
    return Grid(w, h, res, origin, data)


class UnstickPolicyTests(unittest.TestCase):
    """PROPOSAL_v2.3 §d option a + fallback (user decision 2026-12-14 round 3): only costmap and estimated pose."""

    def test_trigger_is_lethal_inside_padded_footprint(self):
        g = _grid([])
        self.assertEqual(unstick.footprint_lethal(g, (0.0, 0.0, 0.0)), 0)
        self.assertFalse(unstick.triggered(g, (0.0, 0.0, 0.0)))
        c, r = g.cell(0.6, 0.0)                     # 0.6 m ahead: beyond the padded front edge 0.14 + 0.25
        g = _grid([(c, r)])
        self.assertFalse(unstick.triggered(g, (0.0, 0.0, 0.0)))
        self.assertTrue(unstick.triggered(g, (0.0, 0.0, math.pi)))   # turned around: 0.6 m behind, rear edge 0.857
        c, r = g.cell(0.3, 0.0)
        self.assertEqual(unstick.footprint_lethal(_grid([(c, r)]), (0.0, 0.0, 0.0)), 1)

    def test_next_step_sequence(self):
        c, r = _grid([]).cell(0.3, 0.0)
        g = _grid([(c, r)])
        p = (0.0, 0.0, 0.0)
        self.assertEqual(unstick.next_step(g, p, []), unstick.STEPS[0])
        self.assertIsNone(unstick.next_step(g, p, [{"completed": True}]))
        self.assertEqual(unstick.next_step(g, p, [{"completed": False}]), unstick.STEPS[1])
        self.assertEqual(unstick.next_step(_grid([]), p, [{"completed": False}]), unstick.STEPS[1])  # outcome only
        self.assertIsNone(unstick.next_step(g, p, [{"completed": False}, {"completed": False}]))
        self.assertIsNone(unstick.next_step(_grid([]), p, []))          # free start: goal sent at once
        self.assertIsNone(unstick.next_step(None, p, []))
        self.assertIsNone(unstick.next_step(g, None, []))

    def test_policy_reads_no_truth(self):
        src = (ROOT / "navagent/unstick.py").read_text()
        for word in ("gt(", "truth", "sim."):
            self.assertNotIn(word, src.split('"""', 2)[2])

    def test_default_backend_path_unchanged(self):
        src = (ROOT / "navagent/ros_backend.py").read_text()
        self.assertIn("self.unstick = False", src)
        self.assertIn("if not self.unstick:\n            self._send(goal, seq, rec, fb)\n            return", src)
        self.assertIn('if getattr(self.nav, "unstick", False):', (ROOT / "navagent/agent.py").read_text())

    def test_summarize_trigger_and_completion(self):
        """Round 4 decision 2: each goal's unstick record says triggered / completed (speed, cost kept)."""
        base = {"goal_index": 0, "speed_at_request": [0.4, 0.1], "cost_at_request": 99}
        r0 = unstick.summarize({**base, "steps": []})
        self.assertEqual((r0["triggered"], r0["completed"], r0["n_backups"]), (False, None, 0))
        r1 = unstick.summarize({**base, "steps": [{"completed": True}]})
        self.assertEqual((r1["triggered"], r1["completed"]), (True, True))
        r2 = unstick.summarize({**base, "steps": [{"completed": False}, {"completed": True}]})
        self.assertEqual((r2["completed"], r2["n_backups"], r2["speed_at_request"]), (False, 2, [0.4, 0.1]))

    def test_agent_logs_every_goal_record(self):
        """Round 4 decision 2: the unstick event lists every goal, not only those with a BackUp."""
        src = (ROOT / "navagent/agent.py").read_text()
        self.assertIn('if r["goal_index"] >= goals0]', src)
        self.assertIn('"speed_at_request"', (ROOT / "navagent/ros_backend.py").read_text())


from navagent import agent as ag  # noqa: E402
from navagent.goals import GoalValidator  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402
from test_navagent import DESK, SOFA, SOFA_FAR, FakeLLM, FakeNav, open_room  # noqa: E402


SOFA_N = MemoryObject("sofa_n", "sofa", (3.5, 2.0, 4.5, 3.0))   # 0.5 m from DESK's box


def _agent(toolset):
    return ag.Agent(FakeLLM([], FakeNav()), SemanticMemory([SOFA, SOFA_FAR, SOFA_N, DESK], "test"),
                    GoalValidator(open_room()), FakeNav(), toolset=toolset)


class M1nToolsetTests(unittest.TestCase):
    """PROPOSAL_v2.3 §a (user decision 2026-12-14 round 3): m1 + find.near, version 0.2.0; m1 unchanged."""

    def test_prompt_differs_from_m1_only_in_the_find_line(self):
        a, b = ag.SYSTEM.splitlines(), ag.SYSTEM_M1N.splitlines()
        self.assertEqual(len(a), len(b))
        diff = [(x, y) for x, y in zip(a, b) if x != y]
        self.assertEqual(len(diff), 1)
        self.assertTrue(diff[0][1].startswith('- find {"label": "<one of known_labels>", "near":'))
        self.assertIn("within 2.5 m", diff[0][1])
        self.assertEqual(ag.NEAR_M, 2.5)

    def test_m1_prompt_and_version_unchanged(self):
        import hashlib
        self.assertEqual(hashlib.sha256(ag.SYSTEM.encode()).hexdigest()[:8], "17c9d75d")   # CONDITIONS.md
        m = _agent("m1").manifest()
        self.assertEqual((m["version"], m["toolset"]), ("0.1.0", "m1"))
        self.assertEqual(m["result_format_sha256"][:8], "9988b606")

    def test_m1n_manifest(self):
        m = _agent("m1n").manifest()
        self.assertEqual((m["version"], m["toolset"]), ("0.3.0", "m1n"))   # 0.2.0 -> 0.3.0: round 5 prompt example
        self.assertEqual(ag.TOOLS, _agent("m1n").tools)                    # no verify / explore

    def test_m1n_find_line_has_standard_format_example_with_near(self):
        """User decision 2026-12-14 round 5 (Gate 1 item 1): the m1n find line shows one standard-format reply with
        "near"; the example's relation (cabinet / water cooler) is in no Gate 1 or formal instruction."""
        import json, re
        line = [x for x in ag.SYSTEM_M1N.splitlines() if x.startswith("- find ")][0]
        ex = json.loads(re.search(r"Example reply: (\{.*\})$", line).group(1))
        self.assertEqual(ex["tool"], "find")
        self.assertEqual(ex["args"], {"label": "cabinet", "near": "water cooler"})
        self.assertIn("note", ex)

    def test_near_filters_in_m1n_not_in_m1(self):
        ref = (0.0, 0.0)
        res_n, _ = _agent("m1n")._find({"label": "sofa", "near": DESK.id}, ref)
        res_1, _ = _agent("m1")._find({"label": "sofa", "near": DESK.id}, ref)
        self.assertEqual({o["id"] for o in res_1["objects"]}, {SOFA.id, SOFA_FAR.id, SOFA_N.id})   # m1 ignores near
        self.assertEqual([o["id"] for o in res_n["objects"]], [SOFA_N.id])
        o = res_n["objects"][0]
        # format F2 (user decision 2026-12-14 round 4): with near, no distance_m; no m3 fields
        self.assertEqual(set(o), {"id", "label", f"distance_from_{DESK.id}_m"})

    def test_find_shadow_with_near_f2_does_not_raise(self):
        """Round 12 fix (2026-12-15; v2.3 formal round stopped on the first N/K find): with near (F2) the objects carry
        distance_from_<ref>_m and no distance_m; the find_shadow log reads that field instead of raising KeyError."""
        events = []
        a = ag.Agent(FakeLLM([], FakeNav()), SemanticMemory([SOFA, SOFA_FAR, SOFA_N, DESK], "test"),
                     GoalValidator(open_room()), FakeNav(), toolset="m1n", log=lambda e, **d: events.append((e, d)))
        res = a.execute({"tool": "find", "args": {"label": "sofa", "near": DESK.id}})
        self.assertEqual([o["id"] for o in res["objects"]], [SOFA_N.id])
        sh = [d for e, d in events if e == "find_shadow"][0]
        key = f"distance_from_{DESK.id}_m"
        self.assertEqual(sh["instruction"]["distance_m"], [res["objects"][0][key]])
        self.assertEqual(sh["instruction"]["min_displayed"], [SOFA_N.id])
        self.assertEqual(ag._shadow({"objects": [{"id": "x", "label": "sofa", "distance_from_d_m": 0.5},
                                                 {"id": "y", "label": "sofa", "distance_from_d_m": 0.5}]})["min_displayed"],
                         ["x", "y"])

    def test_m1n_f2_only_with_near_and_only_m1n(self):
        """Round 4 decision 1 (F2): without near m1n keeps distance_m; m3 keeps distance_m with near."""
        ref = (0.0, 0.0)
        res, _ = _agent("m1n")._find({"label": "sofa"}, ref)
        self.assertTrue(all("distance_m" in o for o in res["objects"]))
        a3 = _agent("m1n")
        a3.toolset = "m3"
        res3, _ = a3._find({"label": "sofa", "near": DESK.id}, ref)
        self.assertTrue(all("distance_m" in o for o in res3["objects"]))

    def test_manifest_toolset_name_and_prompt_sha(self):
        """Round 4 decision 4: manifest records the toolset name and the prompt SHA separately."""
        import hashlib
        for ts, prompt in (("m1", ag.SYSTEM), ("m1n", ag.SYSTEM_M1N)):
            m = _agent(ts).manifest()
            self.assertEqual(m["toolset_name"], ts)
            self.assertEqual(m["prompt_sha256"], hashlib.sha256(prompt.encode()).hexdigest())
        self.assertNotEqual(_agent("m1").manifest()["prompt_sha256"], _agent("m1n").manifest()["prompt_sha256"])

if __name__ == "__main__":
    unittest.main()
