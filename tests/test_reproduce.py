"""REPRODUCE.md layer 1 (branch ui-chat, user request 2026-12-20 part 1): the committed result tables follow from the
committed per-episode CSVs and scripts. Reads committed files only; no model, no simulator."""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("recompute_from_csv",
                                              ROOT / "experiments" / "reproduce" / "recompute_from_csv.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


class TestRecompute(unittest.TestCase):
    def test_every_recomputable_key_matches(self):
        reports = rc.run()
        bad = {(r["table"], k): v for r in reports for k, v in r["keys"].items() if v in ("MISMATCH", "MISSING")}
        self.assertEqual(bad, {})

    def test_only_latency_keys_need_raw_logs(self):
        raw = sorted((r["table"], k) for r in rc.run() for k, v in r["keys"].items() if v == "needs raw logs")
        self.assertEqual(raw, [("r19_real", "per_call_latency_median_s"), ("r20_si4b", "L4.G5"),
                               ("r20_si4b", "Lreal.G5")])

    def test_mismatch_is_detected(self):
        rep = rc.compare("x", {"a": 1, "b": {"c": 2}}, {"a": 2, "b": {"c": 2}, "d": 0})
        self.assertEqual(rep["keys"], {"a": "MISMATCH", "b": "match", "d": "MISSING"})


if __name__ == "__main__":
    unittest.main()
