"""Environment v1.4 (user decision 2026-12-14 round 5, item A option R1): own robot launch, 360 deg scan."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "navagent/config"
STOCK = Path.home() / "IsaacSim-ros_workspaces/jazzy_ws/install/carter_navigation/share/carter_navigation/launch/carter_navigation_robot.launch.xml"


class EnvV14LaunchTests(unittest.TestCase):
    def test_scan_is_360_deg_in_both_converter_branches(self):
        s = (CFG / "carter1_robot_v1.4.launch.xml").read_text()
        self.assertEqual(re.findall(r'name="angle_min" value="([-\d.]+)"', s), ["-3.14159", "-3.14159"])
        self.assertEqual(re.findall(r'name="angle_max" value="([-\d.]+)"', s), ["3.14159", "3.14159"])

    def test_nav_launch_uses_own_robot_launch_by_default(self):
        s = (CFG / "carter1_nav.launch.xml").read_text()
        self.assertIn('<arg name="robot_launch" default="$(dirname)/carter1_robot_v1.4.launch.xml"/>', s)
        self.assertIn('<include file="$(var robot_launch)">', s)

    @unittest.skipUnless(STOCK.exists(), "stock carter_navigation not installed")
    def test_only_the_angles_differ_from_stock(self):
        own = (CFG / "carter1_robot_v1.4.launch.xml").read_text().splitlines()[4:]
        stock = STOCK.read_text().splitlines()[2:]
        self.assertEqual(len(own), len(stock))
        diff = [(a, b) for a, b in zip(stock, own) if a != b]
        self.assertEqual(len(diff), 2)
        for a, b in diff:
            self.assertEqual(a.replace("-1.5708", "-3.14159").replace('"1.5708"', '"3.14159"'), b)


if __name__ == "__main__":
    unittest.main()


class AnalyzeV14Tests(unittest.TestCase):
    """Round 5 step 3 report columns: final AMCL error split along / across the direction of travel."""

    def test_along_cross_split(self):
        import sys
        sys.path.insert(0, str(ROOT / "experiments/v2.3/env_v1.4"))
        import analyze_v14 as av
        smp = [{"x": 0.1 * i, "y": 0.0} for i in range(30)]          # driving +x, ends at x = 2.9
        gt = {"x": 2.9, "y": 0.0}
        self.assertEqual(av.along_cross(smp, gt, {"x": 3.1, "y": 0.5}), (0.2, 0.5))     # ahead, to the left
        self.assertEqual(av.along_cross(smp, gt, {"x": 2.9, "y": -0.3}), (0.0, -0.3))
        self.assertEqual(av.along_cross(smp[:2], gt, {"x": 0, "y": 0}), (None, None))  # too short a path


class V14FingerprintTests(unittest.TestCase):
    """Round 5 step 2: check_run uses the new fingerprint (v1.4) by default in both run scripts."""

    def test_run_scripts_default_to_v14_fingerprint(self):
        """Round 7: the defaults moved to environment v1.5 (fingerprint 8767e3a0..., EXPECT_ENV=1.5); the v1.4
        fingerprint stays recorded in CONDITIONS.md."""
        fp14 = "a05d6a43d6032ab6ac3ba3a669e2374b904ad952918f86294895ac2d7a98ba20"
        fp = "8767e3a0560923c0f31822c420a89c9a9fda583669e427470b1ff063191af586"
        s = (ROOT / "experiments/v2.3/run_v14_base.sh").read_text()
        self.assertIn("EXPECT_FP=${EXPECT_FP:-" + fp + "}", s)
        self.assertIn("EXPECT_ENV=1.5", s)
        # Round 11 (user decision 2026-12-15): run_v23.sh moved on to v1.7 (fingerprint ce917dcd..., test_env_v17).
        s = (ROOT / "experiments/v2.3/run_v23.sh").read_text()
        self.assertIn("EXPECT_FP=${EXPECT_FP:-ce917dcd14adccbca52b23c5cef4875508ae29a81904c749c8acfbac00349cba}", s)
        self.assertIn("EXPECT_ENV=1.7", s)
        cond = (ROOT / "experiments/CONDITIONS.md").read_text()
        self.assertIn(fp14, cond)
        self.assertIn(fp, cond)


class OdomVsAmclTests(unittest.TestCase):
    """Round 6 E1 post-hoc odometry analysis (事後分析, NTB-6 truth for evaluation): odometry is anchored to the true
    start pose; errors split along / across the true heading."""

    def test_odom_anchored_at_start_and_cross_drift_detected(self):
        import importlib.util
        import math
        spec = importlib.util.spec_from_file_location("ova", ROOT / "experiments/v2.3/env_v1.4/odom_vs_amcl.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        smp, odo = [], []
        for k in range(21):    # truth: straight along +y from (1, 2), heading 90 deg; odom frame rotated by -90 deg
            x, y = 1.0, 2.0 + 0.1 * k
            smp.append({"sim_t": k, "x": x, "y": y, "yaw": math.pi / 2, "ex": x - 0.05 * k * 0.1, "ey": y,
                        "eyaw": math.pi / 2})
            odo.append({"sim_t": k, "ox": 0.1 * k, "oy": 0.02 * k, "oyaw": 0.0})   # odom drifts left by 0.02 per step
        ser = m.episode_series(smp, odo)
        self.assertEqual(ser[0]["odom"][:2], (0.0, 0.0))
        a, c, h = ser[-1]["odom"]
        self.assertAlmostEqual(a, 0.0, places=6)
        self.assertAlmostEqual(c, 0.4, places=6)     # left of travel
        self.assertAlmostEqual(ser[-1]["amcl"][1], 0.1, places=6)   # AMCL 0.1 m to -x = left of +y travel
        self.assertAlmostEqual(ser[-1]["s"], 2.0, places=6)


class PostRestartCheckGeometryTests(unittest.TestCase):
    """Round 6 checks c / d: start poses give a 0.40 m front gap to the wall and ~1.3 m (base_link) to the plant."""

    def test_wall_gap_and_plant_distance(self):
        src = (ROOT / "experiments/v2.3/env_v1.4/post_restart_checks.py").read_text()
        self.assertIn('WALL, WALL_POSE = "SM_Wall_6m44", (-11.35, -24.0, 180.0)', src)
        self.assertIn('PLANT, PLANT_POS = "SM_Plant12", (-3.854, 10.98)', src)
        self.assertIn('f"/{nav.ns}/cmd_vel"', src)    # bypasses collision_monitor on purpose (deliberate contact)
