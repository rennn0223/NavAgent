"""Errata E4 supplement D/E (round 17): unstick_audit.py counts triggers and BackUp answers per segment."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.4/night"))
import unstick_audit as U


def cell(root: Path, name: str, started: str, triggered: bool, status: str):
    run = root / name / "m1" / "20261216T000000Z_x"
    run.mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps({"started_at": started, "unstick": {"speed": 0.1}}))
    steps = [{"distance_m": 0.3, "error_code": 714, "distance_traveled_m": 0.0, "elapsed_sim_s": 0.02}] if triggered else []
    ev = [{"event": "unstick", "goals": [{"triggered": triggered, "steps": steps}]},
          {"event": "summary", "status": status}]
    (run / "N4_t0.jsonl").write_text("\n".join(json.dumps(e) for e in ev))


class Audit(unittest.TestCase):
    def test_split_and_counts(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            cell(r, "rep1_stagexnear", "2026-12-16T18:00:00+00:00", True, "STUCK")
            cell(r, "rep4_stagexnear", "2026-12-17T00:00:00+00:00", False, "DONE")
            s = U.summary(list(U.episodes(r, "2026-12-16T23:07")))
            self.assertEqual(s["pre"]["triggered"], 1)
            self.assertEqual(s["pre"]["backup_codes"], [714])
            self.assertEqual(s["pre"]["backup_moved_m"], 0.0)
            self.assertEqual(len(s["pre"]["stuck"]), 1)
            self.assertEqual(s["post"]["triggered"], 0)

    def test_interrupted_cells_excluded(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d)
            cell(r, "rep1_stageA", "2026-12-16T18:00:00+00:00", True, "STUCK")
            (r / "rep1_stageA" / "m1").rename(r / "rep1_stageA" / "m1_interrupted_20261216T230753Z")
            self.assertEqual(list(U.episodes(r, None)), [])


if __name__ == "__main__":
    unittest.main()
