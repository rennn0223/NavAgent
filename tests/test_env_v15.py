"""Environment v1.5 (user decision 2026-12-14 round 7, item 1 (b)): local costmap layer order static, scan, inflation."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _plugins(block: str) -> list[str]:
    import ast
    y = (ROOT / "navagent/config/nav2_carter1.yaml").read_text()
    sec = y.split(f"\n{block}:\n")[1]
    line = next(s for s in sec.splitlines() if s.strip().startswith("plugins:"))
    return ast.literal_eval(line.split("plugins:")[1].strip())


class EnvV15CostmapOrderTests(unittest.TestCase):
    def test_local_costmap_static_first_scan_middle_inflation_last(self):
        """Round 6 check d: static_map_layer last (use_maximum False, rolling) overwrote every scan mark and the
        inflation; v1.5 moves it first and changes nothing else in the list."""
        p = _plugins("local_costmap")
        self.assertEqual(p, ["static_map_layer", "front_3d_lidar_layer", "front_2d_lidar_layer", "back_2d_lidar_layer",
                             "inflation_layer"])

    def test_global_costmap_unchanged(self):
        """Global costmap already static -> obstacle -> inflation (round 7 step 1): not touched."""
        self.assertEqual(_plugins("global_costmap"), ["static_layer", "obstacle_layer", "inflation_layer"])

    def test_runner_reports_environment_15(self):
        """Round 11: the runner moved on to environment v1.6, then v1.7, v1.8 (test_env_v16/17/18); v1.5 stays in CONDITIONS.md."""
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('ENV_VERSION = "1.8"', s)
        self.assertIn('CONDITION_VERSION = "1.8"', s)


class CompareSnapsTests(unittest.TestCase):
    """Round 7 checks e / f: patch keys are 0.05 m world-grid indices; 'near' is a square neighbourhood."""

    def test_keyset_and_near(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("cs", ROOT / "experiments/v2.3/env_v1.5/compare_snaps.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        p = {"10,-237": 100, "10,-236": 99, "11,-237": 50, "12,-237": 0}
        self.assertEqual(m.keyset(p, lambda x: x == 100), {(10, -237)})
        self.assertEqual(m.keyset(p, lambda x: 1 <= x <= 99), {(10, -236), (11, -237)})
        self.assertTrue(m.near((10, -236), {(10, -237)}, 1))
        self.assertFalse(m.near((10, -236), {(10, -237)}, 0))


class ApproachDriveTargetTests(unittest.TestCase):
    """Round 7 step 5: targets = N/K answers + S1 guesses (tasks_nk.json) and, for L1 tasks, first go_to ids of runs."""

    def test_targets_from_runs_and_nk(self):
        import importlib.util
        import json
        import tempfile
        spec = importlib.util.spec_from_file_location("ad", ROOT / "experiments/v2.3/env_v1.5/approach_drive.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d:
            ep = Path(d) / "L4_rep1_S0" / "run1"
            ep.mkdir(parents=True)
            lines = [{"event": "start", "task": {"id": "info-desk"}},
                     {"event": "turn", "call": {"tool": "find", "args": {"label": "information desk"}}},
                     {"event": "turn", "call": {"tool": "go_to", "args": {"id": "DESK_A"}}},
                     {"event": "turn", "call": {"tool": "go_to", "args": {"id": "DESK_B"}}}]
            (ep / "info-desk_t0.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
            rows = m.targets([Path(d)])
        l1 = [r for r in rows if r["task"] == "info-desk"]
        self.assertEqual([r["object"] for r in l1], ["DESK_A"])          # first go_to only
        nk = [(r["task"], r["object"], r["role"]) for r in rows if r["task"] == "K1"]
        self.assertEqual(nk, [("K1", "SM_Plant7_463", "answer"), ("K1", "SM_Plant8", "answer")])   # guess == answer
        self.assertIn(("N4", "SM_Personenleitsystem_A_238", "S1 guess"), [(r["task"], r["object"], r["role"]) for r in rows])


class RunScriptTaskPathTests(unittest.TestCase):
    """Round 7 E2 first cell: run_m1 stores --tasks relative to the repo root (Path.relative_to), which fails for a
    relative path; the run scripts pass absolute task paths."""

    def test_task_paths_absolute(self):
        import re
        for name in ("run_v14_base.sh", "run_v23.sh"):
            s = (ROOT / "experiments/v2.3" / name).read_text()
            for m in re.finditer(r"--tasks (\S+)", s):
                self.assertTrue(m.group(1).startswith("$PWD/"), (name, m.group(1)))


if __name__ == "__main__":
    unittest.main()
