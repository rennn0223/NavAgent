"""Round 9 (user decision 2026-12-15): approach order variant P (--approach-sort path) and the NO_VALID_PATH approach
retry (--approach-retry N). Both off by default; the default behaviour must not change. Fake LLM / navigation only."""
from __future__ import annotations

import math
import unittest
from pathlib import Path

from navagent.agent import Agent
from navagent.goals import APPROACH_SORTS, NO_VALID_PATH, STANDOFF, GoalValidator, path_lengths
from navagent.occupancy import Grid
from navagent.memory import MemoryObject, SemanticMemory
from tests.test_navagent import FakeLLM, FakeNav, call, open_room

ROOT = Path(__file__).resolve().parents[1]
BOX = MemoryObject("box_1", "box", (4.0, 4.0, 6.0, 6.0))


class SeqNav(FakeNav):
    """Goal i ends with results[i] (default: the last entry); a failure carries a new error dict with codes[i]."""

    def __init__(self, results, codes=None, pose=(1.0, 5.0, 0.0), last_error=None):
        super().__init__(pose=pose)
        self.results, self.codes, self._err = list(results), list(codes or []), last_error

    def navigate(self, pose):
        super().navigate(pose)
        i = min(len(self.goals) - 1, len(self.results) - 1)
        self.result = self.results[i]
        self._code = self.codes[min(i, len(self.codes) - 1)] if self.codes else None

    def wait_result(self, timeout_s):
        was = self.state
        st = super().wait_result(timeout_s)
        if st == "failed" and was == "active" and self._code is not None:
            self._err = {"code": self._code, "msg": ""}
        return st

    def last_error(self):
        return self._err


def agent_for(nav, retry=0, sort="ring", replies=None):
    events = []
    replies = replies or [call("go_to", id="box_1"), call("wait"), call("stop")]
    llm = FakeLLM(replies, nav)
    a = Agent(llm, SemanticMemory([BOX], "test"), GoalValidator(open_room(), sort=sort), nav,
              log=lambda e, **d: events.append((e, d)), approach_retry=retry)
    return a, events


class ApproachSortTests(unittest.TestCase):
    def test_default_sort_is_ring(self):
        """Round 9 B: the default order stays ring -> path -> cost (user decision 2026-12-12)."""
        self.assertEqual(GoalValidator(open_room()).sort, "ring")
        self.assertEqual(APPROACH_SORTS, ("ring", "path", "path-binned"))

    def test_unknown_sort_rejected(self):
        with self.assertRaises(ValueError):
            GoalValidator(open_room(), sort="cost")

    def test_ring_picks_inner_ring_path_picks_nearest_to_robot(self):
        """Round 9 B, variant P: path length first, ring second; candidates stay STANDOFF (0.30-0.50 m) from the box."""
        robot = (1.0, 5.0)
        ring = GoalValidator(open_room()).approach(BOX, robot)
        path = GoalValidator(open_room(), sort="path").approach(BOX, robot)
        self.assertLess(BOX.dist(ring.x, ring.y), 0.4)
        self.assertGreater(BOX.dist(path.x, path.y), 0.4)
        for p in (ring, path):
            self.assertTrue(STANDOFF[0] <= BOX.dist(p.x, p.y) <= STANDOFF[1])
        self.assertLess(math.hypot(path.x - robot[0], path.y - robot[1]), math.hypot(ring.x - robot[0], ring.y - robot[1]))


    def test_path_binned_keeps_ring_order_inside_one_metre_bin(self):
        """Round 10, variant P2: path lengths in the same 1 m bin -> ring decides (here: like ring, unlike P)."""
        robot = (1.0, 5.0)
        ring = GoalValidator(open_room()).approach(BOX, robot)
        p = GoalValidator(open_room(), sort="path").approach(BOX, robot)
        p2 = GoalValidator(open_room(), sort="path-binned").approach(BOX, robot)
        self.assertEqual((p2.x, p2.y), (ring.x, ring.y))
        self.assertNotEqual((p2.x, p2.y), (p.x, p.y))

    def test_path_binned_prefers_shorter_bin_over_inner_ring(self):
        """Round 10, variant P2: a candidate whose path is in a shorter 1 m bin wins over an inner-ring candidate
        that needs a detour (ring order would take the detour)."""
        room = open_room()
        cm_data = [99 if 3.6 <= (c + 0.5) * room.res <= 3.8 and 3.0 <= (r + 0.5) * room.res <= 7.0 else v
                   for r in range(room.h) for c in range(room.w) for v in [room.data[r * room.w + c]]]
        cm = Grid(room.w, room.h, room.res, (0.0, 0.0), cm_data)
        robot = (1.0, 5.0)
        ring = GoalValidator(room, costmap_fn=lambda: cm).approach(BOX, robot)
        p2 = GoalValidator(room, costmap_fn=lambda: cm, sort="path-binned").approach(BOX, robot)
        self.assertLess(p2.x, 3.6)                       # near (west) side, outside the strip
        self.assertGreater(BOX.dist(p2.x, p2.y), 0.4)
        self.assertGreater(ring.x, 3.8)                  # ring 0.3 only exists past the detour
        lens = path_lengths(cm, robot, [(ring.x, ring.y), (p2.x, p2.y)])
        self.assertGreaterEqual(math.floor(lens[0]), math.floor(lens[1]) + 1)


