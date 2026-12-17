"""Round 17 (user approval 2026-12-17): night 2 / 3 analysis (experiments/v2.4/night/analyze_n23.py).
Errata E1: R1 start contact vs after leaving the start (true position first > 0.10 m from the start); C7 without R1."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "night"))
import analyze_n23 as N  # noqa: E402


def r1_log(tmp, pairs):
    smp = [{"sim_t": 100.0 + i, "x": -4.0 + 0.04 * i, "y": 3.4, "tw": i} for i in range(10)]
    ev = [{"event": "start", "task": {"id": "R1", "start": {"x": -4.0, "y": 3.4, "yaw_deg": 150}}},
          {"event": "samples", "samples": smp}, {"event": "contacts", "events": pairs},
          {"event": "summary", "status": "DONE", "success": True}]
    f = Path(tmp) / "R1_t0.jsonl"
    f.write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return f


class R1Split(unittest.TestCase):
    def test_start_and_after(self):
        # 0.10 m is passed at sample 3 (0.12 m), sim_t 103
        start = {"type": "pair", "sim_t": 104.0, "t_found": 100.5, "max_impulse": 4.9, "min_separation": 0.0}
        late = {"type": "pair", "sim_t": 108.0, "t_found": 107.0, "max_impulse": 0.0, "min_separation": 0.02}
        with tempfile.TemporaryDirectory() as t:
            r = N.r1_split(r1_log(t, [start, late]))
        self.assertEqual(r["t_leave_s"], 3.0)
        self.assertEqual((r["start_class"], r["after_class"]), ("contact", "near"))

    def test_unknown_found_time(self):
        # night 3 (round 17): pair lines with t_found null crashed r1_split; they fall back to their own time
        early = {"type": "pair", "sim_t": 102.0, "t_found": None, "max_impulse": 9.8, "min_separation": -0.001}
        late = {"type": "pair", "sim_t": 105.0, "t_found": None, "max_impulse": 12.6, "min_separation": -0.001}
        with tempfile.TemporaryDirectory() as t:
            r = N.r1_split(r1_log(t, [early, late]))
        self.assertEqual(r["unknown_found_pairs"], 2)
        self.assertEqual((r["start_class"], r["after_class"]), ("contact", "contact"))
        self.assertEqual((r["start_class_alt"], r["after_class_alt"]), ("contact", "none"))

    def test_no_contact(self):
        with tempfile.TemporaryDirectory() as t:
            r = N.r1_split(r1_log(t, []))
        self.assertEqual((r["start_class"], r["after_class"]), ("none", "none"))


def row(g, t, ok=True, cc="none", rep=1, **kw):
    return {"group": g, "task": t, "success": ok, "rep": rep, "status": "DONE" if ok else "STUCK",
            "false_report": False, "episode_sim_s": kw.get("time", 20.0), "turns": kw.get("turns", 4),
            "retries": 0, "unstick_backups": 0, "stuck": not ok, "contact_class": cc, "min_clear_m": 0.3,
            "path_m": kw.get("path", 5.0)}


class C7(unittest.TestCase):
    def test_c7_ignores_r1(self):
        R = [row(g, t, rep=k) for g in N.N3_GROUPS for t in N.SUPP for k in (1, 2, 3)]
        for r in R:
            if r["group"] == "A" and r["task"] == "R1":
                r["contact_class"] = "contact"
        T = N.group_table(R, N.N3_GROUPS, N.SUPP)
        self.assertEqual(T["A"]["contact_episodes"], 3)
        self.assertEqual(T["A"]["contact_episodes_without_R1"], 0)
        self.assertTrue(N.checks_n3(T, R)["C7 no group has more contact episodes than stage 0 (without R1)"])


if __name__ == "__main__":
    unittest.main()
