"""Environment v1.7 (user decision 2026-12-15 round 11): AMCL alpha1-4 0.05, in the parameter file."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EnvV17AmclTests(unittest.TestCase):
    def test_amcl_alpha1_to_4_are_005(self):
        """Round 10 offline replay: alpha1-4 0.05 cut the info-desk cross-track drift 0.53 -> 0.19 m. Calibrated to the
        simulator's odometry; alpha5 (omni only) unchanged."""
        y = (ROOT / "navagent/config/nav2_carter1.yaml").read_text()
        amcl = re.split(r"\namcl_map_client:", y)[0]
        for k in ("alpha1", "alpha2", "alpha3", "alpha4"):
            self.assertRegex(amcl, rf"\n    {k}: 0\.05\n")
        self.assertRegex(amcl, r"\n    alpha5: 0\.2\n")

    def test_odom_fix_kept(self):
        y = (ROOT / "navagent/config/nav2_carter1.yaml").read_text()
        self.assertIn("odom_topic: chassis/odom", y.split("\ncontroller_server:\n")[1].split("\n    FollowPath:")[0])

    def test_runner_reports_environment_17(self):
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('ENV_VERSION = "1.7"', s)
        self.assertIn('CONDITION_VERSION = "1.7"', s)


if __name__ == "__main__":
    unittest.main()
