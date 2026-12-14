"""Log extension (user request 2026-12-14, item 3; records only): per-goal Nav2 feedback summary and costmap
snapshots at STUCK. The existing events and their fields must not change; the new data arrive as new events."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_navagent import DESK, SOFA, SOFA_FAR, FakeLLM, FakeNav, call, open_room  # noqa: E402

from navagent.agent import Agent  # noqa: E402
from navagent.goals import GoalValidator  # noqa: E402
from navagent.memory import SemanticMemory  # noqa: E402
from navagent.occupancy import Grid, from_snapshot, snapshot  # noqa: E402

NEW = {"nav_feedback", "stuck_costmaps"}


class Pinned(FakeNav):
    def wait_result(self, timeout_s):
        return "active"


class PinnedExt(Pinned):
    """Same as Pinned plus the two RosNav log-extension methods."""
    def goal_feedback(self):
        return [{"goal": {"x": g.x, "y": g.y}, "n": 3, "max_recoveries": 2, "dist_first": 2.0, "dist_min": 1.9,
                 "dist_last": 1.9, "nav_time_last_s": 30.0} for g in self.goals]

    def costmap_snapshot(self):
        g = Grid(2, 2, 0.05, (0.0, 0.0), [0, 100, -1, 50])
        return {"local": snapshot(g, 1.0), "global_crop": None}


def run_stuck(nav):
    t = [0.0]

    def clock():
        t[0] += 2.0
        return t[0]
    llm = FakeLLM([call("go_to", id="sofa_1")] + [call("wait")] * 10 + [call("give_up", reason="x")], nav)
    events = []
    agent = Agent(llm, SemanticMemory([SOFA, SOFA_FAR, DESK], "test"), GoalValidator(open_room()), nav,
                  log=lambda e, **d: events.append((e, d)), clock=clock)
    with mock.patch("navagent.agent.WAIT_TIMEOUT_S", 0.05):
        out = agent.run("sofa")
    return out, events


def strip_times(events):
    """Drop wall/sim timestamps, which differ between two runs."""
    def clean(v):
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items() if not k.startswith("t_") and k not in ("at", "latency_s")}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v
    return [(e, clean(d)) for e, d in events]


class LogExtensionTests(unittest.TestCase):
    def test_default_output_unchanged_without_backend_support(self):
        """A backend without goal_feedback / costmap_snapshot (e.g. the test fakes) produces no new events."""
        out, events = run_stuck(Pinned())
        self.assertEqual(out["status"], "STUCK")
        self.assertFalse(NEW & {e for e, _ in events})

    def test_existing_events_and_fields_identical_with_extension(self):
        """With the extension the old events keep their order, names and fields; only new events are added."""
        _, base = run_stuck(Pinned())
        out, ext = run_stuck(PinnedExt())
        self.assertEqual(out["status"], "STUCK")
        self.assertEqual(strip_times([x for x in ext if x[0] not in NEW]), strip_times(base))
        names = [e for e, _ in ext]
        self.assertEqual(names.count("stuck_costmaps"), 1)
        self.assertEqual(names[names.index("stuck") + 1], "stuck_costmaps")   # right after the stuck event
        self.assertEqual(names.count("nav_feedback"), 1)
        fb = next(d for e, d in ext if e == "nav_feedback")["goals"]
        self.assertEqual(len(fb), 1)
        self.assertEqual(fb[0]["max_recoveries"], 2)

    def test_snapshot_roundtrip_and_crop(self):
        g = Grid(4, 3, 0.5, (-1.0, -1.0), [0, 1, 2, 3, 10, 11, 12, 13, -1, 100, 99, 98])
        back = from_snapshot(snapshot(g, 5.0))
        self.assertEqual((back.w, back.h, back.res, back.ox, back.oy), (4, 3, 0.5, -1.0, -1.0))
        self.assertEqual(back.data, g.data)
        c = snapshot(g, None, center=(0.25, -0.25), half_m=0.5)   # x -0.25..0.75 -> c 1..3, y -0.75..0.25 -> r 0..2
        cg = from_snapshot(c)
        self.assertEqual((cg.w, cg.h, cg.ox, cg.oy), (3, 3, -0.5, -1.0))
        self.assertEqual(cg.data, [1, 2, 3, 11, 12, 13, 100, 99, 98])


if __name__ == "__main__":
    unittest.main()
