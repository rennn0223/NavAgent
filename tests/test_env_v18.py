"""Environment v1.8 (user decision 2026-12-16 round 14): xy_goal_tolerance 0.15 for DWB and the goal checker,
PoseProgressChecker with required_movement_angle 0.5 rad. Basis: experiments/v2.3/r12/STALL_DIAG.md."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
YAML = ROOT / "navagent/config/nav2_carter1.yaml"


def controller_block() -> str:
    y = YAML.read_text()
    return y.split("\ncontroller_server:\n")[1].split("\nlocal_costmap:")[0]


class EnvV18Tests(unittest.TestCase):
    def test_xy_goal_tolerance_015_in_dwb_and_goal_checker(self):
        """Round 13: 22 of 23 near-goal stalls ended 0.10-0.15 m from the goal; RotateToGoal only engages inside DWB's
        xy_goal_tolerance, so DWB and the goal checker must use the same radius."""
        c = controller_block()
        gc = c.split("    general_goal_checker:\n")[1].split("\n    FollowPath:")[0]
        dwb = c.split("\n    FollowPath:\n")[1]
        self.assertRegex(gc, r"\n      xy_goal_tolerance: 0\.15 ")
        self.assertRegex(dwb, r"\n      xy_goal_tolerance: 0\.15 ")
        self.assertEqual(len(re.findall(r"\n      xy_goal_tolerance: ", c)), 2)

    def test_pose_progress_checker(self):
        """Round 13: rotation-only commands near the goal were aborted by SimpleProgressChecker (0.5 m in 10 s)."""
        pc = controller_block().split("    progress_checker:\n")[1].split("    # Goal checker")[0]
        self.assertIn('plugin: "nav2_controller::PoseProgressChecker"', pc)
        self.assertRegex(pc, r"\n      required_movement_angle: 0\.5\n")
        self.assertRegex(pc, r"\n      required_movement_radius: 0\.5\n")
        self.assertRegex(pc, r"\n      movement_time_allowance: 10\.0\n")

    def test_yaw_tolerance_unchanged(self):
        c = controller_block()
        self.assertRegex(c.split("    general_goal_checker:\n")[1], r"\n      yaw_goal_tolerance: 0\.25\n")

    def test_runner_reports_environment_18(self):
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('ENV_VERSION = "1.8"', s)
        self.assertIn('CONDITION_VERSION = "1.8"', s)


if __name__ == "__main__":
    unittest.main()
