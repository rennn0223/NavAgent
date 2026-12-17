"""Round 19 task-file versions (user decisions 2026-12-17): tasks_supp_v24.json 1.1.0 (U1/M1 say 資訊服務台, R1
retired after the W/N/E pure-navigation probes) and tasks_rel_v24.json 1.0.1 (Q3 says 資訊服務台)."""
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
T = ROOT / "experiments/tasks"


class Round19Tasks(unittest.TestCase):
    def test_supp_110(self):
        d = json.loads((T / "tasks_supp_v24.json").read_text())
        self.assertEqual(d["version"], "1.1.0")
        by = {t["id"]: t for t in d["tasks"]}
        self.assertEqual(by["U1"]["instruction"], "去資訊服務台")
        self.assertEqual(by["M1"]["instruction"], "先去資訊服務台，再去沙發")
        self.assertEqual(by["U1"]["target_class"], "information desk")
        self.assertEqual(by["M1"]["sequence"][0]["target_class"], "information desk")
        self.assertNotIn("R1", by)
        self.assertEqual([r["task"]["id"] for r in d["retired"]], ["R1"])
        self.assertEqual(d["retired"][0]["version_retired"], "1.1.0")

    def test_r1_probe_evidence(self):
        rows = [json.loads(x) for x in (ROOT / "experiments/v2.4/supp11/results/r1_probe.jsonl").read_text().splitlines()]
        self.assertEqual(len(rows), 12)
        self.assertTrue(all(r["reached"] and all(l["retries_used"] == 0 for l in r["legs"]) for r in rows))
        self.assertEqual({r["task"].split("-")[0] for r in rows}, {"R1W", "R1N", "R1E"})

    def test_rel_101(self):
        d = json.loads((T / "tasks_rel_v24.json").read_text())
        self.assertEqual(d["version"], "1.0.2")
        q3 = next(t for t in d["tasks"] if t["id"] == "Q3")
        self.assertEqual(q3["instruction"], "去靠近門口的資訊服務台")
        self.assertEqual(q3["target_class"], "information desk")

    def test_sha_files_match(self):
        for name in ("tasks_supp_v24", "tasks_rel_v24"):
            want = (T / f"{name}.sha256").read_text().split()[0]
            self.assertEqual(hashlib.sha256((T / f"{name}.json").read_bytes()).hexdigest(), want)


if __name__ == "__main__":
    unittest.main()
