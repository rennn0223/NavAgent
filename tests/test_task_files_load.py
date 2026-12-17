"""Round 20 (user approval 2026-12-17): every task file the round-19/20 segments use must load the way run_m1.py
reads it (spec["defaults"]["success_radius_m"], ["max_turns"], and ["memory_version"] when a task has answer ids; each task with id, instruction
and start x/y/yaw_deg). tasks_rel_v24.json 1.0.1 had no defaults and stopped the first check-(b) dev check
(KeyError: 'defaults'); 1.0.2 adds them (1.0 m, 20, v2.1) and nothing else."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/night"))
import check_r20 as C  # noqa: E402


def used_files():
    segs = ("supp11", "ref", "si9", "real", "checkb", "si4b", "bank12")
    return sorted({c["tasks"] for s in segs for dev in (False, True) for c in C.cells(s, dev)})


class TaskFilesLoad(unittest.TestCase):
    def test_every_used_file_has_runner_defaults(self):
        files = used_files()
        self.assertIn("experiments/tasks/tasks_rel_v24.json", files)
        for f in files:
            spec = json.loads((ROOT / f).read_text())
            d = spec["defaults"]
            self.assertTrue(set(d) >= {"success_radius_m", "max_turns"}, f)
            if any(t.get("answers") for t in spec["tasks"]):
                self.assertIn("memory_version", d, f)
            self.assertIn("version", spec, f)
            for t in spec["tasks"]:
                self.assertTrue(t["id"] and t["instruction"], f)
                float(t["start"]["x"]), float(t["start"]["y"]), float(t["start"]["yaw_deg"])

    def test_cell_only_ids_exist(self):
        for s in ("supp11", "ref", "si9", "real", "checkb", "si4b", "bank12"):
            for dev in (False, True):
                for c in C.cells(s, dev):
                    ids = {t["id"] for t in json.loads((ROOT / c["tasks"]).read_text())["tasks"]}
                    want = c["only"].split(",") if c["only"] else []
                    self.assertTrue(set(want) <= ids, (s, c["name"], want))

    def test_rel_102_only_adds_defaults(self):
        d = json.loads((ROOT / "experiments/tasks/tasks_rel_v24.json").read_text())
        self.assertEqual(d["version"], "1.0.2")
        self.assertEqual(d["defaults"], {"success_radius_m": 1.0, "max_turns": 20, "memory_version": "v2.1"})
        self.assertEqual(sorted(d), ["defaults", "note", "tasks", "version"])


if __name__ == "__main__":
    unittest.main()
