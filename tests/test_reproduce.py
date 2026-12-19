"""REPRODUCE.md layer 1 (branch ui-chat, user request 2026-12-20 part 1): the committed result tables follow from the
committed per-episode CSVs and scripts. Reads committed files only; no model, no simulator."""
from __future__ import annotations

import importlib.util
import json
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


class TestObjectsDigest(unittest.TestCase):
    """REPRODUCE.md section 4 (user request round 2 part 3): objects.json is not published; a regenerated one is
    checked by the digest of its objects array, which does not depend on the scene path in the file."""

    def test_digest_ignores_scene_path(self):
        import hashlib
        import importlib.util
        import tempfile
        spec = importlib.util.spec_from_file_location(
            "objects_digest", Path(__file__).resolve().parents[1] / "experiments" / "reproduce" / "objects_digest.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        objs = [{"id": "Sofa_1", "label": "sofa", "prim": "/World/office/Sofa_1", "box": [0.0, 1.5, 2.0, 3.0],
                 "z": [0.0, 0.8]}]
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
            a.write_text(json.dumps({"scene": "/home/x/NavAgent.usd", "objects": objs}))
            b.write_text(json.dumps({"scene": "/opt/y/NavAgent.usd", "objects": objs}))
            da, db = mod.digests(a), mod.digests(b)
        self.assertNotEqual(da["file"], db["file"])
        self.assertEqual(da["objects"], db["objects"])
        self.assertEqual(da["objects"], hashlib.sha256(json.dumps(objs).encode()).hexdigest())
        self.assertEqual(da["n_objects"], 1)

