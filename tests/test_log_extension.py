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
# Fields computed from wall-clock time: they can differ by a millisecond between two runs (the decision event's
# memory_age_s did, 1 failure in 7 full-suite runs on 2026-12-14), so the comparison ignores them.
WALL_CLOCK = {"at", "latency_s", "ttft_s", "memory_age_s"}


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
            return {k: clean(x) for k, x in v.items() if not k.startswith("t_") and k not in WALL_CLOCK}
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


ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "experiments" / "nav2_agent"))
import odom_trace  # noqa: E402


class OdomTraceTests(unittest.TestCase):
    """Odometry vs truth (user approval 2026-12-14 round 2, item 2): log only; truth for post-hoc diagnosis (NTB-6)."""

    def test_odom_sample_pairs_truth_time_and_odometry(self):
        s = odom_trace.odom_sample({"sim_time": 12.5, "x": 1.0, "y": 2.0, "yaw": 0.123456}, (0.1, 0.2, 0.3, 12.45))
        self.assertEqual(s, {"sim_t": 12.5, "gyaw": 0.1235, "ox": 0.1, "oy": 0.2, "oyaw": 0.3, "ostamp": 12.45})
        self.assertIsNone(odom_trace.odom_sample({"sim_time": 1.0}, None))

    def test_runners_keep_samples_and_add_odom_event_after_it(self):
        """The samples event and its record keys are unchanged; odom_samples is a separate, later event."""
        m1 = (ROOT_DIR / "experiments/nav2_agent/run_m1.py").read_text()
        for key in ('"t":', '"tw":', '"sim_t": g.get("sim_time")', '"x": g.get("x")', '"y": g.get("y")', '"ex":', '"ey":',
                    '"v": round(v, 3)', '"w": round(w, 3)', '"nav": self.nav.nav_state()', '"thinking": self.agent.thinking'):
            self.assertIn(key, m1)
        for name in ("run_m1.py", "run_m3.py"):
            src = (ROOT_DIR / "experiments/nav2_agent" / name).read_text()
            i, j = src.index('emit("samples", samples=sampler.samples)'), src.index('emit("odom_samples", samples=sampler.odom)')
            self.assertLess(i, j)

    def test_samples_carry_amcl_heading(self):
        """Round 6 E1 odometry analysis: AMCL heading per sample (eyaw), added beside ex/ey; log only."""
        m1 = (ROOT_DIR / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('"eyaw": None if est is None else round(est[2], 4)', m1)

    def test_agent_never_reads_odometry_trace(self):
        """NTB-6: odometry is paired with truth only in the runner; agent-side modules do not touch it."""
        for mod in ("agent.py", "rules.py", "memory.py", "goals.py", "stuck.py", "reset.py", "latency.py"):
            src = (ROOT_DIR / "navagent" / mod).read_text()
            self.assertNotIn("odom_samples", src)
            self.assertNotIn(".odom()", src)
