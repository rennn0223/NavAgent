"""experiments/v2.3/analyze_v23.py: N-c threshold and majority rules (PREDICTIONS_v23 §一 A3, §四 N-c; user decision
2026-12-15 round 12 d), interrupted-cell exclusion (round 12 item B, resume of an interrupted cell)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.3"))
import analyze_v23 as a  # noqa: E402


class AnalyzeV23Tests(unittest.TestCase):
    def test_nc_threshold_as_written(self):
        """N-c: 43/48 at the full denominator (bold value in the file); ⌈0.9 × den⌉ when tasks leave the denominator."""
        self.assertEqual(a.nc_threshold(48), 43)
        self.assertEqual(a.nc_threshold(36), 33)
        self.assertEqual(a.nc_threshold(12), 11)

    def test_majority_none_on_tie_or_empty(self):
        """Round 12 d: no majority -> A3 falls back to the E3 choice, N-c drops the task (None here)."""
        self.assertEqual(a.majority(["x", "x", "y"]), "x")
        self.assertIsNone(a.majority(["x", "y"]))
        self.assertIsNone(a.majority([None, None]))

    def test_a3_fallback_is_e3_choice(self):
        for t in a.MAIN4:
            self.assertIn(t, a.E3_CHOICE)

    def test_interrupted_cells_excluded(self):
        """A cell moved aside by run_v23.sh (<cell>_interrupted_<ts>) is not counted."""
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "rep1_L1_S0_interrupted_20261215T000000Z" / "m1" / "r1"
            run.mkdir(parents=True)
            (run / "manifest.json").write_text(json.dumps({"agent": {}}))
            objs = Path(d) / "objects.json"
            objs.write_text(json.dumps({"objects": []}))
            self.assertEqual(a.rows(objs, Path(d)), [])


if __name__ == "__main__":
    unittest.main()
