"""Gate 2 extrapolation for the v2.3 prediction draft (user decision 2026-12-15 round 11, step 3;
docs/MODEL_PREDICTION.md §4: stop = O + K·s·L, T = M + O + K·s·L; the blocking share has no O term)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.3/env_v1.7"))
import gate2_extrapolate as g2  # noqa: E402


class ExtrapolateTests(unittest.TestCase):
    def test_identity_at_l0(self):
        share, t = g2.extrapolate(b0=8.0, w0=10.0, t0=30.0, l0=4.0, L=4.0)
        self.assertAlmostEqual(share, 8.0 / 30.0)
        self.assertAlmostEqual(t, 30.0)

    def test_scales_blocking_with_L_and_time_with_all_waiting(self):
        """K·s·L0 = W0 = 10 s at L0 = 4: at L = 8 the waiting doubles (T + 10 s), blocking doubles (8 -> 16 s)."""
        share, t = g2.extrapolate(8.0, 10.0, 30.0, 4.0, 8.0)
        self.assertAlmostEqual(t, 40.0)
        self.assertAlmostEqual(share, 16.0 / 40.0)
        share1, t1 = g2.extrapolate(8.0, 10.0, 30.0, 4.0, 1.0)
        self.assertAlmostEqual(t1, 22.5)
        self.assertAlmostEqual(share1, 2.0 / 22.5)

    def test_no_waiting_means_no_change_in_time(self):
        self.assertEqual(g2.extrapolate(0.0, 0.0, 20.0, 4.0, 8.0), (0.0, 20.0))


if __name__ == "__main__":
    unittest.main()
