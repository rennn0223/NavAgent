"""Round-19 analysis: per-episode fields (go_to sequence, post-arrival wait, latency sum) and the two
lower-bound checks (si9: time >= turns x L; real: wall >= sum of latencies), on fake episode logs."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/v2.5/night"))
import analyze_r19 as A  # noqa: E402


def write(root, cell, task, goals, t_end, arrival, turns, lat, wall=30.0):
    d = root / cell / f"20261217T000000Z_{task}"
    d.mkdir(parents=True)
    ev = [{"event": "decision", "latency_s": x} for x in lat]
    ev += [{"event": "goal", "id": g} for g in goals]
    ev += [{"event": "arrival", "sim_t": arrival}]
    ev += [{"event": "samples", "samples": [{"sim_t": 100.0}, {"sim_t": 100.0 + t_end}]}]
    ev += [{"event": "summary", "task": task, "status": "DONE", "success": True, "turns": turns, "wall_s": wall,
            "chosen_id": goals[-1], "contacts": {"episode_class": "none"}}]
    (d / f"{task}_t0.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n")


class Analyze(unittest.TestCase):
    def test_episode_fields(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            write(r, "rep1_A_L4/m1", "info-desk", ["G1", "G1", "G2"], 20.0, 115.0, 4, [1.0, 2.0])
            (row,) = A.rows(r)
            self.assertEqual(row["goals"], ["G1", "G2"])
            self.assertEqual(row["first_go_to"], "G1")
            self.assertEqual(row["episode_sim_s"], 20.0)
            self.assertEqual(row["post_arrival_wait_s"], 5.0)
            self.assertEqual(row["latency_sum_s"], 3.0)
            self.assertEqual((row["group"], row["L"], row["rep"]), ("A", "4", 1))

    def test_turns_x_L_violation_reported(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            write(r, "rep1_AS0_L4/m1", "info-desk", ["G1"], 20.0, 110.0, 4, [1.0])
            write(r, "rep1_A_L4/m1", "info-desk", ["G1"], 15.0, 110.0, 4, [1.0])
            t = A.tables("si9", A.rows(r))
            self.assertEqual(t["time_ge_turns_x_L"]["holds"], 1)
            self.assertEqual(t["time_ge_turns_x_L"]["violations"], [("A", "4", "info-desk", 1)])
            self.assertEqual(t["same_decision_vs_AS0"], {"A/L4": [1, 1]})

    def test_wall_ge_latency_sum(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            write(r, "rep1_AS0_Lreal/m1", "info-desk", ["G1"], 10.0, 105.0, 2, [2.0, 3.0], wall=4.0)
            t = A.tables("real", A.rows(r))
            self.assertEqual(t["wall_ge_latency_sum"]["holds"], 0)
            self.assertEqual(t["per_call_latency_median_s"], 2.5)


if __name__ == "__main__":
    unittest.main()
