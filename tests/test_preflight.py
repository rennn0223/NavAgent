"""Round 20 (user request 2026-12-17): run_m1.py --preflight builds every episode's setup without ROS, without a model
request and without motion, and reports a task that cannot be set up (the tasks_rel_v24 1.0.1 failure class)."""
import io
import json
import sys
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments/nav2_agent")]
import run_m1  # noqa: E402
from navagent.memory import MemoryObject, SemanticMemory  # noqa: E402

TRUTH = [MemoryObject("sofa_a", "sofa", (0.0, 0.0, 1.0, 1.0), "truth"),
         MemoryObject("desk_a", "desk", (3.0, 3.0, 4.0, 4.0), "truth")]
MEM = SemanticMemory([MemoryObject("sofa_a", "sofa", (0.0, 0.0, 1.0, 1.0)),
                      MemoryObject("desk_a", "desk", (3.0, 3.0, 4.0, 4.0))], "test")
SPEC = {"version": "t", "defaults": {"success_radius_m": 1.0, "max_turns": 20, "memory_version": "v2.1"}}


def args(**kw):
    a = dict(endpoint="http://127.0.0.1:9/v1", model="m", inject_delay=0.0, target_latency=4.0, strategy="S1g",
             find_ref="committed", arrival_poll=True, toolset="m1n", approach_retry=2, relation_check=False,
             mode="single-intent", tasks=Path("t.json"))
    a.update(kw)
    return types.SimpleNamespace(**a)


def task(i, **kw):
    t = {"id": i, "instruction": "go", "start": {"x": 1.0, "y": 2.0, "yaw_deg": 90}, "target_class": "sofa"}
    t.update(kw)
    return t


def run(tasks, **kw):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = run_m1.preflight(tasks, SPEC, args(**kw), MEM, TRUTH, 1.0)
    return rc, [json.loads(x) for x in buf.getvalue().splitlines()]


class Preflight(unittest.TestCase):
    def test_all_rules_ok(self):
        ts = [task("c"), task("a", answers=["desk_a"]), task("u", target_class=None, unanswerable=True),
              task("s", sequence=[{"target_class": "sofa"}, {"target_class": "desk"}])]
        rc, rows = run(ts)
        self.assertEqual(rc, 0)
        self.assertEqual([r.get("rule") for r in rows[:-1]], ["class", "answer_id", "unans-1", "seq-1"])
        self.assertEqual(rows[-1]["failed"], 0)

    def test_failures_reported(self):
        rc, rows = run([task("x", target_class="plant"), task("y", answers=["missing"])])
        self.assertEqual(rc, 1)
        self.assertEqual([r["ok"] for r in rows[:-1]], [False, False])

    def test_bad_mode_combination_reported(self):
        rc, rows = run([task("c")], find_ref="current")
        self.assertEqual(rc, 1)
        self.assertIn("single-intent", rows[0]["error"])

    def test_multi_with_relation_check(self):
        rc, _ = run([task("c")], mode="multi", strategy="S0", relation_check=True, target_latency=None)
        self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
