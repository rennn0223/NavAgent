"""Post-hoc si 1.1.0 rescore (round 21, user request 2026-12-18): only MISSING_KEYS records can change, and only an
unanswerable task can gain. Fakes only."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/posthoc"))
import rescore_si110 as R  # noqa: E402


class RescoreTests(unittest.TestCase):
    def test_bounds(self):
        recs = [{"id": "U1", "valid": False, "error": R.MISSING_KEYS},
                {"id": "C1", "valid": False, "error": R.MISSING_KEYS},
                {"id": "U2", "valid": False, "error": "steps must be a list, unanswerable null or a non-empty string"},
                {"id": "C2", "valid": True}]
        run = {"groups": {"all": {"n": 4, "correct": 1, "invalid": 3}, "unanswerable": {"n": 2, "correct": 0}}}
        got = R.rescore(run, recs, {"U1": "unanswerable", "U2": "unanswerable", "C1": "class", "C2": "class"})
        self.assertEqual(got["possibly_changed_ids"], ["U1", "C1"])
        self.assertEqual((got["correct_1.1.0_lower"], got["correct_1.1.0_upper"]), (1, 2))
        self.assertEqual(got["unanswerable_1.1.0_upper"], "1/2")
        self.assertEqual(got["invalid_1.1.0_lower"], 1)


if __name__ == "__main__":
    unittest.main()
