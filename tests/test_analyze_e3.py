"""E3 analysis helpers (user decision 2026-12-15 round 11, step 2; PREDICTIONS_E3.md P5 / P6). Truth for evaluation only."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.3/env_v1.7"))
import analyze_e3  # noqa: E402

BOX = {"A": [0.0, 0.0, 1.0, 1.0], "B": [5.0, 5.0, 6.0, 6.0]}
SMP = [{"sim_t": 1.0, "x": 2.5, "y": 0.5}, {"sim_t": 2.0, "x": 1.5, "y": 0.5}, {"sim_t": 3.0, "x": 3.0, "y": 3.0}]


class ArrivalTrueDistTests(unittest.TestCase):
    def test_arrival_uses_nearest_truth_sample(self):
        """P5: robot truth (not AMCL) to the arrived-at object's box at the arrival's sim time."""
        ev = [{"event": "samples", "samples": SMP}, {"event": "arrival", "target": "A", "sim_t": 2.1}]
        self.assertEqual(analyze_e3.arrivals_true_dist(ev, BOX), [{"target": "A", "event": "arrival", "true_dist_m": 0.5}])

    def test_spec_arrival_counts_only_when_adopted(self):
        ev = [{"event": "samples", "samples": SMP}, {"event": "spec_arrival", "id": "B", "sim_t": 3.0}]
        self.assertEqual(analyze_e3.arrivals_true_dist(ev, BOX), [])
        ev.append({"event": "spec_adopted", "id": "B"})
        d = analyze_e3.arrivals_true_dist(ev, BOX)
        self.assertEqual([x["target"] for x in d], ["B"])
        self.assertAlmostEqual(d[0]["true_dist_m"], 2.828, places=3)

    def test_episode_extra_flags_over_1m(self):
        import json
        import tempfile
        ev = [{"event": "samples", "samples": SMP}, {"event": "arrival", "target": "A", "sim_t": 1.0},
              {"event": "arrival", "target": "B", "sim_t": 3.0},
              {"event": "contacts", "events": [{"sim_t": 1, "type": "pair", "max_impulse": 0.4, "min_separation": 0.0}]}]
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "x_t0.jsonl"
            f.write_text("\n".join(json.dumps(e) for e in ev))
            x = analyze_e3.episode_extra(f, BOX)
        self.assertTrue(x["arrival_true_gt_1m"])
        self.assertEqual(x["contact_class"], "contact")


if __name__ == "__main__":
    unittest.main()
