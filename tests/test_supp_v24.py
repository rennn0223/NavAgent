"""Supplementary task set 1.0.0 (round 15, frozen after navigation probes; experiments/v2.4/supp/RESULTS_PROBE.md)."""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "supp"))
import build_supp  # noqa: E402

TASKS = ROOT / "experiments/tasks/tasks_supp_v24.json"


class FrozenSupp(unittest.TestCase):
    def test_hash_matches_record(self):
        want = (ROOT / "experiments/tasks/tasks_supp_v24.sha256").read_text().split()[0]
        self.assertEqual(hashlib.sha256(TASKS.read_bytes()).hexdigest(), want)

    def test_frozen_selection_and_rebuild_identical(self):
        spec = json.loads(TASKS.read_text())
        self.assertEqual(spec["version"], "1.1.0")
        self.assertEqual([t["id"] for t in spec["tasks"]], [x for x in build_supp.FROZEN if x != "R1"])
        for dropped in ("F1", "F2", "F4", "R2", "M2"):
            self.assertNotIn(dropped, [t["id"] for t in spec["tasks"]])

    def test_sequence_tasks_scoreable(self):
        """seq-1 scoring: top-level target_class equals the last step (used for start_dist_m)."""
        for t in json.loads(TASKS.read_text())["tasks"]:
            if t.get("sequence"):
                self.assertGreaterEqual(len(t["sequence"]), 2)
                self.assertEqual(t["target_class"], t["sequence"][-1]["target_class"])

    def test_memory_version_and_radius(self):
        d = json.loads(TASKS.read_text())["defaults"]
        self.assertEqual((d["memory_version"], d["success_radius_m"]), ("v2.1", 1.0))


if __name__ == "__main__":
    unittest.main()
