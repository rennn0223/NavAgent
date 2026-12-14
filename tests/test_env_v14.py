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
        fp = "a05d6a43d6032ab6ac3ba3a669e2374b904ad952918f86294895ac2d7a98ba20"
        for name in ("run_v14_base.sh", "run_v23.sh"):
            s = (ROOT / "experiments/v2.3" / name).read_text()
            self.assertIn("EXPECT_FP=${EXPECT_FP:-" + fp + "}", s)
            self.assertIn("EXPECT_ENV=1.4", s)
        self.assertIn(fp, (ROOT / "experiments/CONDITIONS.md").read_text())