class ApproachRetryTests(unittest.TestCase):
    def test_off_by_default_reports_the_failure(self):
        """Round 9 B: approach_retry defaults to 0; a 208 failure reaches the LLM as before, one goal only."""
        nav = SeqNav(["failed", "succeeded"], [NO_VALID_PATH])
        a, ev = agent_for(nav)
        self.assertEqual(a.approach_retry, 0)
        self.assertEqual(a.execute(call("go_to", id="box_1"))["status"], "driving")
        self.assertEqual(a.execute(call("wait"))["drive"], "failed")
        self.assertEqual(len(nav.goals), 1)
        self.assertFalse([e for e in ev if e[0] == "approach_retry"])

    def test_retry_on_no_valid_path_excludes_failed_pose_and_logs(self):
        """Round 9 B: on 208 a new pose from the current costmap/estimated pose, >= 0.5 m from the failed one;
        the LLM only sees the final result; approach_retry logs reason, old and new pose."""
        nav = SeqNav(["failed", "succeeded"], [NO_VALID_PATH, None])
        a, ev = agent_for(nav, retry=2)
        a.execute(call("go_to", id="box_1"))
        self.assertEqual(a.execute(call("wait"))["drive"], "succeeded")
        self.assertEqual(len(nav.goals), 2)
        g0, g1 = nav.goals
        self.assertGreaterEqual(math.hypot(g0.x - g1.x, g0.y - g1.y), 0.5)
        r = [d for e, d in ev if e == "approach_retry"]
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["reason"], NO_VALID_PATH)
        self.assertEqual((r[0]["old"]["x"], r[0]["new"]["x"]), (g0.x, g1.x))
        self.assertEqual(r[0]["attempt"], 1)

    def test_retry_limit_then_failure_reported(self):
        """Round 9 B: at most N retries per go_to; then the failure is reported as before."""
        nav = SeqNav(["failed"], [NO_VALID_PATH])
        a, ev = agent_for(nav, retry=2)
        a.execute(call("go_to", id="box_1"))
        self.assertEqual(a.execute(call("wait"))["drive"], "failed")
        self.assertEqual(len(nav.goals), 3)
        self.assertEqual(len([e for e, _ in ev if e == "approach_retry"]), 2)
        self.assertEqual(len({(g.x, g.y) for g in nav.goals}), 3)

    def test_other_error_codes_not_retried(self):
        """Round 9 B: only NO_VALID_PATH triggers a retry (e.g. 103 INVALID_PATH does not)."""
        nav = SeqNav(["failed", "succeeded"], [103])
        a, _ = agent_for(nav, retry=2)
        a.execute(call("go_to", id="box_1"))
        self.assertEqual(a.execute(call("wait"))["drive"], "failed")
        self.assertEqual(len(nav.goals), 1)

    def test_stale_error_of_earlier_goal_not_reused(self):
        """Round 9 B: a 208 left over from an earlier goal does not trigger a retry for a goal that failed without
        a new error."""
        nav = SeqNav(["failed", "succeeded"], None, last_error={"code": NO_VALID_PATH, "msg": ""})
        a, _ = agent_for(nav, retry=2)
        a.execute(call("go_to", id="box_1"))
        self.assertEqual(a.execute(call("wait"))["drive"], "failed")
        self.assertEqual(len(nav.goals), 1)

    def test_retry_failures_not_fed_to_stuck_rule(self):
        """Round 9 B: only the final failure of a go_to counts for STUCK rule 2 (MAX_FAILED goals in a row)."""
        nav = SeqNav(["failed"], [NO_VALID_PATH])
        a, _ = agent_for(nav, retry=2)
        a.execute(call("go_to", id="box_1"))
        a.execute(call("wait"))
        self.assertEqual(a.stuck._fails, 1)
        self.assertIsNone(a.stuck.reason)

    def test_negative_retry_rejected(self):
        with self.assertRaises(ValueError):
            agent_for(SeqNav(["succeeded"]), retry=-1)


