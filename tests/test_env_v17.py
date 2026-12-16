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
        """Runner moved on to v1.8 (round 14); v1.7 stays in CONDITIONS.md."""
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('ENV_VERSION = "1.8"', s)
        self.assertIn('CONDITION_VERSION = "1.8"', s)


if __name__ == "__main__":
    unittest.main()


class FormalRoundScriptTests(unittest.TestCase):
    """Round 11 (user decision 2026-12-15): formal round on v1.7 with P2 + retry 2, contacts, resume and lock file."""

    def test_run_v23_conditions(self):
        s = (ROOT / "experiments/v2.3/run_v23.sh").read_text()
        self.assertIn("--approach-sort path-binned --approach-retry 2", s)
        self.assertIn("EXPECT_APPROACH=path-binned:2", s)
        self.assertIn("CONTACTS=${CONTACTS:-1}", s)

    def test_run_v23_resumes_interrupted_cell(self):
        """An interrupted cell (output but no summary.json) is moved aside and rerun, so check_run sees one run dir."""
        s = (ROOT / "experiments/v2.3/run_v23.sh").read_text()
        self.assertIn("_interrupted_", s)
        self.assertLess(s.index("_interrupted_"), s.index("mkdir -p $d"))
        self.assertIn('> "$LOCK"', s)

    def test_supervisor_recovers_at_most_once(self):
        s = (ROOT / "experiments/v2.3/formal_supervisor.sh").read_text()
        self.assertIn("if [ $RECOV -ge 1 ]; then", s)
        self.assertIn("recovery_checks.py", s)
        self.assertNotIn("8001", s)          # never touches the model service

    def test_runner_records_run_note(self):
        s = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('os.environ.get("NAVAGENT_RUN_NOTE")', s)
        self.assertIn('manifest["run_note"]', s)
