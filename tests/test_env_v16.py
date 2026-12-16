"""Environment v1.6 (user decision 2026-12-15 round 11): controller_server reads odometry from chassis/odom."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class EnvV16OdomTests(unittest.TestCase):
    def test_controller_server_odom_topic_has_a_publisher(self):
        """Round 11 step 0: controller_server defaulted to "odom" (/carter1/odom, no publisher since M1), so DWB read
        a current velocity of 0. v1.6 sets chassis/odom, the topic Isaac publishes and bt_navigator /
        velocity_smoother already use."""
        y = (ROOT / "navagent/config/nav2_carter1.yaml").read_text()
        cs = y.split("\ncontroller_server:\n")[1].split("\n    FollowPath:")[0]   # node-level parameters
        self.assertIn("odom_topic: chassis/odom", cs)
        for node in ("bt_navigator", "velocity_smoother"):
            blk = re.split(rf"\n{node}:[ \t]*\n", y)[1][:4000]
            self.assertRegex(blk, r'odom_topic: "?chassis/odom"?')

    def test_runner_reports_environment_16(self):
        """Round 11: moved on to v1.7, then v1.8 (test_env_v17/18)."""
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('ENV_VERSION = "1.8"', s)


if __name__ == "__main__":
    unittest.main()
