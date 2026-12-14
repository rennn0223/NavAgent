"""Running Nav2 parameter export, fingerprint and comparison (user request 2026-12-14 round 3, item 1).

Manifest provenance (SPEC: every run saves a manifest; CLAUDE.md "每輪實驗保存 manifest")."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "nav2_agent"))
import nav2_params as np  # noqa: E402

YAML = {"amcl": {"ros__parameters": {"alpha1": 0.2, "laser_model_type": "likelihood_field", "robot_model_type": "x"}},
        "local_costmap": {"local_costmap": {"ros__parameters": {
            "footprint": "[ [0.14, 0.25], [0.14, -0.25] ]", "inflation_layer": {"inflation_radius": 0.8}}}},
        "map_saver": {"ros__parameters": {"free_thresh_default": 0.25}}}
LIVE = {"/carter1/amcl": {"alpha1": 0.2, "laser_model_type": "likelihood_field", "max_particles": 2000},
        "/carter1/local_costmap/local_costmap": {"footprint": "[[0.14,0.25],[0.14,-0.25]]", "inflation_layer.inflation_radius": 0.8},
        "/carter1/route_server": {"x": 1}}


class Nav2ParamsTests(unittest.TestCase):
    def test_fingerprint_is_order_independent_and_sensitive_to_values(self):
        a = {"/n": {"a": 1, "b": [1.0, 2.0]}, "/m": {"c": "x"}}
        b = {"/m": {"c": "x"}, "/n": {"b": [1.0, 2.0], "a": 1}}
        self.assertEqual(np.fingerprint(a), np.fingerprint(b))
        self.assertNotEqual(np.fingerprint(a), np.fingerprint({"/n": {"a": 1, "b": [1.0, 2.5]}, "/m": {"c": "x"}}))

    def test_file_params_flattens_nested_nodes_and_plugin_parameters(self):
        f = np.file_params(YAML)
        self.assertEqual(f["local_costmap/local_costmap"]["inflation_layer.inflation_radius"], 0.8)
        self.assertIn("amcl", f)

    def test_compare_lists_differences_missing_and_extra(self):
        live = {k: dict(v) for k, v in LIVE.items()}
        live["/carter1/amcl"]["alpha1"] = 0.3
        r = np.compare(live, YAML)
        self.assertEqual(r["nodes"]["amcl"]["differ"], [{"param": "alpha1", "file": 0.2, "running": 0.3}])
        self.assertEqual(r["nodes"]["amcl"]["in_file_not_running"], ["robot_model_type"])
        self.assertEqual(r["nodes"]["amcl"]["running_not_in_file"], 1)
        self.assertEqual(r["nodes"]["local_costmap/local_costmap"]["differ"], [])   # footprint spacing only
        self.assertEqual(r["nodes_in_file_not_running"], ["map_saver"])
        self.assertEqual(r["running_nodes_not_in_file"], ["/carter1/route_server"])

    def test_bool_and_int_are_not_confused(self):
        self.assertFalse(np.same(True, 1))
        self.assertTrue(np.same(1, 1.0))

    def test_runners_record_the_fingerprint_in_the_manifest(self):
        for name in ("run_m1.py", "run_m3.py"):
            src = (ROOT / "experiments/nav2_agent" / name).read_text()
            self.assertIn('"nav2_params_running": running_params(out', src)
        self.assertIn('bad.append("nav2_params_running.fingerprint")', (ROOT / "experiments/nav2_agent/run_m1.py").read_text())


if __name__ == "__main__":
    unittest.main()