class RunnerFlagTests(unittest.TestCase):
    def test_flags_default_off_and_manifest_only_when_set(self):
        """Round 9 B: --approach-sort ring / --approach-retry 0 by default; the manifest gets an "approach" entry only
        when one is set, and resume compares it."""
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('"--approach-sort", choices=APPROACH_SORTS, default="ring"', s)
        self.assertIn('"--approach-retry", type=int, default=0', s)
        self.assertIn('if args.approach_sort != "ring" or args.approach_retry:', s)
        from experiments.nav2_agent.resume import RESUME_KEYS
        self.assertIn("approach", RESUME_KEYS)


class ContactPersistLoggingTests(unittest.TestCase):
    def test_sim_aggregates_persist_per_pair_and_keeps_found_lost(self):
        """Round 10 item 2 (logging only, env stays v1.5): PERSIST steps update max impulse / min separation per
        (body, other) pair, written as one "pair" line at LOST; found/lost lines keep their fields."""
        s = (ROOT / "scripts/navagent_sim.py").read_text()
        block = s.split("def _on_contacts(headers, data):")[1].split("contact_sub = ")[0]
        self.assertIn("ContactEventType.CONTACT_PERSIST", block)
        self.assertIn('"type": "pair"', block)
        for k in ('"max_impulse"', '"min_separation"', '"persist_steps"', '"t_found"', '"t_lost"'):
            self.assertIn(k, block)
        self.assertIn('"body": body, "other": other, "impulse": round(imp, 5), "points": len(pts)', block)

    def test_episode_summary_ignores_pair_lines(self):
        """Round 10: contacts.summary output is unchanged by the new "pair" lines. Round 11 (contact definition, user
        decision 2026-12-15 item 3) adds "episode_class", which does read them; every older key stays unchanged."""
        import sys
        sys.path.insert(0, str(ROOT / "experiments/nav2_agent"))
        import contacts
        ev = [{"sim_t": 1.0, "type": "found", "other": "/World/o", "impulse": 0.0},
              {"sim_t": 2.0, "type": "lost", "other": "/World/o", "impulse": 0.0}]
        pair = {"sim_t": 2.0, "type": "pair", "other": "/World/o", "max_impulse": 5.0, "min_separation": -0.01}
        a, b = contacts.summary(ev), contacts.summary(ev + [pair])
        self.assertEqual((a.pop("episode_class"), b.pop("episode_class")), ("near", "contact"))
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
